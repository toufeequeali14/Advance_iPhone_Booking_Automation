# concurrent_main.py

import asyncio
import logging
import copy
import os
import csv
import uuid
import time
from pathlib import Path
from typing import List, Dict, Any, Optional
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
    ProxyConfig
)
from automation import iPhoneAutomation
from product_registry import PRODUCT_REGISTRY
from element_finder import setup_logger

logger = setup_logger("multi_runner")

# ===== BASE TASK CONFIGURATION =====

BASE_CONFIG = UserTaskConfig(
    task_id="task_base",
    target_product="iphoneduo",
    phone_config=PhoneConfiguration(
        color=ColorOption.STAR_WHITE,
        storage=StorageOption.GB_256,
        quantity=1,
        size=None
    ),
    options=ProductOptions(
        trade_in=TradeInOption.NO,
        applecare=AppleCareOption.NO,
        trade_in_serial=None
    ),
    shipping_address=ShippingAddress(
        firstName="John",
        lastName="Doe",
        street="123 Nathan Road",
        street2="Flat A, 10/F, Block 1",
        email="john.doe@example.com",
        mobilePhone="91234567",
        isBusinessAddress=True
    ),
    payment=PaymentCard(
        cardNumber="4111111111111111",
        expiration="12/28",
        cvv="123"
    ),
    proxy=None,  # Explicitly default to None (Direct local connection)
    timing=TimingConfig(
        input_delay_min=0.3,
        input_delay_max=0.8,
        navigation_timeout=10000,
        element_timeout=15000,
        max_retries=3,
        retry_backoff=1.5
    )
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
                    firstName=first_name,
                    lastName=last_name,
                    street=street,
                    street2=street2,
                    email=email,
                    mobilePhone=phone,
                    isBusinessAddress=is_biz
                ))
            except Exception as e:
                logger.error(f"❌ Failed to parse address row '{row}': {e}")

    logger.info(f"✅ Loaded {len(addresses)} shipping addresses from '{target_file}'")
    return addresses


# ===== INTERACTIVE MENUS =====

def prompt_phone_selection() -> str:
    """Prompts the user in terminal to select which phone model to buy."""
    print("\n" + "=" * 50)
    print("📱 APPLE CHECKOUT AUTOMATION - PRODUCT SELECTION")
    print("=" * 50)

    available_products = list(PRODUCT_REGISTRY.keys())
    for idx, key in enumerate(available_products, 1):
        print(f" [{idx}] {PRODUCT_REGISTRY[key]['name']} ({key})")

    print("=" * 50)

    while True:
        choice = input(f"Select product [1-{len(available_products)}] (default: 1): ").strip()
        if not choice:
            selected_key = "iphoneduo" if "iphoneduo" in available_products else available_products[0]
            print(f"▶ Defaulting to: {PRODUCT_REGISTRY[selected_key]['name']}")
            return selected_key

        if choice.isdigit() and 1 <= int(choice) <= len(available_products):
            selected_key = available_products[int(choice) - 1]
            print(f"▶ Selected: {PRODUCT_REGISTRY[selected_key]['name']}")
            return selected_key

        if choice.lower() in available_products:
            print(f"▶ Selected: {PRODUCT_REGISTRY[choice.lower()]['name']}")
            return choice.lower()

        print("❌ Invalid selection.")


def prompt_task_limit(total_proxies: int) -> int:
    """Prompts the user for how many concurrent worker tasks to launch."""
    print("\n" + "=" * 50)
    print("⚙️ WORKER CONCURRENCY CONFIGURATION")
    print("=" * 50)
    print(f" Total proxies available in file: {total_proxies}")
    print("=" * 50)

    default_limit = min(5, total_proxies) if total_proxies > 0 else 4

    while True:
        choice = input(f"How many concurrent requests/browsers to open? (default: {default_limit}): ").strip()
        if not choice:
            print(f"▶ Running with {default_limit} workers.")
            return default_limit

        if choice.isdigit() and int(choice) > 0:
            num = int(choice)
            if total_proxies > 0 and num > total_proxies:
                print(f"⚠️ Capping workers to {total_proxies} (total proxies available).")
                return total_proxies
            print(f"▶ Running with {num} workers.")
            return num

        print("❌ Invalid input. Enter a positive integer.")


