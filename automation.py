"""
automation.py
Main automation orchestrator for iPhone pre-orders.

- Complete workflow: product selection -> checkout -> order placement
- XPath -> Regex fallback via ElementFinder
- Per-task log isolation
- Failure screenshots and PDF receipt on success
- Page-closure diagnostics (close / crash / popup / browser disconnect)
- Closure-aware error handling (never swallows "target closed" errors)
- Event-driven waits: every step acts the moment its element is ready
  instead of sleeping for a fixed time
"""

import asyncio
import os
import random
import time
from dataclasses import asdict
from datetime import datetime
from typing import Any, Dict

from element_finder import ElementFinder
from logger_setup import (
    attach_task_log_handler,
    detach_task_log_handler,
    setup_global_logger,
)
from pdf_generator import PDFReportGenerator
from product_registry import PRODUCT_REGISTRY
from selector_builders import (
    ActionSelectors,
    DimensionSelectors,
    OptionSelectors,
    ProductSelectors,
    SelectorRegistry,
)
from user_config import UserTaskConfig

# Shared global logger and PDF builder
logger = setup_global_logger("app")
pdf_generator = PDFReportGenerator(output_dir="reports/pdf")

SPINNER_SELECTOR = '.waitindicator, [aria-busy="true"]'

# Tiny pause handed to ElementFinder after a click (it already waits for the
# element itself). Raise it if a click ever lands before the page re-renders.
FAST = 0.1

# Checkout buttons on the bag page (CSS only, so they can be combined)
CHECKOUT_CSS = (
    "#shoppingCart\\.actions\\.navCheckout, "
    "#shoppingCart\\.actions\\.navCheckoutOtherPayments, "
    "button[data-autom='checkout']"
)
REVIEW_BAG_CSS = (
    "button[data-autom='review-bag'], a[data-autom='review-bag'], "
    "button[data-autom='add-to-cart-header-dropdown-review-bag'], "
    "button:has-text('Review Bag')"
)
GUEST_CSS = (
    "button[data-autom='guest-checkout-btn'], button[data-autom='guest-checkout'], "
    "#signIn\\.guestContinue, button:has-text('Continue as Guest'), "
    "button:has-text('以訪客身分繼續')"
)
FULFILLMENT_CSS = "button[data-autom='fulfillment-continue-button']"
DELIVERY_CSS = 'button.rc-segmented-control-button:has-text("I’d like it delivered")'
FIRST_NAME_CSS = "[data-autom='form-field-firstName']"
REVIEW_ORDER_CSS = (
    'button[data-autom="continue-button-review"], '
    "#rs-checkout-continue-button-bottom, "
    'button:has-text("Review Your Order"), '
    'button:has-text("檢視訂單")'
)
PLACE_ORDER_CSS = (
    'button[data-autom="place-order-button"], '
    'button[data-autom="continue-button-placeOrder"], '
    '[data-autom="continue-button-placeOrder"], '
    'button:has-text("Place Your Order"), '
    'button:has-text("提交訂單"), '
    'button:has-text("下訂單"), '
    'button:has-text("Place Order")'
)


