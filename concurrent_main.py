import asyncio
import logging
import copy
import os
import csv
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
from automation import iPhoneAutomation, PRODUCT_REGISTRY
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
    timing=TimingConfig(
        input_delay_min=0.3,
        input_delay_max=0.8,
        navigation_timeout=10000,
        element_timeout=15000,
        max_retries=3,
        retry_backoff=1.5
    )
)


# ===== INTERACTIVE MENUS =====

def prompt_phone_selection() -> str:
    """Prompts the user in terminal to select which phone model to buy."""
    print("\n" + "=" * 50)
    print("📱 APPLE CHECKOUT AUTOMATION - PRODUCT SELECTION")
    print("=" * 50)

    available_products = list(PRODUCT_REGISTRY.keys())

    for idx, key in enumerate(available_products, 1):
        name = PRODUCT_REGISTRY[key]["name"]
        print(f" [{idx}] {name} ({key})")

    print("=" * 50)

    while True:
        choice = input(f"Select product [1-{len(available_products)}] (default: 1 for iPhone Duo): ").strip()

        if not choice:
            selected_key = "iphoneduo" if "iphoneduo" in available_products else available_products[0]
            print(f"▶ Defaulting to: {PRODUCT_REGISTRY[selected_key]['name']}")
            return selected_key

        if choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(available_products):
                selected_key = available_products[idx]
                print(f"▶ Selected: {PRODUCT_REGISTRY[selected_key]['name']}")
                return selected_key

        if choice.lower() in available_products:
            print(f"▶ Selected: {PRODUCT_REGISTRY[choice.lower()]['name']}")
            return choice.lower()

        print("❌ Invalid selection. Please enter a valid number or product key.")


def prompt_task_limit(total_proxies: int) -> int:
    """Prompts the user for how many concurrent worker tasks/browsers to launch."""
    print("\n" + "=" * 50)
    print("⚙️ WORKER CONCURRENCY CONFIGURATION")
    print("=" * 50)
    print(f" Total proxies available in file: {total_proxies}")
    print("=" * 50)

    default_limit = min(5, total_proxies) if total_proxies > 0 else 4

    while True:
        choice = input(f"How many concurrent requests/browsers to open? (default: {default_limit}): ").strip()

        if not choice:
            print(f"▶ Running with {default_limit} concurrent workers.")
            return default_limit

        if choice.isdigit():
            num = int(choice)
            if num > 0:
                if total_proxies > 0 and num > total_proxies:
                    print(
                        f"⚠️ Requested {num} workers, but only {total_proxies} proxies exist. Capping workers to {total_proxies}.")
                    return total_proxies
                print(f"▶ Running with {num} concurrent workers.")
                return num

        print("❌ Invalid input. Please enter a positive integer.")


# ===== CSV PROXY LOADER =====

def load_proxies_from_csv(filename: str = "proxies.csv") -> List[ProxyConfig]:
    """
    Reads proxies from proxies.csv or proxies.txt.
    Supports format: host:port:username:password
    """
    proxies = []

    target_file = filename
    if not os.path.exists(target_file) and os.path.exists("proxies.txt"):
        target_file = "proxies.txt"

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
                    server = f"http://{host}:{port}"
                    proxies.append(ProxyConfig(server=server, username=user, password=pwd))
                elif len(parts) == 2:
                    host, port = parts[0], parts[1]
                    server = f"http://{host}:{port}"
                    proxies.append(ProxyConfig(server=server))
                else:
                    logger.warning(f"⚠️ Unrecognized proxy format in line: '{line}'")
            except Exception as e:
                logger.error(f"❌ Failed to parse proxy line '{line}': {e}")

    logger.info(f"✅ Loaded {len(proxies)} total proxies from '{target_file}'")
    return proxies


# ===== SINGLE TASK WORKER =====

async def run_single_task(browser, task_config: UserTaskConfig) -> Dict[str, Any]:
    """Executes a single checkout task in an isolated Playwright BrowserContext with its dedicated proxy."""
    task_id = task_config.task_id
    logger.info(f"▶️️ Launching worker for {task_id}")

    context_kwargs = {
        "viewport": {"width": 1280, "height": 800},
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        )
    }

    if task_config.proxy:
        context_kwargs["proxy"] = task_config.proxy.to_playwright_dict()
        logger.info(f"   🔒 [{task_id}] Bound to proxy: {task_config.proxy.server}")

    context = await browser.new_context(**context_kwargs)
    page = await context.new_page()

    try:
        automation = iPhoneAutomation(page, task_config)
        result = await automation.run()
        result["task_id"] = task_id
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

async def run_concurrent_tasks(target_product: str, num_tasks: int):
    """Launches 'num_tasks' parallel tasks mapped 1:1 with proxies loaded from CSV/TXT file."""
    proxy_pool = load_proxies_from_csv("proxies.csv")

    logger.info(f"🚀 Initializing {num_tasks} parallel checkout tasks for '{target_product}'...")

    product_info = PRODUCT_REGISTRY[target_product]
    valid_colors = product_info["colors"]

    task_configs: List[UserTaskConfig] = []
    for i in range(1, num_tasks + 1):
        config = copy.deepcopy(BASE_CONFIG)
        config.task_id = f"task_{i:03d}"
        config.target_product = target_product

        if product_info.get("has_size"):
            config.phone_config.size = PhoneSize.INCH_6_3
        else:
            config.phone_config.size = None

        assigned_color_str = valid_colors[(i - 1) % len(valid_colors)]
        config.phone_config.color = ColorOption(assigned_color_str)
        config.shipping_address.email = f"john.doe.{i}@example.com"

        # Map proxy from pool 1:1
        if i <= len(proxy_pool):
            config.proxy = proxy_pool[i - 1]

        task_configs.append(config)

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox"
            ]
        )

        logger.info(f"✅ Chromium instance running. Spawning {num_tasks} tasks concurrently...")

        tasks = [
            run_single_task(browser, config)
            for config in task_configs
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        await browser.close()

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
    # 1. Select phone model
    selected_product = prompt_phone_selection()

    # 2. Inspect available proxies in file
    all_proxies = load_proxies_from_csv("proxies.csv")

    # 3. Prompt user for worker limit (e.g. 5, 10, 20)
    task_count = prompt_task_limit(total_proxies=len(all_proxies))

    # 4. Run exact batch size concurrently
    asyncio.run(run_concurrent_tasks(target_product=selected_product, num_tasks=task_count))