def prompt_card_mode(available_cards: List[PaymentCard]) -> List[PaymentCard]:
    """Prompts the user whether to use 1 card for all tasks or separate cards per task."""
    print("\n" + "=" * 50)
    print("💳 PAYMENT CARD CONFIGURATION")
    print("=" * 50)
    print(f" Total cards loaded from file: {len(available_cards)}")
    print(" [1] Single Card - Use 1st card for ALL concurrent tasks")
    print(" [2] Separate Cards - Assign a UNIQUE card from cards.csv to each task")
    print("=" * 50)

    if not available_cards:
        print("▶ No cards in cards.csv. Falling back to default BASE_CONFIG card.")
        return [BASE_CONFIG.payment]

    while True:
        choice = input("Select payment mode [1 or 2] (default: 2): ").strip()

        if not choice or choice == "2":
            print("▶ Mode selected: SEPARATE cards for each task.")
            return available_cards
        elif choice == "1":
            print(
                f"▶ Mode selected: SINGLE card ({available_cards[0].cardNumber[:4]}...{available_cards[0].cardNumber[-4:]}) for ALL tasks.")
            return [available_cards[0]]

        print("❌ Invalid choice. Enter 1 or 2.")


def prompt_address_mode(available_addresses: List[ShippingAddress]) -> List[ShippingAddress]:
    """Prompts the user whether to use 1 address for all tasks or separate addresses per task."""
    print("\n" + "=" * 50)
    print("📍 SHIPPING ADDRESS CONFIGURATION")
    print("=" * 50)
    print(f" Total addresses loaded from file: {len(available_addresses)}")
    print(" [1] Single Address - Use 1st address for ALL concurrent tasks")
    print(" [2] Separate Addresses - Assign a UNIQUE address from addresses.csv to each task")
    print("=" * 50)

    if not available_addresses:
        print("▶ No addresses in addresses.csv. Falling back to default BASE_CONFIG address.")
        return [BASE_CONFIG.shipping_address]

    while True:
        choice = input("Select address mode [1 or 2] (default: 2): ").strip()

        if not choice or choice == "2":
            print("▶ Mode selected: SEPARATE addresses for each task.")
            return available_addresses
        elif choice == "1":
            print(
                f"▶ Mode selected: SINGLE address ({available_addresses[0].firstName} {available_addresses[0].lastName}) for ALL tasks.")
            return [available_addresses[0]]

        print("❌ Invalid choice. Enter 1 or 2.")


# ===== ORDER RECORDS =====

ORDERS_CSV = Path(__file__).parent / "reports" / "orders.csv"
ORDER_COLS = ["unique_id", "task_id", "order_number", "tracking_number", "delivery_estimate",
              "product", "color", "storage", "quantity", "bag_found", "bag_removed", "items_in_bag", "card_name", "card_last4", "card_expiry",
              "customer", "email", "completed_at"]
UNIQUE_IDS: Dict[str, str] = {}   # task_id -> unique id of the current run
TASK_META: Dict[str, Dict[str, Any]] = {}


