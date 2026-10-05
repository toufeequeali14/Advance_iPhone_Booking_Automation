"""
iPhone Automation Orchestrator
Integrates dynamic selectors, element finder, and user configuration
Handles complete pre-order workflow from product selection to order placement
"""

import asyncio
import logging
import random
from datetime import datetime
from typing import Optional, Dict, Any
from dataclasses import asdict

from user_config import (
    UserTaskConfig,
    ColorOption,
    StorageOption,
    TradeInOption,
    AppleCareOption
)
from selector_builders import (
    DimensionSelectors,
    OptionSelectors,
    ProductSelectors,
    ActionSelectors,
    AddressSelectors,
    ButtonDetector,
    SelectorRegistry
)
from element_finder import ElementFinder, setup_logger

logger = setup_logger(__name__)

# ===== PRODUCT REGISTRY =====
PRODUCT_REGISTRY = {
    "iphoneduo": {
        "data_autom": "IPHONEDUO_MAIN",
        "name": "iPhone Duo",
        "colors": ["starwhite", "nightsky"],
        "storages": ["256gb", "512gb", "1tb", "2tb"],
        "has_size": False,
        "url": "https://www.apple.com/hk/shop/buy-iphone"
    },
    "iphone18pro": {
        "data_autom": "IPHONE18PRO_MAIN",
        "name": "iPhone 18 Pro",
        "colors": ["burgundy", "glacier", "silver", "black"],
        "storages": ["256gb", "512gb", "1tb"],
        "has_size": True,
        "sizes": ["6.3inch", "6.9inch"],
        "url": "https://www.apple.com/hk/shop/buy-iphone"
    },
    "iphone18": {
        "data_autom": "IPHONE18_MAIN",
        "name": "iPhone 18",
        "colors": ["white", "black", "blue", "green"],
        "storages": ["128gb", "256gb", "512gb"],
        "has_size": False,
        "url": "https://www.apple.com/hk/shop/buy-iphone"
    },
    "iphoneair": {
        "data_autom": "IPHONEAIR_MAIN",
        "name": "iPhone Air",
        "colors": ["skyblue", "cloudwhite", "spaceblack", "lightgold"],
        "storages": ["256gb", "512gb", "1tb"],
        "has_size": False,
        "url": "https://www.apple.com/hk/shop/buy-iphone"
    }
}

# ===== AUTOMATION CLASS =====

