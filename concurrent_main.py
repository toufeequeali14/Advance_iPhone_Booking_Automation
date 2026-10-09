# concurrent_main.py
"""
Runs the orders of a manifest in parallel Playwright contexts.
Started by headless_runner.py (the dashboard). The old terminal prompts are gone.
"""

import asyncio
import copy
import csv
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from playwright.async_api import async_playwright

from user_config import (
    UserTaskConfig,
    PhoneConfiguration,
    ProductOptions,
    ShippingAddress,
    PaymentCard,
    TimingConfig,
    ColorOption,
    StorageOption,
    TradeInOption,
    AppleCareOption,
    PhoneSize,
    ProxyConfig,
)
from automation import iPhoneAutomation
from product_registry import PRODUCT_REGISTRY
from element_finder import setup_logger

logger = setup_logger("multi_runner")

# ===== BASE TASK CONFIGURATION =====
# Placeholder values only: every order gets its own phone, quantity, card, address and proxy.

BASE_CONFIG = UserTaskConfig(
    task_id="task_base",
    target_product="iphoneduo",
    phone_config=PhoneConfiguration(
        color=ColorOption.STAR_WHITE,
        storage=StorageOption.GB_256,
        quantity=1,
        size=None,
    ),
    options=ProductOptions(
        trade_in=TradeInOption.NO,
        applecare=AppleCareOption.NO,
        trade_in_serial=None,
    ),
    shipping_address=ShippingAddress(
        firstName="John", lastName="Doe", street="123 Nathan Road",
        street2="Flat A, 10/F, Block 1", email="john.doe@example.com",
        mobilePhone="91234567", isBusinessAddress=True,
    ),
    payment=PaymentCard(cardNumber="4111111111111111", expiration="12/28", cvv="123"),
    proxy=None,
    timing=TimingConfig(
        input_delay_min=0.3, input_delay_max=0.8,
        navigation_timeout=10000, element_timeout=15000,
        max_retries=3, retry_backoff=1.5,
    ),
)


# ===== CSV LOADERS =====