def record_order(config: UserTaskConfig, result: Dict[str, Any]):
    """Append one row to reports/orders.csv for a successful task."""
    ORDERS_CSV.parent.mkdir(parents=True, exist_ok=True)
    if ORDERS_CSV.exists():
        try:
            header = ORDERS_CSV.read_text(encoding="utf-8").splitlines()[0].split(",")
        except Exception:
            header = []
        if header != ORDER_COLS:  # older layout: keep it aside so rows do not misalign
            ORDERS_CSV.replace(ORDERS_CSV.with_name(f"orders_old_{time.strftime('%Y%m%d_%H%M%S')}.csv"))
    new = not ORDERS_CSV.exists()
    card = config.payment.cardNumber
    m = TASK_META.get(config.task_id, {})
    row = {
        "unique_id": UNIQUE_IDS.get(config.task_id, config.task_id),
        "task_id": config.task_id,
        "order_number": result.get("order_number", ""),
        "tracking_number": result.get("tracking_number", ""),
        "delivery_estimate": result.get("delivery_estimate", ""),
        "product": PRODUCT_REGISTRY.get(config.target_product, {}).get("name", config.target_product),
        "color": m.get("color", config.phone_config.color.value),
        "storage": m.get("storage", config.phone_config.storage.value),
        "quantity": m.get("quantity", 1),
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


# ===== WORKER EXECUTION =====

async def run_single_task(browser, task_config: UserTaskConfig) -> Dict[str, Any]:
    """Executes a single checkout task in an isolated Playwright BrowserContext."""
    task_id = task_config.task_id
    logger.info(f"▶ Launching worker for {task_id} (ID {UNIQUE_IDS.get(task_id, '-')})")

    context_kwargs = {
        "viewport": {"width": 1280, "height": 800},
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        )
    }

    # Safe proxy check handling ProxyConfig, string, or None
    proxy_val = getattr(task_config, 'proxy', None)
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
        return {
            "task_id": task_id,
            "status": "failed",
            "error": str(e)
        }
    finally:
        await context.close()
        logger.info(f"⏹️ Worker {task_id} resources cleaned up")


# ===== CONCURRENT MANAGER =====