class iPhoneAutomation:
    """Main automation orchestrator for iPhone pre-orders."""

    def __init__(self, page, config: UserTaskConfig):
        """
        Args:
            page: Playwright page object
            config: UserTaskConfig instance
        """
        self.page = page
        self.config = config
        self.finder = ElementFinder(page, asdict(config.timing))
        self.registry = SelectorRegistry()
        self.order_result: Dict[str, Any] = {}
        self.start_time = time.time()

        os.makedirs("reports/screenshots", exist_ok=True)

        self.config.validate()
        self._wire_diagnostics()
        logger.info(f"✅ Configuration validated for task: {config.task_id}")

    # ------------------------------------------------------------------
    # Diagnostics and helpers
    # ------------------------------------------------------------------
    def _wire_diagnostics(self):
        """Log anything that closes, crashes or spawns pages."""

        def ts() -> str:
            return datetime.now().strftime("%H:%M:%S.%f")[:-3]

        tid = self.config.task_id

        try:
            self.page.on(
                "close",
                lambda p: logger.error(f"[{tid}] [{ts()}] PAGE CLOSED url={p.url}"),
            )
            self.page.on(
                "crash",
                lambda p: logger.error(f"[{tid}] [{ts()}] PAGE CRASHED url={p.url}"),
            )
            self.page.on(
                "popup",
                lambda p: logger.warning(f"[{tid}] [{ts()}] POPUP opened: {p.url}"),
            )
            ctx = self.page.context
            ctx.on(
                "page",
                lambda p: logger.info(f"[{tid}] [{ts()}] NEW PAGE in context: {p.url}"),
            )
            ctx.on(
                "close",
                lambda c: logger.error(f"[{tid}] [{ts()}] CONTEXT CLOSED"),
            )
            browser = ctx.browser
            if browser is not None:
                browser.on(
                    "disconnected",
                    lambda b: logger.error(f"[{tid}] [{ts()}] BROWSER DISCONNECTED"),
                )
        except Exception as e:
            logger.debug(f"Diagnostics wiring skipped: {e}")

    def _ensure_alive(self, step: str):
        """Fail fast if the page is already gone."""
        if self.page.is_closed():
            raise RuntimeError(f"Page already closed before {step}")

    def _raise_if_closed(self, exc: Exception):
        """Re-raise errors caused by a closed page/context/browser."""
        msg = str(exc).lower()
        if self.page.is_closed() or "has been closed" in msg or "target closed" in msg:
            raise exc

    async def _visible(self, locator, timeout: int = 3000) -> bool:
        """Wait for a locator to become visible; returns as soon as it does."""
        try:
            await locator.wait_for(state="visible", timeout=timeout)
            return True
        except Exception as e:
            self._raise_if_closed(e)
            return False

    async def _wait_any(self, selector: str, timeout: int = 10000, state: str = "visible"):
        """Wait until the first of several comma-separated CSS selectors
        reaches `state`. Returns the locator, or None on timeout."""
        loc = self.page.locator(selector).first
        try:
            await loc.wait_for(state=state, timeout=timeout)
            return loc
        except Exception as e:
            self._raise_if_closed(e)
            return None

    async def _wait_checked(self, radio, timeout: int = 3000) -> bool:
        """Poll a radio/checkbox until it is checked (returns immediately when it is)."""
        deadline = time.time() + timeout / 1000
        while time.time() < deadline:
            try:
                if await radio.is_checked():
                    return True
            except Exception as e:
                self._raise_if_closed(e)
            await asyncio.sleep(0.05)
        return False

    async def _wait_spinners(self, timeout: int = 5000):
        """Returns at once when no spinner is showing."""
        try:
            await self.page.wait_for_selector(
                SPINNER_SELECTOR, state="hidden", timeout=timeout
            )
        except Exception as e:
            self._raise_if_closed(e)

    def _random_delay(self) -> float:
        return random.uniform(
            self.config.timing.input_delay_min,
            self.config.timing.input_delay_max,
        )

    async def _capture_screenshot(self, prefix: str) -> str:
        """Capture a screenshot on failure or confirmation."""
        if self.page.is_closed():
            logger.warning("Screenshot skipped: page is closed")
            return "N/A"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{prefix}_{self.config.task_id}_{timestamp}.png"
        filepath = os.path.join("reports/screenshots", filename)
        try:
            await self.page.screenshot(path=filepath, full_page=True)
            logger.info(f"📸 Screenshot saved: {filepath}")
            return filepath
        except Exception as e:
            logger.error(f"Failed to capture screenshot: {e}")
            return "N/A"

    # ------------------------------------------------------------------
    # Main run
    # ------------------------------------------------------------------
    async def run(self) -> Dict[str, Any]:
        attach_task_log_handler(self.config.task_id)

        try:
            logger.info("=" * 70)
            logger.info(f"🚀 Starting automation for task: {self.config.task_id}")
            logger.info("=" * 70)

            self._validate_product()

            await self._step_navigate_product()

            product_info = PRODUCT_REGISTRY.get(
                self.config.target_product.lower(), {}
            )
            if product_info.get("has_size"):
                await self._step_select_size()

            await self._step_select_color()
            await self._step_select_storage()
            await self._step_select_tradein()
            await self._step_select_applecare()
            await self._step_purchase_button()
            await self._step_proceed_checkout()
            await self._step_guest_checkout()
            await self._step_shipping_address()
            await self._step_payment_info()
            await self._step_place_order()

            confirmation_img = await self._capture_screenshot("confirmation")
            self.order_result["screenshot_path"] = confirmation_img

            duration = round(time.time() - self.start_time, 2)
            card = self.config.payment.cardNumber
            pdf_payload = {
                "task_id": self.config.task_id,
                "order_number": self.order_result.get("order_number", "N/A"),
                "product_model": (
                    f"{PRODUCT_REGISTRY.get(self.config.target_product.lower(), {}).get('name', 'iPhone')}"
                    f" - {self.config.phone_config.storage.value}"
                ),
                "delivery_schedule": self.order_result.get("delivery_estimate") or "Not shown on confirmation page",
                "delivery_estimate": self.order_result.get("delivery_estimate", ""),
                "contact_name": (
                    f"{self.config.shipping_address.firstName} "
                    f"{self.config.shipping_address.lastName}"
                ),
                "payment_card_ref": f"•••• •••• •••• {card[-4:] if len(card) >= 4 else '****'}",
                "duration_seconds": duration,
                "bag_phones_found": self.order_result.get("bag_units_found", ""),
                "bag_phones_removed": self.order_result.get("bag_removed", ""),
                "bag_phones_final": self.order_result.get("items_in_bag", ""),
                "screenshot_path": confirmation_img,
                "browser_profile": "Playwright-Stealth-Context",
            }

            pdf_path = pdf_generator.generate_report(pdf_payload)
            self.order_result["pdf_report_path"] = pdf_path

            logger.info("=" * 70)
            logger.info(f"✅ AUTOMATION COMPLETED SUCCESSFULLY in {duration}s")
            logger.info(f"📄 Report saved to: {pdf_path}")
            logger.info("=" * 70)

            self.order_result["status"] = "success"
            return self.order_result

        except Exception as e:
            logger.error("=" * 70)
            logger.error(f"❌ AUTOMATION FAILED: {str(e)}")
            logger.error("=" * 70)

            failure_img = await self._capture_screenshot("error")

            self.order_result["status"] = "failed"
            self.order_result["error"] = str(e)
            self.order_result["screenshot_path"] = failure_img
            return self.order_result

        finally:
            detach_task_log_handler(self.config.task_id)

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    def _validate_product(self):
        product_lower = self.config.target_product.lower()

        if product_lower not in PRODUCT_REGISTRY:
            raise ValueError(
                f"Product '{self.config.target_product}' not found in registry. "
                f"Available products: {list(PRODUCT_REGISTRY.keys())}"
            )

        product = PRODUCT_REGISTRY[product_lower]

        if self.config.phone_config.color.value not in product["colors"]:
            raise ValueError(
                f"Color '{self.config.phone_config.color.value}' not available for "
                f"{product['name']}. Available: {product['colors']}"
            )

        if self.config.phone_config.storage.value not in product["storages"]:
            raise ValueError(
                f"Storage '{self.config.phone_config.storage.value}' not available for "
                f"{product['name']}. Available: {product['storages']}"
            )

        if product.get("has_size") and not product.get("default_size"):
            raise ValueError(
                f"{product['name']} needs a default_size in product_registry.py"
            )

        cfg_size = self.config.phone_config.size
        if (
            product.get("default_size")
            and cfg_size
            and cfg_size.value.replace(".", "_")
            != product["default_size"].replace(".", "_")
        ):
            logger.debug(
                f"   Config size {cfg_size.value} ignored; {product['name']} uses "
                f"{product['default_size']}"
            )

        logger.info(f"✅ Product validation passed: {product['name']}")
        self.order_result["product"] = product["name"]

    # ------------------------------------------------------------------
    # Step 1: Navigate to product
    # ------------------------------------------------------------------
    async def _step_navigate_product(self):
        logger.info("\n📍 STEP 1: Navigate to Product Page")
        self._ensure_alive("step 1")

        product_lower = self.config.target_product.lower()
        product = PRODUCT_REGISTRY[product_lower]

        logger.info(f"   Navigating to: {product['url']}")
        # domcontentloaded, not networkidle: Apple pages never go fully idle
        await self.page.goto(product["url"], wait_until="domcontentloaded")

        data_autom_id = product["data_autom"]
        logger.info(
            f"   Targeting product card CTA for '{product['name']}' ({data_autom_id})..."
        )

        clicked = False

        # Products with a known URL fragment: read the card's own link and open
        # it, instead of a coordinate click that can land on a neighbouring card.
        if product.get("url_contains"):
            href = None
            try:
                anchor = self.page.locator(f'a[data-autom="{data_autom_id}"]').first
                await anchor.wait_for(state="attached", timeout=15000)
                href = await anchor.get_attribute("href")
            except Exception as e:
                self._raise_if_closed(e)
                logger.warning(f"   Could not read card link: {e}")
            if href:
                logger.info(f"   Opening product link: {href}")
                await self.page.goto(href, wait_until="domcontentloaded")
                clicked = True

        if not clicked:
            card = await self._wait_any(
                f'a[data-autom="{data_autom_id}"], button[data-autom="{data_autom_id}"]',
                15000,
            )
            if card is not None:
                try:
                    await card.scroll_into_view_if_needed()
                    await card.click(force=True)
                    clicked = True
                    logger.info("   ✅ Clicked product card")
                except Exception as e:
                    self._raise_if_closed(e)
                    logger.warning(f"   Card click failed: {e}")

        if not clicked:
            product_selector = ProductSelectors.build_product_selector(data_autom_id)
            result = await self.finder.find_and_click(
                xpath=product_selector.xpath,
                regex_pattern=product_selector.regex_pattern,
                description=f"Product: {product['name']}",
                delay_after_click=FAST,
            )
            clicked = result.found

        if not clicked:
            slug = product.get("slug", product_lower)
            target_url = f"https://www.apple.com/hk/shop/buy-iphone/{slug}"
            logger.warning(
                f"   ⚠️ CTA click missed, navigating directly to: {target_url}"
            )
            await self.page.goto(target_url, wait_until="domcontentloaded")

        expected = product.get("url_contains")
        if expected and expected not in self.page.url:
            raise Exception(
                f"Wrong product page for {product['name']}: expected URL containing "
                f"'{expected}', got {self.page.url}"
            )

        logger.info(f"✅ Product page loaded: {product['name']} ({self.page.url})")
        self.order_result["product_selected"] = True

    # ------------------------------------------------------------------
    # Step 1.5: Size
    # ------------------------------------------------------------------
    async def _step_select_size(self):
        logger.info("\n📍 STEP 1.5: Select Display Size")
        self._ensure_alive("step 1.5")

        # The registry entry decides the model (18 Pro = 6.3inch, 18 Pro Max =
        # 6.9inch), so the dashboard choice cannot be overridden by a config default.
        product = PRODUCT_REGISTRY[self.config.target_product.lower()]
        size_code = product.get("default_size")
        if not size_code:
            if not self.config.phone_config.size:
                # Pro Max is pre-selected on the page, so skipping would
                # silently order the wrong phone.
                raise ValueError(f"No display size defined for {product['name']}")
            size_code = self.config.phone_config.size.value
        logger.info(f"   Selecting size: {size_code}")

        # Apple's markup: data-autom="dimensionScreensize6_3inch" (18 Pro) and
        # "dimensionScreensize6_9inch" (18 Pro Max). Dots become underscores.
        autom_key = size_code.replace(".", "_")
        radio = self.page.locator(
            f'input[data-autom="dimensionScreensize{autom_key}"]'
        ).first
        label = self.page.locator(
            f'input[data-autom="dimensionScreensize{autom_key}"] + label'
        ).first

        method = "locator"
        try:
            await label.wait_for(state="visible", timeout=15000)
            await label.scroll_into_view_if_needed()
            await label.click(force=True)
        except Exception as e:
            self._raise_if_closed(e)
            logger.warning(f"   Direct size click failed ({e}); trying finder...")
            method = "finder"
            size_selector = DimensionSelectors.build_size_selector(size_code)
            await self.finder.find_and_click(
                xpath=size_selector.xpath,
                regex_pattern=size_selector.regex_pattern,
                description=f"Size: {size_code}",
                delay_after_click=FAST,
            )

        # Verify: a wrong size means ordering the wrong phone.
        if not await self._wait_checked(radio, 3000):
            raise Exception(f"Size {size_code} is not selected after click ({method})")

        logger.info(f"✅ Size selected and verified: {size_code} ({method})")
        self.order_result["size_selected"] = size_code

    # ------------------------------------------------------------------
    # Step 2: Color
    # ------------------------------------------------------------------
    async def _step_select_color(self):
        logger.info("\n📍 STEP 2: Select Color")
        self._ensure_alive("step 2")

        color_code = self.config.phone_config.color.value
        logger.info(f"   Selecting color: {color_code}")

        color_selector = DimensionSelectors.build_color_selector(color_code)

        result = await self.finder.find_and_click(
            xpath=color_selector.xpath,
            regex_pattern=color_selector.regex_pattern,
            description=f"Color: {color_code}",
            delay_after_click=FAST,
        )

        if not result.found:
            raise Exception(f"Failed to select color: {color_code}")

        logger.info(f"✅ Color selected: {color_code} ({result.strategy.value})")
        self.order_result["color_selected"] = color_code

    # ------------------------------------------------------------------
    # Step 3: Storage
    # ------------------------------------------------------------------
    async def _step_select_storage(self):
        logger.info("\n📍 STEP 3: Select Storage")
        self._ensure_alive("step 3")

        storage_code = self.config.phone_config.storage.value
        logger.info(f"   Selecting storage: {storage_code}")

        storage_selector = DimensionSelectors.build_storage_selector(storage_code)

        result = await self.finder.find_and_click(
            xpath=storage_selector.xpath,
            regex_pattern=storage_selector.regex_pattern,
            description=f"Storage: {storage_code}",
            delay_after_click=FAST,
        )

        if not result.found:
            raise Exception(f"Failed to select storage: {storage_code}")

        logger.info(f"✅ Storage selected: {storage_code} ({result.strategy.value})")
        self.order_result["storage_selected"] = storage_code

    # ------------------------------------------------------------------
    # Step 4: Trade-in
    # ------------------------------------------------------------------
    # CSS candidates for the "no" choices; the configured value is tried first.
    TRADEIN_NO_CSS = [
        'input[data-autom="choose-noTradeIn"]', 'input#noTradeIn',
        'input[id*="noTradeIn" i]', 'input[value*="noTradeIn" i]',
    ]
    APPLECARE_NO_CSS = [
        'input[data-autom="noapplecare"]', 'input#noapplecare',
        'input[id*="noapplecare" i]', 'input[value*="noapplecare" i]',
    ]
    # Visible label text, English and Chinese, used only if the input cannot be found
    TRADEIN_NO_TEXT = (
        r"no trade[- ]?in|不.{0,6}(舊換新|旧换新|折抵|換購|换购)|"
        r"(沒有|没有|無|无).{0,6}(舊換新|旧换新|折抵|換購|换购)"
    )
    APPLECARE_NO_TEXT = (
        r"no applecare|不.{0,8}applecare|(沒有|没有|無|无).{0,8}applecare"
    )

    async def _radio_checked(self, radio) -> bool:
        try:
            return bool(await radio.evaluate("(el) => !!el.checked"))
        except Exception as e:
            self._raise_if_closed(e)
            return False

    # One native click on the input itself. Instant, no scrolling, and the page sees a
    # genuine change. Do NOT set `el.checked = true` first: the page's own tracking then
    # thinks nothing changed and never reveals the next question (that was the "stuck
    # after No trade-in" case).
    _FAST_PICK_JS = "(el) => { el.click(); }"

    _OPTION_READY_JS = """(sels) => {
        for (const s of sels) {
            const el = document.querySelector(s);
            if (!el) continue;
            const label = document.querySelector(`label[for="${el.id}"]`) || el.closest("label") || el.parentElement;
            const shown = label && label.getClientRects().length > 0;
            if (!el.disabled && shown) return true;
        }
        return false;
    }"""

    async def _option_ready(self, css_list, timeout: int) -> bool:
        """True once an option is on screen AND enabled. Apple can have the input in the
        page (hidden or disabled) before the question is really available, so merely
        being in the page is not enough to click it."""
        try:
            await self.page.wait_for_function(self._OPTION_READY_JS, arg=list(css_list), timeout=timeout)
            return True
        except Exception as e:
            self._raise_if_closed(e)
            return False

    async def _option_state(self, radio) -> str:
        try:
            return await radio.evaluate(
                """(el) => {
                    const label = document.querySelector(`label[for="${el.id}"]`) || el.closest("label");
                    return JSON.stringify({id: el.id, disabled: el.disabled, checked: el.checked,
                        labelShown: !!(label && label.getClientRects().length),
                        html: el.outerHTML.slice(0, 200),
                        context: (el.closest("fieldset, section, div") || el).innerText.slice(0, 120)});
                }""")
        except Exception as e:
            self._raise_if_closed(e)
            return "unavailable"

    async def _select_radio(self, name: str, css_list, text_rx: str):
        """Select a radio option, quickly.

        Normally one click is enough and it returns the moment the box is checked.
        Slower fallbacks (a real label click, then the label's visible text) run
        only if that first click did not stick. Raises if nothing works, so a wrong
        option is never carried into the order.
        """
        await self._wait_any(", ".join(css_list), 10000, state="attached")
        if not await self._option_ready(css_list, 6000):
            logger.warning(f"   {name}: option is in the page but not enabled/visible yet; trying anyway")

        # Use the first selector that really exists (the exact one, not a broad match)
        radio = None
        for css in css_list:
            loc = self.page.locator(css)
            if await loc.count():
                radio = loc.first
                break
        if radio is None:
            raise Exception(f"Could not find the '{name}' option on the page")

        if await self._radio_checked(radio):
            logger.info(f"   ✅ {name} selected")
            return

        # 1) the original fast click
        try:
            await radio.evaluate(self._FAST_PICK_JS)
        except Exception as e:
            self._raise_if_closed(e)
        if await self._wait_checked(radio, 1500):
            logger.info(f"   ✅ {name} selected")
            return

        # 2) a real click on the visible label
        try:
            rid = await radio.get_attribute("id")
            label = (self.page.locator(f'label[for="{rid}"]').first if rid
                     else radio.locator("xpath=ancestor::label[1]"))
            await label.click(timeout=2500)
        except Exception as e:
            self._raise_if_closed(e)
        if await self._wait_checked(radio, 1000):
            logger.info(f"   ✅ {name} selected (label click)")
            return

        # 3) the label found by its visible text
        try:
            import re as _re
            await self.page.get_by_text(_re.compile(text_rx, _re.I)).first.click(timeout=2000)
        except Exception as e:
            self._raise_if_closed(e)
        if await self._wait_checked(radio, 1000):
            logger.info(f"   ✅ {name} selected (text click)")
            return

        # 4) last resort, the older forced pick: tick the box and fire the events
        try:
            await radio.evaluate(
                """(el) => { el.checked = true;
                    el.dispatchEvent(new Event('input', {bubbles: true}));
                    el.dispatchEvent(new Event('change', {bubbles: true}));
                    el.dispatchEvent(new Event('click', {bubbles: true})); }""")
        except Exception as e:
            self._raise_if_closed(e)
        if await self._wait_checked(radio, 800):
            logger.warning(f"   ⚠ {name} selected by forcing the box (page may not have registered it)")
            return

        raise Exception(f"Could not select '{name}' - the option did not stay selected | {await self._option_state(radio)}")

    async def _step_select_tradein(self):
        logger.info("\n📍 STEP 4: Select Trade-In Option")
        self._ensure_alive("step 4")

        tradein_option = self.config.options.trade_in.value
        logger.info(f"   Trade-in option requested: {tradein_option}")
        css = [f'input[data-autom="{tradein_option}"]'] + self.TRADEIN_NO_CSS
        await self._select_radio("No trade-in", css, self.TRADEIN_NO_TEXT)
        self.order_result["tradein_selected"] = tradein_option

    # ------------------------------------------------------------------
    # Step 5: AppleCare
    # ------------------------------------------------------------------
    async def _real_click_option(self, css_list) -> bool:
        """A genuine mouse click on the option's label. Used to nudge the page when a
        scripted click was ticked on screen but the page did not react to it."""
        for css in css_list:
            loc = self.page.locator(css)
            if not await loc.count():
                continue
            radio = loc.first
            try:
                rid = await radio.get_attribute("id")
                label = (self.page.locator(f'label[for="{rid}"]').first if rid
                         else radio.locator("xpath=ancestor::label[1]"))
                await label.click(timeout=2000)
                return True
            except Exception as e:
                self._raise_if_closed(e)
        return False

    async def _step_select_applecare(self):
        logger.info("\n📍 STEP 5: Select AppleCare Option")
        self._ensure_alive("step 5")

        applecare_option = self.config.options.applecare.value
        logger.info(f"   AppleCare option requested: {applecare_option}")
        css = [f'input[data-autom="{applecare_option}"]'] + self.APPLECARE_NO_CSS
        union = ", ".join(css)

        # The AppleCare question appears only after the page registers the trade-in
        # answer. If it does not show up quickly, recover step by step.
        tradein_css = [f'input[data-autom="{self.config.options.trade_in.value}"]'] + self.TRADEIN_NO_CSS
        if not await self._option_ready(css, 2500):
            logger.warning("   AppleCare options not available yet; clicking 'No trade-in' again")
            await self._real_click_option(tradein_css)
            if not await self._option_ready(css, 2000):
                # The box is ticked but the page never noticed (clicking an already-ticked
                # radio does nothing). Pick the other trade-in answer, then "No" again, so
                # the page sees a real change.
                logger.warning("   Still nothing; toggling the trade-in answer so the page registers it")
                await self._real_click_option(['input[data-autom="choose-tradeIn"]', 'input#tradeIn',
                                               'input[id*="tradeIn" i]:not([id*="no" i])'])
                await self.page.wait_for_timeout(300)
                await self._real_click_option(tradein_css)
                if not await self._option_ready(css, 5000):
                    await self._wait_spinners(3000)
                    if not await self._option_ready(css, 5000):
                        raise Exception("AppleCare options never became available after selecting No trade-in")

        await self._select_radio("No AppleCare", css, self.APPLECARE_NO_TEXT)
        self.order_result["applecare_selected"] = applecare_option

    # ------------------------------------------------------------------
    # Step 6: Add to Bag
    # ------------------------------------------------------------------
    async def _step_purchase_button(self):
        logger.info("\n📍 STEP 6: Click Add to Bag Button")
        self._ensure_alive("step 6")

        # The page can reset choices while it updates, so confirm both once more.
        await self._select_radio(
            "No trade-in",
            [f'input[data-autom="{self.config.options.trade_in.value}"]'] + self.TRADEIN_NO_CSS,
            self.TRADEIN_NO_TEXT)
        await self._select_radio(
            "No AppleCare",
            [f'input[data-autom="{self.config.options.applecare.value}"]'] + self.APPLECARE_NO_CSS,
            self.APPLECARE_NO_TEXT)

        # Make sure 'No AppleCare' is really checked
        try:
            no_applecare = self.page.locator('input[data-autom="noapplecare"]')
            if await no_applecare.count() > 0 and not await no_applecare.first.is_checked():
                logger.info("   Enforcing 'No AppleCare' radio selection...")
                await no_applecare.first.check(force=True)
        except Exception as e:
            self._raise_if_closed(e)
            logger.debug(f"   AppleCare pre-check bypassed: {e}")

        # Price/config spinners; returns at once when none is showing
        await self._wait_spinners(4000)

        # Primary: the finder strategy (known to work). It waits for the button.
        add_to_cart_selector = ActionSelectors.build_add_to_cart_selector()
        result = await self.finder.find_and_click(
            xpath=add_to_cart_selector.xpath,
            regex_pattern=add_to_cart_selector.regex_pattern,
            description="Add to Bag Button",
            delay_after_click=0,
        )

        if result.found:
            logger.info(f"✅ 'Add to Bag' button clicked ({result.strategy.value})")
            self.order_result["button_type"] = "buy"
            return

        # Fallback 1: Playwright locator once the button becomes enabled
        logger.warning("   Finder missed 'Add to Bag', trying locator fallback...")
        add_btn = self.page.locator(
            'button[data-autom="add-to-cart"], button[name="add-to-cart"]'
        ).first

        clicked = False
        try:
            if await self._visible(add_btn, 5000):
                try:
                    handle = await add_btn.element_handle()
                    await self.page.wait_for_function(
                        "(el) => !el.disabled && el.getAttribute('aria-disabled') !== 'true'",
                        arg=handle,
                        timeout=5000,
                    )
                except Exception as e:
                    self._raise_if_closed(e)
                    logger.warning("   Button still disabled after wait; clicking anyway")
                await add_btn.click(force=True)
                clicked = True
                logger.info("✅ 'Add to Bag' clicked via locator fallback")
        except Exception as e:
            self._raise_if_closed(e)
            logger.debug(f"   Locator click failed: {e}")

        # Fallback 2: synthetic JS click
        if not clicked:
            logger.info("   Dispatching synthetic JS click for 'Add to Bag'...")
            clicked = await self.page.evaluate(
                """() => {
                    const btn = document.querySelector('button[data-autom="add-to-cart"]')
                             || document.querySelector('button[name="add-to-cart"]')
                             || Array.from(document.querySelectorAll('button')).find(b => {
                                    const t = (b.textContent || '').trim().toLowerCase();
                                    return t.includes('add to bag') || t.includes('加入購物袋') || t.includes('add to cart');
                                });
                    if (btn) {
                        btn.scrollIntoView({ block: 'center' });
                        btn.click();
                        return true;
                    }
                    return false;
                }"""
            )

        if not clicked:
            raise Exception("Failed to click 'Add to Bag' button after all retries")

        self.order_result["button_type"] = "buy"

    # ------------------------------------------------------------------
    # Step 7: Proceed to checkout
    # ------------------------------------------------------------------
    QUANTITY_CSS = (
        'select[data-autom*="quantity" i], select[id*="quantity" i], '
        'select[name*="quantity" i], select[data-autom*="qty" i], select[class*="quantity" i]'
    )

    REMOVE_CSS = (
        'button[data-autom*="remove" i], button[class*="remove" i], a[class*="remove" i], '
        'button[aria-label*="remove" i], a[aria-label*="remove" i], [data-autom*="remove" i]'
    )

    # False: if the bag cannot be checked or cleaned (unexpected page layout), warn and
    # carry on with the order. True: stop the task instead.
    BAG_STRICT = False

    def _bag_problem(self, msg: str):
        if self.BAG_STRICT:
            raise Exception(msg)
        logger.warning(f"   ⚠ {msg} - continuing without it")
        self.order_result["bag_warning"] = msg[:300]

    async def _bag_units(self) -> int:
        """Total phones in the bag: the sum of every quantity dropdown."""
        try:
            return int(await self.page.evaluate(
                """(css) => [...document.querySelectorAll(css)]
                       .filter(el => el.getClientRects().length > 0)
                       .reduce((t, el) => t + (parseInt(el.value, 10) || 0), 0)""",
                self.QUANTITY_CSS))
        except Exception as e:
            self._raise_if_closed(e)
            return 0

    async def _prune_bag(self):
        """Remove every bag line that is not this task's phone, keeping the best match."""
        info = PRODUCT_REGISTRY.get(self.config.target_product.lower(), {})
        want = {
            "name": info.get("name", ""),
            "storage": self.config.phone_config.storage.value,
            "color": self.config.phone_config.color.value,
            "selectCss": self.QUANTITY_CSS,
        }
        for _ in range(8):
            n = await self.page.locator(self.QUANTITY_CSS).locator("visible=true").count()
            if n <= 1:
                return
            res = await self.page.evaluate(
                """(a) => {
                    const vis = e => e.getClientRects().length > 0;
                    const sels = [...document.querySelectorAll(a.selectCss)].filter(vis);
                    const norm = t => (t || '').toLowerCase().replace(/[^a-z0-9]/g, '');
                    const name = norm(a.name);
                    const nameRx = new RegExp(name + (name.endsWith('max') ? '' : '(?!max)'));
                    const rows = sels.map(sel => {
                        let el = sel;
                        while (el.parentElement && [...el.parentElement.querySelectorAll(a.selectCss)].filter(vis).length === 1) el = el.parentElement;
                        const text = norm(el.innerText);
                        let score = 0;
                        if (nameRx.test(text)) score += 4;
                        if (text.includes(norm(a.storage))) score += 2;
                        if (text.includes(norm(a.color))) score += 2;
                        return {el, score, text: text.slice(0, 80)};
                    });
                    const best = Math.max(...rows.map(r => r.score));
                    const keep = rows.findIndex(r => r.score === best);
                    const ties = rows.filter(r => r.score === best).length;
                    if (best < 4) return {ok: false, why: 'no bag line matches ' + a.name, texts: rows.map(r => r.text), html: rows.map(r => r.el.outerHTML.slice(0, 250))};
                    // identical lines (same phone twice): keep the first, remove the rest
                    const victim = rows.findIndex((r, i) => i !== keep);
                    const btn = rows[victim].el.querySelector(a.removeCss);
                    if (!btn) return {ok: false, why: 'no Remove button found for an extra bag item', texts: rows.map(r => r.text), html: rows.map(r => r.el.outerHTML.slice(0, 250))};
                    btn.setAttribute('data-aos-remove', '1');
                    return {ok: true, removed: rows[victim].text, ties};
                }""",
                {**want, "removeCss": self.REMOVE_CSS},
            )
            if not res.get("ok"):
                self._bag_problem(f"Could not clean the bag: {res.get('why')} | lines={res.get('texts')} | html={res.get('html')}")
                return
            logger.warning(f"   Removing extra bag item: {res.get('removed')}")
            await self.page.locator('[data-aos-remove="1"]').first.click(force=True)
            await self._wait_spinners()
            await self.page.wait_for_timeout(300)
        self._bag_problem("Could not remove the extra items from the bag")

    async def _set_bag_quantity(self):
        """Make sure the bag holds exactly the wanted number of phones.

        A repeated Add to Bag raises the quantity of the same line, so a line with too
        many is set back to the wanted number. Extra lines (other items) are removed,
        keeping the line that matches this task's phone, color and storage.
        """
        qty = int(getattr(self.config.phone_config, "quantity", 1) or 1)
        sel_all = self.page.locator(self.QUANTITY_CSS).locator("visible=true")
        await self._wait_any(self.QUANTITY_CSS, 8000 if qty > 1 else 3000)
        lines = await sel_all.count()
        found_units = await self._bag_units()
        self.order_result["bag_lines_found"] = lines
        self.order_result["bag_units_found"] = found_units
        logger.info(f"   Bag check: {lines} line(s), {found_units} phone(s) found; wanted {qty}")

        if lines == 0:
            if qty > 1:
                raise Exception(
                    f"Quantity {qty} requested but the bag quantity dropdown was not found "
                    "(update QUANTITY_CSS in automation.py)"
                )
            logger.warning("   Could not check the bag contents (no quantity dropdown found)")
            self.order_result["items_in_bag"] = 1
            return
        if lines > 1:
            await self._prune_bag()
            sel_all = self.page.locator(self.QUANTITY_CSS).locator("visible=true")
            lines = await sel_all.count()
            if lines != 1:
                self._bag_problem(f"Bag still shows {lines} quantity boxes after cleaning")
                sel_all = sel_all.first.locator("xpath=.")

        sel = sel_all.first
        current = await sel.input_value()
        if current != str(qty):
            if current.isdigit() and int(current) > qty:
                logger.warning(f"   Bag had {current} phones, reducing to {qty}")
            await sel.select_option(str(qty))
            await sel.evaluate("(el) => el.dispatchEvent(new Event('change', {bubbles: true}))")
            await self._wait_spinners()
            current = await sel.input_value()
            if current != str(qty):
                raise Exception(f"Could not set quantity to {qty} (bag shows {current})")
        final_units = await self._bag_units()
        removed = max(0, found_units - final_units)
        self.order_result["bag_removed"] = removed
        if removed:
            logger.warning(f"   Removed {removed} extra phone(s) from the bag")
        logger.info(f"   ✅ Bag holds {final_units} phone(s) (wanted {qty})")
        self.order_result["quantity"] = qty
        self.order_result["items_in_bag"] = final_units

    # ------------------------------------------------------------------
    # Step 7: Proceed to Checkout (Bag -> Checkout)
    # ------------------------------------------------------------------
    async def _step_proceed_checkout(self):
        logger.info("\n📍 STEP 7: Proceed to Checkout (Bag -> Checkout)")
        self._ensure_alive("step 7")

        # 1. Quick check for 'Review Bag' overlay vs direct checkout availability
        await self._wait_any(f"{REVIEW_BAG_CSS}, {CHECKOUT_CSS}", 10000)

        review_btn = self.page.locator(REVIEW_BAG_CSS).first
        try:
            if await review_btn.is_visible(timeout=800):
                await review_btn.click(force=True, no_wait_after=True)
                logger.info("   ✅ Clicked 'Review Bag' overlay")
                await self._wait_any(CHECKOUT_CSS, 8000)
        except Exception as e:
            self._raise_if_closed(e)
            logger.debug(f"   Review bag check skipped/passed: {e}")

        await self._set_bag_quantity()

        # 2. Execute Checkout Click with immediate JS dispatch fallback
        proceed_selector = ActionSelectors.build_proceed_selector()
        result = await self.finder.find_and_click(
            xpath=proceed_selector.xpath,
            regex_pattern=proceed_selector.regex_pattern,
            description="Standard Check Out Button",
            delay_after_click=0,
        )

        if result.found:
            logger.info("✅ 'Check Out' button clicked successfully via finder")
        else:
            logger.info("   ⚡ Standard click bypassed, executing direct JS checkout dispatch...")
            clicked = await self.page.evaluate(
                """() => {
                    const selectors = [
                        "#shoppingCart\\\\.actions\\\\.navCheckoutOtherPayments",
                        "#shoppingCart\\\\.actions\\\\.navCheckout",
                        "#shoppingBag\\\\.actions\\\\.checkout",
                        'button[data-autom="checkout"]',
                        ".rs-bag-checkout-otheroptions button",
                        ".rs-bag-checkout-mainbutton button"
                    ];
                    for (const s of selectors) {
                        const btn = document.querySelector(s);
                        if (btn) {
                            btn.disabled = false;
                            btn.scrollIntoView({ block: 'center' });
                            btn.click();
                            return true;
                        }
                    }
                    return false;
                }"""
            )
            if not clicked:
                raise Exception("Failed to locate or click standard 'Check Out' button")
            logger.info("✅ 'Check Out' button triggered via JS dispatch")

        # 3. FAST DOM RACE: Don't block on full URL navigation; proceed the millisecond
        # Guest button, Sign-in, or Shipping DOM elements mount.
        try:
            done, _ = await asyncio.wait(
                [
                    asyncio.create_task(self.page.locator(GUEST_CSS).first.wait_for(state="visible", timeout=12000)),
                    asyncio.create_task(
                        self.page.locator(FIRST_NAME_CSS).first.wait_for(state="visible", timeout=12000)),
                    asyncio.create_task(self.page.locator(DELIVERY_CSS).first.wait_for(state="visible", timeout=12000)),
                ],
                return_when=asyncio.FIRST_COMPLETED,
            )
            if done:
                logger.info("   ✅ Successfully transitioned to Checkout DOM state")
        except Exception as e:
            self._raise_if_closed(e)
            logger.warning(f"   ⚠️ Transition check fallback: {self.page.url}")

        self.order_result["proceed_checkout"] = True

    # ------------------------------------------------------------------
    # Step 8: Guest checkout
    # ------------------------------------------------------------------
    async def _step_guest_checkout(self):
        logger.info("\n📍 STEP 8: Guest Checkout")
        self._ensure_alive("step 8")

        # Wait for either Guest Button OR direct Shipping Form elements
        await self._wait_any(f"{GUEST_CSS}, {FIRST_NAME_CSS}, {FULFILLMENT_CSS}, {DELIVERY_CSS}", 15000)

        guest = self.page.locator(GUEST_CSS).first
        try:
            if await guest.is_visible(timeout=1000):
                try:
                    # Fast click without network-idle blocking
                    await guest.click(force=True, no_wait_after=True, timeout=2000)
                except Exception:
                    # Direct JS trigger fallback if overlay intercepts standard click
                    await guest.evaluate("el => el.click()")
                logger.info("✅ Guest checkout clicked successfully")
            else:
                logger.info("   No guest button shown; already on delivery/shipping step")
        except Exception as e:
            self._raise_if_closed(e)
            logger.warning(f"   Guest click skipped/failed: {e}")

        self.order_result["guest_checkout"] = True

    # ------------------------------------------------------------------
    # Step 9: Shipping address
    # ------------------------------------------------------------------
    async def _step_shipping_address(self):
        logger.info("\n📍 STEP 9: Fill Shipping Address")
        self._ensure_alive("step 9")

        shipping = self.config.shipping_address

        # 1. Detect delivery mode / fulfillment setup
        delivery_btn = self.page.locator(DELIVERY_CSS).first
        ful_locator = self.page.locator(FULFILLMENT_CSS).first
        first_name_input = self.page.locator(FIRST_NAME_CSS).first

        await self._wait_any(f"{DELIVERY_CSS}, {FULFILLMENT_CSS}, {FIRST_NAME_CSS}", 15000)

        # Click delivery option if displayed
        try:
            if await delivery_btn.is_visible(timeout=1000):
                await delivery_btn.click(force=True, no_wait_after=True)
                logger.info("   ✅ Selected 'I’d like it delivered'")
                await self._wait_any(f"{FULFILLMENT_CSS}, {FIRST_NAME_CSS}", 8000)
        except Exception as e:
            self._raise_if_closed(e)

        # Click fulfillment continue button if form isn't actively exposed
        try:
            if not await first_name_input.is_visible(timeout=800) and await ful_locator.is_visible(timeout=800):
                await ful_locator.click(force=True, no_wait_after=True)
                logger.info("   ✅ Clicked 'Continue to Shipping Address'")
        except Exception as e:
            self._raise_if_closed(e)

        # 2. Ensure Shipping Input Form is ready
        try:
            await first_name_input.wait_for(state="visible", timeout=10000)
        except Exception as e:
            self._raise_if_closed(e)
            logger.warning("   ⚠️ Form fields delayed, retrying fulfillment button click...")
            if await ful_locator.is_visible(timeout=1000):
                await ful_locator.click(force=True, no_wait_after=True)
            await first_name_input.wait_for(state="visible", timeout=10000)

        logger.info("   ⚡ Filling shipping address fields...")

        # Fast non-blocking field fills
        await first_name_input.fill(shipping.firstName)
        await self.page.locator('[data-autom="form-field-lastName"]').fill(shipping.lastName)
        await self.page.locator('[data-autom="form-field-street"]').fill(shipping.street)

        if shipping.street2:
            await self.page.locator('[data-autom="form-field-street2"]').fill(shipping.street2)

        if shipping.isBusinessAddress:
            try:
                biz_checkbox = self.page.locator(
                    'label[for="checkout.shipping.addressSelector.newAddress.address.isBusinessAddress"] .form-checkbox-indicator'
                )
                if await biz_checkbox.is_visible(timeout=1000):
                    await biz_checkbox.click(force=True)
            except Exception as e:
                self._raise_if_closed(e)

        # 3. Email field typing with reactive event trigger
        email_field = self.page.locator(
            'fieldset.rs-shipping-addresscontact input[data-autom="form-field-emailAddress"]')
        await email_field.wait_for(state="visible", timeout=5000)
        await email_field.click(force=True)
        # Reduced keypress delay from 15ms to 5ms for maximum throughput while preserving reactive events
        await email_field.press_sequentially(shipping.email, delay=5)
        await email_field.press("Tab")

        # Mobile Phone Fill
        await self.page.locator('[data-autom="form-field-mobilePhone"]').fill(shipping.mobilePhone)

        # Submit Shipping Address
        continue_btn = self.page.locator('[data-autom="shipping-continue-button"]')
        await continue_btn.click(force=True)
        logger.info("✅ Shipping address submitted successfully")

    # ------------------------------------------------------------------
    # Step 10: Payment
    # ------------------------------------------------------------------
    async def _step_payment_info(self):
        logger.info("\n📍 STEP 10: Fill Payment Information")
        self._ensure_alive("step 10")

        payment = self.config.payment
        card_radio = self.page.locator(
            'label[for="checkout.billing.billingoptions.credit"]'
        ).first
        card_num_input = self.page.locator('[data-autom="card-number-input"]')

        # The payment step is ready when the card radio or the number field shows
        await self._wait_any(
            'label[for="checkout.billing.billingoptions.credit"], [data-autom="card-number-input"]',
            20000,
        )

        try:
            if not await card_num_input.is_visible() and await card_radio.is_visible():
                await card_radio.click()
        except Exception as e:
            self._raise_if_closed(e)
            logger.warning(f"   ⚠️ Could not select credit card radio, continuing: {e}")

        await card_num_input.wait_for(state="visible", timeout=10000)
        await card_num_input.fill(payment.cardNumber)
        await self.page.locator('[data-autom="expiration-input"]').fill(payment.expiration)
        await self.page.locator('[data-autom="security-code-input"]').fill(payment.cvv)

        try:
            await self.page.locator('[data-autom="shippingAddressCheckbox"]').check(force=True)
        except Exception as e:
            self._raise_if_closed(e)
            logger.debug(f"   Shipping address checkbox check skipped: {e}")

        logger.info("✅ Payment details populated successfully")

    # ------------------------------------------------------------------
    # Step 11: Review and place order
    # ------------------------------------------------------------------
    async def _capture_delivery_info(self):
        """Read the delivery estimate (and a tracking number, if one is shown) from the
        confirmation page. Best effort: it never fails the order."""
        try:
            info = {}
            js = r"""() => {
                    const txt = (document.body.innerText || '').replace(/\r/g, '');
                    const lines = txt.split('\n').map(l => l.trim()).filter(Boolean);
                    const kw = /(送貨日期|送货日期|送貨|送货|送達|送达|到貨|到货|到達|到达|預計|预计|發貨|发货|delivery|deliver|arrives?|arrival|expected|estimated|ships?)/i;
                    const dateRx = /\d{1,4}[\/.-]\d{1,2}[\/.-]\d{1,4}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:,?\s+\d{4})?|\d{4}年\d{1,2}月\d{1,2}日|\d{1,2}月\d{1,2}日|(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,?\s+\d{1,2}\s+[A-Za-z]{3,9}(?:\s+\d{4})?|\d{1,2}\s+[A-Za-z]{3,9}(?:\s+\d{4})?/g;
                    let delivery = '', fallback = '';
                    for (let i = 0; i < lines.length && !delivery; i++) {
                        if (!kw.test(lines[i])) continue;
                        let cand = lines[i];
                        if (!/\d/.test(cand) && lines[i + 1]) cand += ' ' + lines[i + 1];
                        const dates = cand.match(dateRx);
                        if (dates && dates.length >= 2) delivery = dates[0] + ' - ' + dates[1];
                        else if (dates && dates.length === 1) delivery = dates[0];
                        else if (!fallback) fallback = cand.slice(0, 120);
                    }
                    const t = txt.match(/tracking[^\n]{0,20}?(?:number|no\.?|#)?\s*[:\-]?\s*([A-Z0-9]{8,})/i)
                           || txt.match(/(?:追蹤|物流|運單)[^\n]{0,10}[:：]\s*([A-Z0-9]{8,})/);
                    return {delivery: delivery || fallback, tracking: t ? t[1] : ''};
                }"""
            for attempt in range(6):  # the date can load a moment after the order number
                info = await self.page.evaluate(js)
                if info.get("delivery"):
                    break
                await self.page.wait_for_timeout(1500)
            self.order_result["delivery_estimate"] = info.get("delivery", "")
            self.order_result["tracking_number"] = info.get("tracking", "")
            logger.info(f"   Delivery: {info.get('delivery') or 'not shown on the confirmation page'}")
        except Exception as e:
            self._raise_if_closed(e)
            logger.debug(f"   Could not read delivery info: {e}")

    async def _step_place_order(self):
        logger.info("\n📍 STEP 11: Review and Place Order")
        self._ensure_alive("step 11")

        # 11a: let validation settle, blur CVV to commit it
        await self._wait_spinners(5000)
        try:
            await self.page.locator('[data-autom="security-code-input"]').blur()
        except Exception as e:
            self._raise_if_closed(e)

        # 11b: click "Review Your Order" as soon as it is visible
        logger.info("   Clicking 'Review Your Order' button...")
        review_btn = await self._wait_any(REVIEW_ORDER_CSS, 10000)

        review_clicked = False
        if review_btn is not None:
            try:
                await review_btn.scroll_into_view_if_needed()
                await review_btn.click(force=True)
                review_clicked = True
                logger.info("   ✅ Clicked review continue button")
            except Exception as e:
                self._raise_if_closed(e)

        if not review_clicked:
            review_clicked = await self.page.evaluate(
                """() => {
                    const btn = document.querySelector('[data-autom="continue-button-review"]')
                             || document.getElementById('rs-checkout-continue-button-bottom');
                    if (btn) { btn.click(); return true; }
                    return false;
                }"""
            )
            if not review_clicked:
                logger.warning("   ⚠️ Review button not clicked; page may already be on review pane")

        # 11c: wait for the final button to appear after the review transition
        logger.info("   Waiting for review pane & 'Place Your Order' transition...")
        place_btn_locator = await self._wait_any(PLACE_ORDER_CSS, 20000)
        if place_btn_locator is None:
            # Same button id as the review step, once it has morphed
            place_btn_locator = await self._wait_any("#rs-checkout-continue-button-bottom", 5000)
        if place_btn_locator is not None:
            logger.info("   Found final 'Place Order' element")

        # 11d: click "Place Your Order"
        order_placed = False

        if place_btn_locator:
            try:
                await place_btn_locator.scroll_into_view_if_needed()
                await place_btn_locator.click(force=True)
                order_placed = True
                logger.info("   ✅ Clicked 'Place Your Order' button")
            except Exception as e:
                self._raise_if_closed(e)
                logger.debug(f"   Locator click failed: {e}")

        if not order_placed:
            logger.info("   Dispatching synthetic JS click for 'Place Your Order'...")
            order_placed = await self.page.evaluate(
                """() => {
                    const btn = document.querySelector('button[data-autom="place-order-button"]')
                             || document.querySelector('button[data-autom="continue-button-placeOrder"]')
                             || document.getElementById('rs-checkout-continue-button-bottom')
                             || Array.from(document.querySelectorAll('button')).find(b => {
                                    const t = (b.textContent || '').toLowerCase();
                                    return t.includes('place your order') || t.includes('提交訂單') || t.includes('place order');
                                });
                    if (btn) {
                        btn.scrollIntoView({ block: 'center' });
                        btn.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
                        btn.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true }));
                        btn.click();
                        return true;
                    }
                    return false;
                }"""
            )

        if not order_placed:
            raise Exception("Could not locate or click the final 'Place Order' button.")

        # 11e: capture the confirmation the moment the order number appears
        logger.info("   Waiting for order confirmation...")
        order_number = None
        try:
            order_number_el = self.page.locator('[data-autom="order-number"]').first
            if await self._visible(order_number_el, 30000):
                order_number = (await order_number_el.text_content() or "").strip()
        except Exception as e:
            self._raise_if_closed(e)

        await self._capture_delivery_info()

        self.order_result["order_placed"] = True
        self.order_result["order_number"] = order_number or "CONFIRMED_PENDING_PARSING"
        self.order_result["timestamp"] = datetime.now().isoformat()

        logger.info(
            f"✅ Order completed successfully! Reference: {self.order_result['order_number']}"
        )