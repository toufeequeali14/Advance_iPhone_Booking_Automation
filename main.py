"""
iPhone Automation - Main Entry Point
Orchestrates the complete pre-order automation workflow
"""

import asyncio
import sys
import logging
from pathlib import Path
from typing import Optional, Dict, Any

# Playwright imports
from playwright.async_api import async_playwright, Browser, BrowserContext, Page

# Local imports
from user_config import (
    UserTaskConfig,
    ShippingAddress,
    PaymentCard,
    PhoneConfiguration,
    ProductOptions,
    TimingConfig,
    ColorOption,
    StorageOption,
    TradeInOption,
    AppleCareOption,
    PhoneSize
)
from automation import iPhoneAutomation, PRODUCT_REGISTRY
from element_finder import setup_logger

# Setup logging
logger = setup_logger(__name__, logging.INFO)


# ===== CONFIGURATION HELPERS =====

def create_task_config(
        task_id: str,
        target_product: str,
        color: str,
        storage: str,
        trade_in: bool = False,
        applecare: bool = False,
        size: Optional[str] = None,
        # Shipping
        first_name: str = "John",
        last_name: str = "Doe",
        street: str = "123 Nathan Road",
        street2: str = "Flat A, 10/F",
        email: str = "test@example.com",
        phone: str = "91234567",
        # Payment
        card_number: str = "4111111111111111",
        expiration: str = "12/28",
        cvv: str = "123"
) -> UserTaskConfig:
    """
    Helper to create task configuration with sensible defaults

    Args:
        task_id: Unique task identifier
        target_product: Product key (iphoneduo, iphone18pro, etc.)
        color: Color code (starwhite, nightsky, etc.)
        storage: Storage capacity (256gb, 512gb, 1tb, 2tb)
        trade_in: Include trade-in option
        applecare: Include AppleCare+
        size: Screen size for products with multiple sizes (6.3inch, 6.9inch)
        first_name: Customer first name
        last_name: Customer last name
        street: Street address
        street2: Unit/Floor/Building
        email: Email address
        phone: Phone number
        card_number: Credit card number
        expiration: Card expiration (MM/YY)
        cvv: Card CVV

    Returns:
        UserTaskConfig instance
    """

    # Validate product exists
    product_key = target_product.lower()
    if product_key not in PRODUCT_REGISTRY:
        raise ValueError(
            f"Unknown product: {target_product}. "
            f"Available: {list(PRODUCT_REGISTRY.keys())}"
        )

    product_info = PRODUCT_REGISTRY[product_key]

    # Parse size if product requires it
    size_obj = None
    if product_info.get("has_size") and size:
        size_obj = PhoneSize(size)

    return UserTaskConfig(
        task_id=task_id,
        target_product=target_product,
        phone_config=PhoneConfiguration(
            color=ColorOption(color),
            storage=StorageOption(storage),
            size=size_obj,
            quantity=1
        ),
        options=ProductOptions(
            trade_in=TradeInOption.YES if trade_in else TradeInOption.NO,
            applecare=AppleCareOption.YES if applecare else AppleCareOption.NO
        ),
        shipping_address=ShippingAddress(
            firstName=first_name,
            lastName=last_name,
            street=street,
            street2=street2,
            email=email,
            mobilePhone=phone,
            isBusinessAddress=True
        ),
        payment=PaymentCard(
            cardNumber=card_number,
            expiration=expiration,
            cvv=cvv
        ),
        timing=TimingConfig(
            input_delay_min=0.5,
            input_delay_max=1.0,
            navigation_timeout=5000,
            element_timeout=10000,
            max_retries=3,
            retry_backoff=1.5
        )
    )


# ===== BROWSER INITIALIZATION =====

async def setup_browser(headless: bool = False) -> tuple[Browser, BrowserContext]:
    """
    Initialize Playwright browser with stealth settings

    Args:
        headless: Run in headless mode

    Returns:
        Tuple of (Browser, BrowserContext)
    """
    playwright = await async_playwright().start()

    browser = await playwright.chromium.launch(
        headless=headless,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-web-resources",
        ]
    )

    # Create context with stealth settings
    context = await browser.new_context(
        viewport={"width": 1920, "height": 1080},
        locale="en-HK",
        timezone_id="Asia/Hong_Kong",
        geolocation={"latitude": 22.3193, "longitude": 114.1694},
        permissions=["geolocation"],
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
    )

    logger.info("✅ Browser initialized with HK stealth settings")

    return browser, context


async def cleanup_browser(browser: Browser):
    """Close browser and cleanup resources"""
    await browser.close()
    logger.info("✅ Browser closed and resources cleaned up")


# ===== MAIN AUTOMATION FUNCTION =====