async def run_concurrent_tasks(
        target_product: str,
        num_tasks: int,
        proxy_pool: List[ProxyConfig],
        card_pool: List[PaymentCard],
        address_pool: List[ShippingAddress],
        headless: bool = False,
        only_tasks: Optional[List[str]] = None,
        per_browser: int = 10,
        mix: Optional[List[Dict[str, Any]]] = None,
        run_id: Optional[str] = None
):
    """Launches 'num_tasks' parallel tasks mapped 1:1 with proxies, cards, and addresses."""
    logger.info(f"🚀 Initializing {num_tasks} parallel checkout tasks...")

    product_info = PRODUCT_REGISTRY[target_product]
    valid_colors = product_info["colors"]

    # Optional mix: rows of {color, storage, tasks, quantity}. Each row becomes that
    # many tasks. Without a mix, colours cycle and storage/quantity stay at the defaults.
    plan: List[Dict[str, Any]] = []
    for row in (mix or []):
        for _ in range(int(row.get("tasks", 1))):
            plan.append({"product": row.get("product") or target_product, "color": row["color"],
                         "storage": row["storage"], "quantity": int(row.get("quantity", 1))})
    if plan:
        num_tasks = len(plan)

    run_id = run_id or (time.strftime("%y%m%d%H%M") + "-" + uuid.uuid4().hex[:4].upper())
    unique_ids: Dict[str, str] = {}
    meta: Dict[str, Dict[str, Any]] = {}

    task_configs: List[UserTaskConfig] = []
    for i in range(1, num_tasks + 1):
        config = copy.deepcopy(BASE_CONFIG)
        config.task_id = f"task_{i:03d}"
        prod_key = plan[i - 1]["product"] if plan else target_product
        task_info = PRODUCT_REGISTRY[prod_key]
        config.target_product = prod_key
        unique_ids[config.task_id] = f"{run_id}-{i:03d}"

        # Configure size parameter dynamically
        # (automation.py takes the real size from the registry's default_size)
        if task_info.get("has_size"):
            config.phone_config.size = PhoneSize.INCH_6_3
        else:
            config.phone_config.size = None

        if plan:
            choice = plan[i - 1]
            assigned_color_str, storage_str, qty = choice["color"], choice["storage"], choice["quantity"]
        else:
            task_colors = task_info["colors"]
            assigned_color_str = task_colors[(i - 1) % len(task_colors)]
            storage_str, qty = config.phone_config.storage.value, 1
        config.phone_config.color = ColorOption(assigned_color_str)
        config.phone_config.storage = StorageOption(storage_str)
        config.phone_config.quantity = qty
        meta[config.task_id] = {"product": prod_key, "color": assigned_color_str, "storage": storage_str, "quantity": qty}

        # Assign proxy safely (if proxies exist, cycle/assign; else default to None / DIRECT)
        if proxy_pool and len(proxy_pool) > 0:
            config.proxy = proxy_pool[(i - 1) % len(proxy_pool)]
        else:
            config.proxy = None  # Direct connection

        # Assign card
        if card_pool:
            card_index = (i - 1) if len(card_pool) > 1 else 0
            config.payment = card_pool[card_index % len(card_pool)]

        # Assign address
        if address_pool:
            addr_index = (i - 1) if len(address_pool) > 1 else 0
            assigned_addr = copy.deepcopy(address_pool[addr_index % len(address_pool)])
            if not assigned_addr.email:
                assigned_addr.email = f"john.doe.{i}@example.com"
            config.shipping_address = assigned_addr

        task_configs.append(config)

    UNIQUE_IDS.update(unique_ids)
    TASK_META.update(meta)

    # Retry run: keep each task's own card/address/colour, run only the chosen ones.
    if only_tasks:
        task_configs = [c for c in task_configs if c.task_id in set(only_tasks)]
        logger.info(f"🔁 Retrying {len(task_configs)} task(s): {', '.join(c.task_id for c in task_configs)}")

    # run.sh sets BROWSER_CHANNEL=chrome when Playwright's bundled Chromium is
    # not available (e.g. macOS 13) and uses the installed Google Chrome instead.
    channel_holder = {"v": os.environ.get("BROWSER_CHANNEL") or None}

    async def open_browser(p):
        kwargs = dict(
            headless=headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox"
            ]
        )
        try:
            return await p.chromium.launch(channel=channel_holder["v"], **kwargs)
        except Exception as e:
            # Bundled Chromium is missing (e.g. unsupported on macOS 13):
            # fall back to the installed Google Chrome automatically.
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
                    f"with {len(group)} task(s): {group[0].task_id} - {group[-1].task_id}")
        try:
            return await asyncio.gather(*[run_single_task(browser, c) for c in group], return_exceptions=True)
        finally:
            await browser.close()

    async with async_playwright() as p:
        logger.info(f"✅ Starting {len(task_configs)} tasks in {len(groups)} browser(s), up to {per_browser} per browser...")
        grouped_res = await asyncio.gather(*[run_group(p, n, g) for n, g in enumerate(groups, 1)], return_exceptions=True)

    grouped = []
    for g in grouped_res:
        grouped.extend([g] if isinstance(g, Exception) else g)
    results = grouped

    logger.info("\n" + "=" * 80)
    logger.info("📊 MULTI-TASK CONCURRENT RESULTS")
    logger.info("=" * 80)

    for res in results:
        if isinstance(res, Exception):
            logger.error(f"Task Failed with Exception: {res}")
        else:
            task_id = res.get("task_id", "Unknown")
            status = res.get("status", "Unknown")
            order_no = res.get("order_number", "N/A")
            logger.info(f"Task ID: {task_id:<10} | Status: {status:<8} | Order: {order_no}")

    logger.info("=" * 80)


if __name__ == "__main__":
    # 1. Select target phone model
    selected_product = prompt_phone_selection()

    # 2. Load proxies and prompt for task count
    all_proxies = load_proxies_from_csv("proxies.csv")
    task_count = prompt_task_limit(total_proxies=len(all_proxies))

    # 3. Load cards and prompt for card assignment mode
    all_cards = load_cards_from_csv("cards.csv")
    selected_cards = prompt_card_mode(all_cards)

    # 4. Load addresses and prompt for address assignment mode
    all_addresses = load_addresses_from_csv("addresses.csv")
    selected_addresses = prompt_address_mode(all_addresses)

    # 5. Run concurrent workers with mapped proxy, card & address configs
    asyncio.run(run_concurrent_tasks(
        target_product=selected_product,
        num_tasks=task_count,
        proxy_pool=all_proxies,
        card_pool=selected_cards,
        address_pool=selected_addresses
    ))