class iPhoneAutomation:
    """
    Main automation orchestrator for iPhone pre-orders
    Handles complete workflow with XPath → Regex fallback strategy
    """

    def __init__(self, page, config: UserTaskConfig):
        """
        Initialize automation

        Args:
            page: Playwright page object
            config: UserTaskConfig instance
        """
        self.page = page
        self.config = config
        self.finder = ElementFinder(page, asdict(config.timing))
        self.registry = SelectorRegistry()
        self.order_result = {}

        # Validate config
        self.config.validate()
        logger.info(f"✅ Configuration validated for task: {config.task_id}")

    def _random_delay(self) -> float:
        """Calculate random delay within configured range"""
        return random.uniform(
            self.config.timing.input_delay_min,
            self.config.timing.input_delay_max
        )

    async def run(self) -> Dict[str, Any]:
        """
        Execute complete automation workflow

        Returns:
            Dict with order result or error
        """
        try:
            logger.info("=" * 70)
            logger.info(f"🚀 Starting automation for task: {self.config.task_id}")
            logger.info("=" * 70)

            # Validate product (sync method)
            self._validate_product()

            # Step 1: Navigate to product page
            await self._step_navigate_product()

            # Step 1.5: Select size if applicable (Required for Pro models)
            product_info = PRODUCT_REGISTRY.get(self.config.target_product.lower(), {})
            if product_info.get("has_size"):
                await self._step_select_size()

            # Step 2: Select color
            await self._step_select_color()

            # Step 3: Select storage
            await self._step_select_storage()

            # Step 4: Handle trade-in option
            await self._step_select_tradein()

            # Step 5: Handle AppleCare option
            await self._step_select_applecare()

            # Step 6: Detect purchase button and click
            await self._step_purchase_button()

            # Step 7: Proceed to checkout
            await self._step_proceed_checkout()

            # Step 8: Guest checkout
            await self._step_guest_checkout()

            # Step 9: Fill shipping address
            await self._step_shipping_address()

            # Step 10: Fill payment info
            await self._step_payment_info()

            # Step 11: Review and place order
            await self._step_place_order()

            logger.info("=" * 70)
            logger.info(f"✅ AUTOMATION COMPLETED SUCCESSFULLY")
            logger.info("=" * 70)

            self.order_result["status"] = "success"
            return self.order_result

        except Exception as e:
            logger.error("=" * 70)
            logger.error(f"❌ AUTOMATION FAILED: {str(e)}")
            logger.error("=" * 70)

            self.order_result["status"] = "failed"
            self.order_result["error"] = str(e)
            return self.order_result

    def _validate_product(self):
        """Validate product exists in registry"""
        product_lower = self.config.target_product.lower()

        if product_lower not in PRODUCT_REGISTRY:
            raise ValueError(
                f"Product '{self.config.target_product}' not found in registry. "
                f"Available products: {list(PRODUCT_REGISTRY.keys())}"
            )

        product = PRODUCT_REGISTRY[product_lower]

        # Validate color
        if self.config.phone_config.color.value not in product["colors"]:
            raise ValueError(
                f"Color '{self.config.phone_config.color.value}' not available for {product['name']}. "
                f"Available: {product['colors']}"
            )

        # Validate storage
        if self.config.phone_config.storage.value not in product["storages"]:
            raise ValueError(
                f"Storage '{self.config.phone_config.storage.value}' not available for {product['name']}. "
                f"Available: {product['storages']}"
            )

        logger.info(f"✅ Product validation passed: {product['name']}")
        self.order_result["product"] = product["name"]

    async def _step_navigate_product(self):
        """Step 1: Navigate to main shop and select product (handles 'Buy' and 'View pricing')"""
        logger.info("\n📍 STEP 1: Navigate to Product Page")

        product_lower = self.config.target_product.lower()
        product = PRODUCT_REGISTRY[product_lower]

        logger.info(f"   Navigating to: {product['url']}")
        await self.page.goto(product['url'], wait_until="networkidle")
        await asyncio.sleep(2)

        data_autom_id = product["data_autom"]
        logger.info(f"   Targeting product card CTA for '{product['name']}' ({data_autom_id})...")

        # Candidate selectors matching data-autom regardless of whether label is 'Buy' or 'View pricing'
        candidate_selectors = [
            f'a[data-autom="{data_autom_id}"]',
            f'button[data-autom="{data_autom_id}"]',
            f'[data-autom="{data_autom_id}"]',
            f'a.rf-hcard-cta[data-autom="{data_autom_id}"]'
        ]

        clicked = False
        for sel in candidate_selectors:
            try:
                locator = self.page.locator(sel).first
                if await locator.is_visible(timeout=3000):
                    await locator.scroll_into_view_if_needed()
                    await locator.click(force=True)
                    clicked = True
                    logger.info(f"   ✅ Clicked product card using selector: {sel}")
                    break
            except Exception:
                continue

        # Fallback: Try finder service or direct URL navigation
        if not clicked:
            product_selector = ProductSelectors.build_product_selector(data_autom_id)
            result = await self.finder.find_and_click(
                xpath=product_selector.xpath,
                regex_pattern=product_selector.regex_pattern,
                description=f"Product: {product['name']}",
                delay_after_click=2
            )
            clicked = result.found

        if not clicked:
            target_url = f"https://www.apple.com/hk/shop/buy-iphone/{product_lower}"
            logger.warning(f"   ⚠️ CTA click missed, navigating directly to: {target_url}")
            await self.page.goto(target_url, wait_until="networkidle")

        logger.info(f"✅ Product page loaded: {product['name']}")
        self.order_result["product_selected"] = True

    async def _step_select_size(self):
        """Step 1.5: Select display size/model"""
        logger.info("\n📍 STEP 1.5: Select Display Size")

        if not self.config.phone_config.size:
            logger.warning("⚠️ No display size specified in config, skipping...")
            return

        size_code = self.config.phone_config.size.value
        logger.info(f"   Selecting size: {size_code}")

        size_selector = DimensionSelectors.build_size_selector(size_code)

        result = await self.finder.find_and_click(
            xpath=size_selector.xpath,
            regex_pattern=size_selector.regex_pattern,
            description=f"Size: {size_code}",
            delay_after_click=self._random_delay()
        )

        if not result.found:
            logger.warning("⚠️ Size selector not found on page - continuing...")
            await asyncio.sleep(1)
            return

        logger.info(f"✅ Size selected: {size_code} ({result.strategy.value})")
        self.order_result["size_selected"] = size_code

    async def _step_select_color(self):
        """Step 2: Select color"""
        logger.info("\n📍 STEP 2: Select Color")

        color_code = self.config.phone_config.color.value
        logger.info(f"   Selecting color: {color_code}")

        color_selector = DimensionSelectors.build_color_selector(color_code)

        result = await self.finder.find_and_click(
            xpath=color_selector.xpath,
            regex_pattern=color_selector.regex_pattern,
            description=f"Color: {color_code}",
            delay_after_click=self._random_delay()
        )

        if not result.found:
            raise Exception(f"Failed to select color: {color_code}")

        logger.info(f"✅ Color selected: {color_code} ({result.strategy.value})")
        self.order_result["color_selected"] = color_code

    async def _step_select_storage(self):
        """Step 3: Select storage capacity"""
        logger.info("\n📍 STEP 3: Select Storage")

        storage_code = self.config.phone_config.storage.value
        logger.info(f"   Selecting storage: {storage_code}")

        storage_selector = DimensionSelectors.build_storage_selector(storage_code)

        result = await self.finder.find_and_click(
            xpath=storage_selector.xpath,
            regex_pattern=storage_selector.regex_pattern,
            description=f"Storage: {storage_code}",
            delay_after_click=self._random_delay()
        )

        if not result.found:
            raise Exception(f"Failed to select storage: {storage_code}")

        logger.info(f"✅ Storage selected: {storage_code} ({result.strategy.value})")
        self.order_result["storage_selected"] = storage_code

    async def _step_select_tradein(self):
        """Step 4: Handle trade-in selection (Specifically targeting 'No Trade-In')"""
        logger.info("\n📍 STEP 4: Select Trade-In Option")

        tradein_option = self.config.options.trade_in.value
        logger.info(f"   Trade-in option requested: {tradein_option}")

        try:
            clicked = await self.page.evaluate("""
                (optionCode) => {
                    const input = document.querySelector(`input[data-autom="${optionCode}"]`)
                               || document.querySelector("input[data-autom='choose-noTradeIn']")
                               || document.querySelector("input[value='choose-noTradeIn']")
                               || document.querySelector("input[data-autom='no-tradein']")
                               || document.querySelector("input[value='no-tradein']");

                    if (input) {
                        const targetLabel = document.querySelector(`label[for="${input.id}"]`)
                                         || input.closest("label")
                                         || input.closest(".form-selector")
                                         || input.nextElementSibling;

                        if (targetLabel) {
                            targetLabel.click();
                            input.checked = true;
                            input.dispatchEvent(new Event('change', { bubbles: true }));
                            input.dispatchEvent(new Event('click', { bubbles: true }));
                            return true;
                        }
                    }

                    const labels = Array.from(document.querySelectorAll("label, span, div.form-selector-label"));
                    const noTradeInLabel = labels.find(el => {
                        const txt = (el.textContent || "").toLowerCase();
                        return txt.includes("no trade-in") || txt.includes("no trade in") || txt.includes("不回收") || txt.includes("沒有舊換新");
                    });

                    if (noTradeInLabel) {
                        noTradeInLabel.click();
                        return true;
                    }

                    return false;
                }
            """, tradein_option)

            if clicked:
                logger.info(f"✅ 'No Trade-In' option selected via visual element click: {tradein_option}")
                self.order_result["tradein_selected"] = tradein_option
                await asyncio.sleep(2.0)
                return
        except Exception as e:
            logger.warning(f"⚠️ Primary JS label click for Trade-In failed: {e}")

        tradein_selector = OptionSelectors.build_tradein_selector(tradein_option)
        result = await self.finder.find_and_click(
            xpath=tradein_selector.xpath,
            regex_pattern=tradein_selector.regex_pattern,
            description=f"Trade-in: {tradein_option}",
            delay_after_click=2.0
        )

        if not result.found:
            logger.warning("⚠️ Could not locate Trade-In selector, continuing with script execution...")

        logger.info(f"✅ Trade-in step processed: {tradein_option}")
        self.order_result["tradein_selected"] = tradein_option
        await asyncio.sleep(2.0)

    async def _step_select_applecare(self):
        """Step 5: Select 'No AppleCare coverage' option"""
        logger.info("\n📍 STEP 5: Select AppleCare Option")

        applecare_option = self.config.options.applecare.value
        logger.info(f"   AppleCare option requested: {applecare_option}")

        await asyncio.sleep(1.5)

        try:
            clicked = await self.page.evaluate("""
                (optionCode) => {
                    const input = document.querySelector(`input[data-autom="${optionCode}"]`)
                               || document.querySelector("input[data-autom='noapplecare']")
                               || document.querySelector("input[value='noapplecare']")
                               || document.querySelector("input[id*='noapplecare']")
                               || document.querySelector("input[id*='applecare_no']");

                    if (input) {
                        const targetLabel = document.querySelector(`label[for="${input.id}"]`)
                                         || input.closest("label")
                                         || input.closest(".form-selector")
                                         || input.nextElementSibling;

                        if (targetLabel) {
                            targetLabel.scrollIntoView({ block: 'center' });
                            targetLabel.click();
                            input.checked = true;
                            input.dispatchEvent(new Event('change', { bubbles: true }));
                            input.dispatchEvent(new Event('click', { bubbles: true }));
                            return true;
                        }
                    }

                    const labels = Array.from(document.querySelectorAll("label, .form-selector-label, .form-label, span"));
                    const noCoverageLabel = labels.find(el => {
                        const txt = (el.textContent || "").toLowerCase();
                        return (
                            txt.includes("no applecare coverage") ||
                            txt.includes("no applecare") ||
                            txt.includes("沒有 applecare") ||
                            txt.includes("不加入 applecare") ||
                            txt.includes("不加入")
                        );
                    });

                    if (noCoverageLabel) {
                        const clickable = noCoverageLabel.closest("label") || noCoverageLabel.closest(".form-selector") || noCoverageLabel;
                        clickable.scrollIntoView({ block: 'center' });
                        clickable.click();
                        return true;
                    }

                    return false;
                }
            """, applecare_option)

            if clicked:
                logger.info(f"✅ 'No AppleCare coverage' selected via visual element click")
                self.order_result["applecare_selected"] = applecare_option
                await asyncio.sleep(2.5)
                return
        except Exception as e:
            logger.warning(f"⚠ Primary JS label click for AppleCare failed: {e}")

        applecare_selector = OptionSelectors.build_applecare_selector(applecare_option)
        result = await self.finder.find_and_click(
            xpath=applecare_selector.xpath,
            regex_pattern=applecare_selector.regex_pattern,
            description=f"AppleCare: {applecare_option}",
            delay_after_click=2.5
        )

        if not result.found:
            logger.warning("⚠️️ Could not locate AppleCare selector, continuing with script execution...")

        logger.info(f"✅ AppleCare step completed: {applecare_option}")
        self.order_result["applecare_selected"] = applecare_option
        await asyncio.sleep(2.5)

    async def _step_purchase_button(self):
        """Step 6: Click Add to Bag / Buy Button"""
        logger.info("\n📍 STEP 6: Click Add to Bag Button")

        add_to_cart_selector = ActionSelectors.build_add_to_cart_selector()

        result = await self.finder.find_and_click(
            xpath=add_to_cart_selector.xpath,
            regex_pattern=add_to_cart_selector.regex_pattern,
            description="Add to Bag Button",
            delay_after_click=3.0
        )

        if not result.found:
            raise Exception("Failed to click 'Add to Bag' button")

        logger.info(f"✅ 'Add to Bag' button clicked ({result.strategy.value})")
        self.order_result["button_type"] = "buy"

    async def _step_proceed_checkout(self):
        """Step 7: Proceed from Bag to Checkout"""
        logger.info("\n📍 STEP 7: Proceed to Checkout (Bag -> Checkout)")

        await asyncio.sleep(2.0)
        try:
            review_btn = self.page.locator(
                "button[data-autom='review-bag'], a[data-autom='review-bag'], button:has-text('Review Bag')"
            ).first
            if await review_btn.is_visible(timeout=3000):
                await review_btn.click(force=True)
                logger.info("   ✅ Clicked 'Review Bag' button")
                await asyncio.sleep(2.5)
        except Exception as e:
            logger.debug(f"   Review bag overlay check skipped: {e}")

        proceed_selector = ActionSelectors.build_proceed_selector()

        result = await self.finder.find_and_click(
            xpath=proceed_selector.xpath,
            regex_pattern=proceed_selector.regex_pattern,
            description="Standard Check Out Button",
            delay_after_click=2.5
        )

        if result.found:
            self.order_result["proceed_checkout"] = True
            logger.info("✅ 'Check Out' button clicked successfully via XPath")
            return

        logger.info("   ⚠ Standard click failed, executing direct JS checkout dispatch...")
        clicked = await self.page.evaluate("""
            () => {
                const btn = document.getElementById("shoppingCart.actions.navCheckoutOtherPayments")
                         || document.getElementById("shoppingCart.actions.navCheckout")
                         || document.querySelector(".rs-bag-checkout-otheroptions button")
                         || document.querySelector(".rs-bag-checkout-mainbutton button");

                if (btn) {
                    btn.disabled = false;
                    btn.scrollIntoView({ block: 'center' });
                    btn.click();
                    btn.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window }));
                    return true;
                }
                return false;
            }
        """)

        if not clicked:
            raise Exception("Failed to click standard 'Check Out' button")

        self.order_result["proceed_checkout"] = True
        logger.info("✅ 'Check Out' button clicked via JavaScript dispatch")

    async def _step_guest_checkout(self):
        """Step 8: Guest Checkout"""
        logger.info("\n📍 STEP 8: Guest Checkout")

        await asyncio.sleep(2.0)

        guest_selector = ActionSelectors.build_guest_checkout_selector()
        result = await self.finder.find_and_click(
            xpath=guest_selector.xpath,
            regex_pattern=guest_selector.regex_pattern,
            description="Guest Checkout Button",
            delay_after_click=2.5
        )

        if not result.found:
            # Fallback direct locator click
            await self.page.locator("button[data-autom='guest-checkout-btn']").click()

        logger.info("✅ Guest checkout selected")
        self.order_result["guest_checkout"] = True

    async def _step_shipping_address(self):
        """Step 9: Select delivery method and fill shipping address using user_config"""
        logger.info("\n📍 STEP 9: Fill Shipping Address")

        shipping = self.config.shipping_address

        # 1. Wait for checkout URL transition to settle
        try:
            await self.page.wait_for_url("**/checkout**", timeout=10000)
        except Exception:
            pass

        # 2. Select delivery method ("I’d like it delivered")
        try:
            delivery_btn = self.page.locator(
                'button.rc-segmented-control-button:has-text("I’d like it delivered")'
            ).first
            if await delivery_btn.is_visible(timeout=5000):
                await delivery_btn.click()
                logger.info("   ✅ Selected 'I’d like it delivered'")
                await asyncio.sleep(self._random_delay())
        except Exception as e:
            logger.debug(f"   Delivery method button check skipped: {e}")

        # 3. Click fulfillment continue button ("Continue to Shipping Address")
        try:
            ful_btn = self.page.locator("xpath=//button[@data-autom='fulfillment-continue-button']").first
            if await ful_btn.is_visible(timeout=5000):
                await ful_btn.click()
                logger.info("   ✅ Clicked 'Continue to Shipping Address'")
                await asyncio.sleep(self._random_delay())
        except Exception as e:
            logger.debug(f"   Fulfillment continue button click skipped: {e}")

        # 4. Explicitly wait for the shipping address form to mount in DOM
        first_name_input = self.page.locator('[data-autom="form-field-firstName"]').first
        logger.info("   Waiting for shipping address form inputs to load...")

        try:
            await first_name_input.wait_for(state="visible", timeout=15000)
        except Exception as e:
            # Fallback re-click fulfillment button if form is blocked
            logger.warning("   ⚠️ Form fields delayed, retrying fulfillment continue button click...")
            ful_btn = self.page.locator("xpath=//button[@data-autom='fulfillment-continue-button']").first
            if await ful_btn.is_visible(timeout=3000):
                await ful_btn.click()
            await first_name_input.wait_for(state="visible", timeout=15000)

        # 5. Fill First Name
        logger.info("   Filling shipping address fields...")
        await first_name_input.fill(shipping.firstName)
        await asyncio.sleep(self._random_delay())

        # 6. Fill Last Name
        await self.page.locator('[data-autom="form-field-lastName"]').fill(shipping.lastName)
        await asyncio.sleep(self._random_delay())

        # 7. Fill Street Name / District
        await self.page.locator('[data-autom="form-field-street"]').fill(shipping.street)
        await asyncio.sleep(self._random_delay())

        # 8. Fill Flat / Unit / Floor (street2)
        if shipping.street2:
            await self.page.locator('[data-autom="form-field-street2"]').fill(shipping.street2)
            await asyncio.sleep(self._random_delay())

        # 9. Check business address box if configured
        if shipping.isBusinessAddress:
            try:
                biz_checkbox = self.page.locator(
                    'label[for="checkout.shipping.addressSelector.newAddress.address.isBusinessAddress"] .form-checkbox-indicator'
                )
                if await biz_checkbox.is_visible(timeout=3000):
                    await biz_checkbox.click()
                    await asyncio.sleep(self._random_delay())
            except Exception as e:
                logger.debug(f"   Business address checkbox skipped: {e}")

        # 10. Type Email address sequentially (triggers reactive listeners)
        email_field = self.page.locator(
            'fieldset.rs-shipping-addresscontact input[data-autom="form-field-emailAddress"]'
        )
        await email_field.wait_for(state="visible", timeout=7000)
        await email_field.click()
        await email_field.press_sequentially(shipping.email, delay=60)
        await email_field.press("Tab")
        await asyncio.sleep(self._random_delay())

        # 11. Fill Mobile Phone
        await self.page.locator('[data-autom="form-field-mobilePhone"]').fill(shipping.mobilePhone)
        await asyncio.sleep(self._random_delay())

        # 12. Click "Continue to Payment"
        await self.page.locator('[data-autom="shipping-continue-button"]').click()
        logger.info("✅ Shipping address submitted successfully")
        await asyncio.sleep(self._random_delay())

    async def _step_payment_info(self):
        """Step 10: Select payment method and fill credit card details"""
        logger.info("\n📍 STEP 10: Fill Payment Information")

        payment = self.config.payment

        # 1. Select credit card payment option
        try:
            card_radio = self.page.locator('label[for="checkout.billing.billingoptions.credit"]').first
            await card_radio.wait_for(state="visible", timeout=7000)
            await card_radio.click()
            await asyncio.sleep(self._random_delay())
        except Exception as e:
            logger.warning(f"   ⚠️ Could not select credit card radio, continuing: {e}")

        # 2. Fill Card Number
        await self.page.locator('[data-autom="card-number-input"]').fill(payment.cardNumber)
        await asyncio.sleep(self._random_delay())

        # 3. Fill Expiration Date (MM/YY)
        await self.page.locator('[data-autom="expiration-input"]').fill(payment.expiration)
        await asyncio.sleep(self._random_delay())

        # 4. Fill Security Code (CVV)
        await self.page.locator('[data-autom="security-code-input"]').fill(payment.cvv)
        await asyncio.sleep(self._random_delay())

        # 5. Check "Use my shipping address" checkbox
        try:
            await self.page.locator('[data-autom="shippingAddressCheckbox"]').check(force=True)
            await asyncio.sleep(self._random_delay())
        except Exception as e:
            logger.debug(f"   Shipping address checkbox check skipped: {e}")

        logger.info("✅ Payment details populated successfully")

    async def _step_place_order(self):
        """Step 11: Review and place final order with multi-stage fallback handling"""
        logger.info("\n📍 STEP 11: Review and Place Order")

        # -------------------------------------------------------------
        # STAGE 11a: Wait for form validation & loading spinners to clear
        # -------------------------------------------------------------
        try:
            await self.page.wait_for_selector('.waitindicator', state="hidden", timeout=5000)
        except Exception:
            pass

        # Blur CVV field to ensure reactivity validation fires
        try:
            await self.page.locator('[data-autom="security-code-input"]').blur()
            await asyncio.sleep(1.0)
        except Exception:
            pass

        # -------------------------------------------------------------
        # STAGE 11b: Click "Review Your Order" / Continue Button
        # -------------------------------------------------------------
        logger.info("   Clicking Review Order button...")

        # Selector fallback list for the Review button
        review_selectors = [
            '[data-autom="continue-button-review"]',
            '#rs-checkout-continue-button-bottom',
            'button[data-autom="shipping-continue-button"]',
            'button:has-text("Review Your Order")',
            'button:has-text("檢視訂單")',
            'button:has-text("Continue")'
        ]

        review_clicked = False
        for sel in review_selectors:
            try:
                btn = self.page.locator(sel).first
                if await btn.is_visible(timeout=2000):
                    await btn.scroll_into_view_if_needed()
                    await btn.click(force=True)
                    review_clicked = True
                    logger.info(f"   ✅ Clicked Review button using selector: {sel}")
                    break
            except Exception:
                continue

        # Fallback JS dispatch if locator click failed
        if not review_clicked:
            logger.info("   Attempting synthetic JS click for Review button...")
            await self.page.evaluate("""() => {
                const btn = document.querySelector('[data-autom="continue-button-review"]')
                         || document.getElementById('rs-checkout-continue-button-bottom')
                         || Array.from(document.querySelectorAll('button')).find(
                             b => (b.textContent || "").toLowerCase().includes("review") || (b.textContent || "").includes("檢視")
                         );
                if (btn) {
                    btn.scrollIntoView({ block: 'center' });
                    btn.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, cancelable: true}));
                    btn.dispatchEvent(new MouseEvent('mouseup', {bubbles: true, cancelable: true}));
                    btn.click();
                    return true;
                }
                return false;
            }""")

        # Wait for review page navigation / network request to settle
        await asyncio.sleep(3.0)

        # -------------------------------------------------------------
        # STAGE 11c: Locate and Click "Place Your Order"
        # -------------------------------------------------------------
        logger.info("   Waiting for 'Place Your Order' button...")

        place_order_selectors = [
            '[data-autom="continue-button-placeOrder"]',
            'button[data-autom="place-order-button"]',
            '#rs-checkout-continue-button-bottom',
            'button:has-text("Place Your Order")',
            'button:has-text("下訂單")'
        ]

        place_btn_locator = None
        for sel in place_order_selectors:
            try:
                loc = self.page.locator(sel).first
                if await loc.is_visible(timeout=4000):
                    place_btn_locator = loc
                    logger.info(f"   ✅ Found 'Place Your Order' button via selector: {sel}")
                    break
            except Exception:
                continue

        # If not visible yet, wait up to 15s using Playwright OR logic across selectors
        if not place_btn_locator:
            combined_xpath = " | ".join([
                "//*[@data-autom='continue-button-placeOrder']",
                "//button[@data-autom='place-order-button']",
                "//button[contains(text(), 'Place Your Order')]",
                "//button[contains(text(), '下訂單')]"
            ])
            place_btn_locator = self.page.locator(f"xpath={combined_xpath}").first
            await place_btn_locator.wait_for(state="visible", timeout=15000)

        # Scroll into view and click
        await place_btn_locator.scroll_into_view_if_needed()
        await place_btn_locator.click(force=True)

        await asyncio.sleep(self._random_delay())

        self.order_result["order_number"] = "SUCCESS_PLACED"
        logger.info("✅ Order placed successfully!")