async def run_automation(
        config: UserTaskConfig,
        headless: bool = False,
        screenshot_on_error: bool = True
) -> Dict[str, Any]:
    """
    Run complete iPhone automation workflow

    Args:
        config: UserTaskConfig instance
        headless: Run browser in headless mode
        screenshot_on_error: Capture screenshot if automation fails

    Returns:
        Dict with automation result
    """

    browser = None
    context = None
    page = None

    try:
        logger.info("=" * 80)
        logger.info("🚀 STARTING iPhone AUTOMATION")
        logger.info("=" * 80)
        logger.info(f"Task ID: {config.task_id}")
        logger.info(f"Product: {config.target_product}")
        logger.info(f"Color: {config.phone_config.color.value}")
        logger.info(f"Storage: {config.phone_config.storage.value}")
        logger.info("=" * 80)

        # Setup browser
        browser, context = await setup_browser(headless=headless)
        page = await context.new_page()

        # Add request/response logging
        def log_request(request):
            logger.debug(f"📤 Request: {request.method} {request.url}")

        def log_response(response):
            logger.debug(f"📥 Response: {response.status} {response.url}")

        page.on("request", log_request)
        page.on("response", log_response)

        # Run automation
        automation = iPhoneAutomation(page, config)
        result = await automation.run()

        logger.info("=" * 80)
        logger.info("📊 AUTOMATION RESULT")
        logger.info("=" * 80)

        for key, value in result.items():
            if key != "error":
                logger.info(f"{key}: {value}")

        if result.get("status") == "success":
            logger.info("=" * 80)
            logger.info("✅ ORDER PLACED SUCCESSFULLY!")
            logger.info(f"Order Number: {result.get('order_number')}")
            logger.info("=" * 80)

        return result

    except Exception as e:
        logger.error("=" * 80)
        logger.error(f"❌ AUTOMATION FAILED")
        logger.error(f"Error: {str(e)}")
        logger.error("=" * 80)

        # Screenshot on error
        if screenshot_on_error and page:
            try:
                screenshot_path = f"error_screenshot_{config.task_id}.png"
                await page.screenshot(path=screenshot_path)
                logger.error(f"📸 Screenshot saved: {screenshot_path}")
            except Exception as screenshot_error:
                logger.error(f"Failed to capture screenshot: {screenshot_error}")

        return {
            "status": "failed",
            "error": str(e),
            "task_id": config.task_id
        }

    finally:
        # Cleanup
        if page:
            await page.close()
        if context:
            await context.close()
        if browser:
            await cleanup_browser(browser)


# ===== EXAMPLE CONFIGURATIONS =====

def get_example_configs() -> Dict[str, UserTaskConfig]:
    """Get example task configurations"""

    configs = {
        "iphone_duo_basic": create_task_config(
            task_id="task_001",
            target_product="iphoneduo",
            color="starwhite",
            storage="256gb",
            trade_in=False,
            applecare=False
        ),

        "iphone_duo_full": create_task_config(
            task_id="task_002",
            target_product="iphoneduo",
            color="nightsky",
            storage="512gb",
            trade_in=False,
            applecare=True
        ),

        "iphone_18pro_63": create_task_config(
            task_id="task_003",
            target_product="iphone18pro",
            color="spaceblack",
            storage="256gb",
            trade_in=False,
            applecare=False,
            size="6.3inch"
        ),

        "iphone_18pro_69": create_task_config(
            task_id="task_004",
            target_product="iphone18pro",
            color="silverwhite",
            storage="512gb",
            trade_in=False,
            applecare=True,
            size="6.9inch"
        ),
    }

    return configs


# ===== CLI INTERFACE =====