def load_proxies_from_csv(filename: str = "proxies.csv") -> List[ProxyConfig]:
    """Reads proxies from proxies.csv or proxies.txt."""
    proxies = []
    target_file = filename if os.path.exists(filename) else "proxies.txt"

    if not os.path.exists(target_file):
        logger.warning(f"⚠️ Neither '{filename}' nor 'proxies.txt' found. Running tasks unproxied.")
        return proxies

    with open(target_file, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row:
                continue
            line = row[0].strip()
            if not line or line.startswith("#"):
                continue
            try:
                parts = line.split(":")
                if len(parts) == 4:
                    host, port, user, pwd = parts[0], parts[1], parts[2], parts[3]
                    proxies.append(ProxyConfig(server=f"http://{host}:{port}", username=user, password=pwd))
                elif len(parts) == 2:
                    proxies.append(ProxyConfig(server=f"http://{parts[0]}:{parts[1]}"))
            except Exception as e:
                logger.error(f"❌ Failed to parse proxy line '{line}': {e}")

    logger.info(f"✅ Loaded {len(proxies)} proxies from '{target_file}'")
    return proxies


CARD_NAMES: Dict[str, str] = {}   # card number -> name on card (4th column of cards.csv)


def load_cards_from_csv(filename: str = "cards.csv") -> List[PaymentCard]:
    """Reads payment cards from cards.csv or cards.txt."""
    cards = []
    target_file = filename if os.path.exists(filename) else "cards.txt"

    if not os.path.exists(target_file):
        logger.warning(f"⚠️ Neither '{filename}' nor 'cards.txt' found. Using default base card.")
        return cards

    with open(target_file, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row:
                continue
            raw_line = ",".join(row).strip()
            if not raw_line or raw_line.startswith("#"):
                continue
            try:
                parts = raw_line.split(",") if "," in raw_line else raw_line.split(":")
                if len(parts) >= 3:
                    card_num = parts[0].strip().replace(" ", "")
                    exp = parts[1].strip()
                    cvv = parts[2].strip()
                    cards.append(PaymentCard(cardNumber=card_num, expiration=exp, cvv=cvv))
                    if len(parts) >= 4 and parts[3].strip():
                        CARD_NAMES[card_num] = parts[3].strip()
            except Exception as e:
                logger.error(f"❌ Failed to parse card line '{raw_line}': {e}")

    logger.info(f"✅ Loaded {len(cards)} payment cards from '{target_file}'")
    return cards


def load_addresses_from_csv(filename: str = "addresses.csv") -> List[ShippingAddress]:
    """Reads shipping addresses from addresses.csv or addresses.txt."""
    addresses = []
    target_file = filename if os.path.exists(filename) else "addresses.txt"

    if not os.path.exists(target_file):
        logger.warning(f"⚠️ Neither '{filename}' nor 'addresses.txt' found. Using default base address.")
        return addresses

    with open(target_file, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row:
                continue
            if len(row) == 1 and "," in row[0]:
                parts = [p.strip() for p in row[0].split(",")]
            else:
                parts = [p.strip() for p in row]
            if not parts or parts[0].startswith("#"):
                continue
            try:
                first_name = parts[0]
                last_name = parts[1] if len(parts) > 1 else ""
                street = parts[2] if len(parts) > 2 else ""
                street2 = parts[3] if len(parts) > 3 else ""
                email = parts[4] if len(parts) > 4 and parts[4] else f"{first_name.lower()}@example.com"
                phone = parts[5] if len(parts) > 5 and parts[5] else "91234567"
                is_biz = parts[6].lower() in ("true", "1", "yes") if len(parts) > 6 else False
                addresses.append(ShippingAddress(
                    firstName=first_name, lastName=last_name, street=street, street2=street2,
                    email=email, mobilePhone=phone, isBusinessAddress=is_biz,
                ))
            except Exception as e:
                logger.error(f"❌ Failed to parse address row '{row}': {e}")

    logger.info(f"✅ Loaded {len(addresses)} shipping addresses from '{target_file}'")
    return addresses


# ===== ORDER RECORDS =====

REPORTS = Path(__file__).parent / "reports"
ORDERS_CSV = REPORTS / "orders.csv"       # ledger: one row per placed order
ORDER_CSV_DIR = REPORTS / "csv"           # one CSV per placed order
ORDER_COLS = ["unique_id", "line_id", "task_id", "order_number", "tracking_number", "delivery_estimate",
              "product", "color", "storage", "quantity", "bag_found", "bag_removed", "items_in_bag",
              "card_name", "card_last4", "card_expiry", "customer", "email", "completed_at"]


def record_order(config: UserTaskConfig, result: Dict[str, Any]):
    """Write the ledger row and this order's own CSV. Quantity is the one verified in the bag."""
    ORDERS_CSV.parent.mkdir(parents=True, exist_ok=True)
    ORDER_CSV_DIR.mkdir(parents=True, exist_ok=True)
    if ORDERS_CSV.exists():
        try:
            header = ORDERS_CSV.read_text(encoding="utf-8").splitlines()[0].split(",")
        except Exception:
            header = []
        if header != ORDER_COLS:  # older layout: keep it aside so rows do not misalign
            ORDERS_CSV.replace(ORDERS_CSV.with_name(f"orders_old_{time.strftime('%Y%m%d_%H%M%S')}.csv"))
    new = not ORDERS_CSV.exists()
    card = config.payment.cardNumber
    uid = config.unique_id or config.task_id
    row = {
        "unique_id": uid,
        "line_id": config.line_id,
        "task_id": config.task_id,
        "order_number": result.get("order_number", ""),
        "tracking_number": result.get("tracking_number", ""),
        "delivery_estimate": result.get("delivery_estimate", ""),
        "product": PRODUCT_REGISTRY.get(config.target_product, {}).get("name", config.target_product),
        "color": config.phone_config.color.value,
        "storage": config.phone_config.storage.value,
        "quantity": result.get("quantity") or result.get("items_in_bag") or config.phone_config.quantity,
        "bag_found": result.get("bag_units_found", ""),
        "bag_removed": result.get("bag_removed", ""),
        "items_in_bag": result.get("items_in_bag", ""),
        "card_name": CARD_NAMES.get(card, ""),
        "card_last4": card[-4:] if card else "",
        "card_expiry": getattr(config.payment, "expiration", ""),
        "customer": f"{config.shipping_address.firstName} {config.shipping_address.lastName}",
        "email": config.shipping_address.email,
        "completed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with ORDERS_CSV.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ORDER_COLS)
        if new:
            w.writeheader()
        w.writerow(row)
    with (ORDER_CSV_DIR / f"order_{uid}_{config.task_id}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ORDER_COLS)
        w.writeheader()
        w.writerow(row)


# ===== WORKER EXECUTION =====

MAX_WINDOWS = 0          # 0 = every order opens at once
_SEM: Optional[asyncio.Semaphore] = None


def set_max_windows(n: int):
    """Cap on orders running at the same time, shared by every product's run."""
    global MAX_WINDOWS, _SEM
    MAX_WINDOWS = max(0, int(n or 0))
    _SEM = None


def _sem() -> asyncio.Semaphore:
    global _SEM
    if _SEM is None:                       # created inside the running loop
        _SEM = asyncio.Semaphore(MAX_WINDOWS or 10 ** 6)
    return _SEM


async def run_single_task(browser, task_config: UserTaskConfig) -> Dict[str, Any]:
    """Executes one order in an isolated Playwright BrowserContext."""
    task_id = task_config.task_id
    async with _sem():
        logger.info(f"▶ Launching worker for {task_id} (ID {task_config.unique_id or '-'}, "
                    f"qty {task_config.phone_config.quantity})")

        context_kwargs = {
            "viewport": {"width": 1280, "height": 800},
            "user_agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
            ),
        }
        proxy_val = getattr(task_config, "proxy", None)
        if proxy_val and proxy_val != "DIRECT":
            if isinstance(proxy_val, ProxyConfig):
                context_kwargs["proxy"] = proxy_val.to_playwright_dict()
                logger.info(f"   🔒 [{task_id}] Bound to proxy: {proxy_val.server}")
            elif isinstance(proxy_val, str):
                context_kwargs["proxy"] = {"server": proxy_val}
                logger.info(f"   🔒 [{task_id}] Bound to proxy: {proxy_val}")
        else:
            logger.info(f"   🌐 [{task_id}] Running via DIRECT connection (Local IP)")

        context = await browser.new_context(**context_kwargs)
        page = await context.new_page()
        try:
            automation = iPhoneAutomation(page, task_config)
            result = await automation.run()
            result["task_id"] = task_id
            if result.get("status") == "success":
                try:
                    record_order(task_config, result)
                except Exception as e:
                    logger.error(f"Could not save order record for {task_id}: {e}")
            return result
        except Exception as e:
            logger.error(f"❌ Unhandled error in worker {task_id}: {e}")
            return {"task_id": task_id, "status": "failed", "error": str(e)}
        finally:
            await context.close()
            logger.info(f"⏹️ Worker {task_id} resources cleaned up")


# ===== ORDER RUNNER =====

def build_configs(orders: List[Dict[str, Any]], lines: List[Dict[str, Any]],
                  proxy_pool: List[ProxyConfig], card_pool: List[PaymentCard],
                  address_pool: List[ShippingAddress]) -> List[UserTaskConfig]:
    by_idx = {l["idx"]: l for l in lines}
    configs = []
    for o in orders:
        line = by_idx[o["line"]]
        info = PRODUCT_REGISTRY[line["product"]]
        c = copy.deepcopy(BASE_CONFIG)
        c.task_id = o["task_id"]
        c.unique_id = o["unique_id"]
        c.line_id = o["line"]
        c.target_product = line["product"]
        # automation.py takes the real size from the registry's default_size
        c.phone_config.size = PhoneSize.INCH_6_3 if info.get("has_size") else None
        c.phone_config.color = ColorOption(line["color"])
        c.phone_config.storage = StorageOption(line["storage"])
        c.phone_config.quantity = int(o["qty"])

        pi = o.get("proxy")
        c.proxy = proxy_pool[pi % len(proxy_pool)] if (proxy_pool and pi is not None) else None
        ci = o.get("card")
        if card_pool and ci is not None:
            c.payment = card_pool[ci % len(card_pool)]
        ai = o.get("address")
        if address_pool and ai is not None:
            addr = copy.deepcopy(address_pool[ai % len(address_pool)])
            if not addr.email:
                addr.email = f"john.doe.{o['task_id']}@example.com"
            c.shipping_address = addr
        configs.append(c)
    return configs


async def run_orders(
        orders: List[Dict[str, Any]],
        lines: List[Dict[str, Any]],
        proxy_pool: List[ProxyConfig],
        card_pool: List[PaymentCard],
        address_pool: List[ShippingAddress],
        headless: bool = False,
        per_browser: int = 10,
):
    """Runs the given manifest orders. Each keeps the card/address/proxy the manifest gave it."""
    task_configs = build_configs(orders, lines, proxy_pool, card_pool, address_pool)
    if not task_configs:
        logger.warning("Nothing to run.")
        return []
    logger.info(f"🚀 Starting {len(task_configs)} order(s): "
                f"{', '.join(f'{c.task_id}(x{c.phone_config.quantity})' for c in task_configs)}")

    # run.sh sets BROWSER_CHANNEL=chrome when Playwright's bundled Chromium is
    # not available (e.g. macOS 13) and uses the installed Google Chrome instead.
    channel_holder = {"v": os.environ.get("BROWSER_CHANNEL") or None}

    async def open_browser(p):
        kwargs = dict(
            headless=headless,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox", "--disable-setuid-sandbox"],
        )
        try:
            return await p.chromium.launch(channel=channel_holder["v"], **kwargs)
        except Exception as e:
            if channel_holder["v"] is None and "Executable doesn't exist" in str(e):
                logger.warning("⚠️ Bundled Chromium not found. Using installed Google Chrome instead.")
                channel_holder["v"] = "chrome"
                return await p.chromium.launch(channel="chrome", **kwargs)
            raise

    per_browser = max(1, int(per_browser or 1))
    groups = [task_configs[i:i + per_browser] for i in range(0, len(task_configs), per_browser)]

    async def run_group(p, n, group):
        browser = await open_browser(p)
        logger.info(f"🌐 Browser {n}/{len(groups)} open "
                    f"({channel_holder['v'] or 'bundled Chromium'}, {'headless' if headless else 'visible'}) "
                    f"with {len(group)} order(s): {group[0].task_id} - {group[-1].task_id}")
        try:
            return await asyncio.gather(*[run_single_task(browser, c) for c in group], return_exceptions=True)
        finally:
            await browser.close()

    async with async_playwright() as p:
        grouped_res = await asyncio.gather(*[run_group(p, n, g) for n, g in enumerate(groups, 1)],
                                           return_exceptions=True)
    results = []
    for g in grouped_res:
        results.extend([g] if isinstance(g, Exception) else g)

    logger.info("\n" + "=" * 80)
    logger.info("📊 RESULTS")
    logger.info("=" * 80)
    for res in results:
        if isinstance(res, Exception):
            logger.error(f"Order failed with exception: {res}")
        else:
            logger.info(f"Task: {res.get('task_id', '?'):<10} | Status: {res.get('status', '?'):<8} | "
                        f"Order: {res.get('order_number', 'N/A')}")
    logger.info("=" * 80)
    return results