async def main():
    """Main CLI entry point"""

    import argparse

    parser = argparse.ArgumentParser(
        description="iPhone Automation - Apple HK Pre-order Bot",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run example config
  python main.py --example iphone_duo_basic

  # Run custom config
  python main.py --product iphoneduo --color starwhite --storage 256gb

  # With display (no headless)
  python main.py --example iphone_duo_basic --display

  # List available products and colors
  python main.py --list-products
        """
    )

    parser.add_argument(
        "--example",
        type=str,
        choices=["iphone_duo_basic", "iphone_duo_full", "iphone_18pro_63", "iphone_18pro_69"],
        help="Run predefined example configuration"
    )

    parser.add_argument(
        "--product",
        type=str,
        help="Target product (iphoneduo, iphone18pro, iphone18)"
    )

    parser.add_argument(
        "--color",
        type=str,
        help="Color code (starwhite, nightsky, spaceblack, etc.)"
    )

    parser.add_argument(
        "--storage",
        type=str,
        help="Storage capacity (128gb, 256gb, 512gb, 1tb, 2tb)"
    )

    parser.add_argument(
        "--size",
        type=str,
        help="Screen size for Pro models (6.3inch, 6.9inch)"
    )

    parser.add_argument(
        "--applecare",
        action="store_true",
        help="Include AppleCare+"
    )

    parser.add_argument(
        "--display",
        action="store_true",
        help="Show browser (disable headless mode)"
    )

    parser.add_argument(
        "--list-products",
        action="store_true",
        help="List available products and options"
    )

    parser.add_argument(
        "--task-id",
        type=str,
        default="task_001",
        help="Unique task identifier"
    )

    parser.add_argument(
        "--no-screenshot",
        action="store_true",
        help="Don't capture screenshot on error"
    )

    args = parser.parse_args()

    # Handle --list-products
    if args.list_products:
        print("\n" + "=" * 70)
        print("AVAILABLE PRODUCTS & OPTIONS")
        print("=" * 70)

        for product_key, product_info in PRODUCT_REGISTRY.items():
            print(f"\n📱 {product_info['name']} ({product_key})")
            print(f"   Colors: {', '.join(product_info['colors'])}")
            print(f"   Storage: {', '.join(product_info['storages'])}")
            if product_info.get("has_size"):
                print(f"   Sizes: {', '.join(product_info.get('sizes', []))}")

        print("\n" + "=" * 70)
        return

    # Determine config
    config = None

    if args.example:
        examples = get_example_configs()
        config = examples[args.example]
        logger.info(f"Using example configuration: {args.example}")

    elif args.product and args.color and args.storage:
        config = create_task_config(
            task_id=args.task_id,
            target_product=args.product,
            color=args.color,
            storage=args.storage,
            size=args.size,
            applecare=args.applecare
        )
        logger.info(f"Using custom configuration")

    else:
        print("Error: Either --example or (--product, --color, --storage) required")
        print("Use --help for usage information")
        sys.exit(1)

    # Run automation
    result = await run_automation(
        config=config,
        headless=not args.display,
        screenshot_on_error=not args.no_screenshot
    )

    # Exit with appropriate code
    sys.exit(0 if result.get("status") == "success" else 1)


if __name__ == "__main__":
    asyncio.run(main())























# import asyncio
# import random
# from playwright.async_api import async_playwright
# from playwright_stealth import Stealth
#
# # Import your orchestrator class and task configuration
# from automation import iPhoneAutomation
# from user_config import EXAMPLE_TASK_CONFIG
#
#
# async def randomize_sleep(min_seconds=0.5, max_seconds=1.0):
#     """Asynchronously sleeps for a random float duration between min_seconds and max_seconds."""
#     duration = random.uniform(min_seconds, max_seconds)
#     await asyncio.sleep(duration)
#     return duration
#
#
# async def main():
#     async with async_playwright() as p:
#         browser = await p.chromium.launch(
#             headless=False,
#             args=[
#                 "--disable-blink-features=AutomationControlled",
#                 "--start-maximized",
#                 "--no-sandbox",
#                 "--disable-setuid-sandbox",
#                 "--disable-infobars",
#                 "--window-position=0,0",
#                 "--ignore-certificate-errors",
#                 "--ignore-certificate-errors-spki-list",
#             ],
#         )
#
#         context = await browser.new_context(
#             user_agent=(
#                 "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
#                 "AppleWebKit/537.36 (KHTML, like Gecko) "
#                 "Chrome/128.0.0.0 Safari/537.36"
#             ),
#             viewport={"width": 1920, "height": 1080},
#             device_scale_factor=1,
#             locale="en-US",
#             timezone_id="Asia/Hong_Kong",
#             permissions=["geolocation"],
#             geolocation={"latitude": 22.3193, "longitude": 114.1694},
#         )
#
#         page = await context.new_page()
#
#         # Apply stealth directly using the Stealth instance
#         stealth = Stealth()
#         await stealth.apply_stealth_async(page)
#
#         print("🚀 Stealth browser context initialized successfully.")
#         await randomize_sleep(1.0, 2.0)
#
#         # Initialize the orchestrator with stealth-configured page and user config
#         automation = iPhoneAutomation(page, EXAMPLE_TASK_CONFIG)
#
#         print(f"Executing task: {EXAMPLE_TASK_CONFIG.task_id}...")
#         result = await automation.run()
#
#         print("\n" + "=" * 50)
#         print("Execution Finished!")
#         print("Result Summary:", result)
#         print("=" * 50)
#
#         await randomize_sleep(2.0, 4.0)
#         await browser.close()
#
#
# if __name__ == "__main__":
#     asyncio.run(main())
#
#
#
#
#
#
#
# # import asyncio
# # from src.automation import browser_automation
#
# # if __name__ == '__main__':
# #     asyncio.run(browser_automation.main())
#
