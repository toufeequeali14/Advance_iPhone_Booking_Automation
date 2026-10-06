import asyncio
import os
from playwright.async_api import async_playwright
from automation import iPhoneAutomation
from user_config import (
    UserTaskConfig,
    PhoneConfiguration,
    ProductOptions,
    ShippingAddress,
    PaymentCard,
    TimingConfig,
    ColorOption,
    StorageOption,
    PhoneSize,
    TradeInOption,
    AppleCareOption,
)


def create_test_config(task_id: str = "TEST_DRY_RUN_001") -> UserTaskConfig:
    config = UserTaskConfig(
        task_id=task_id,
        target_product="iphone18pro",
        phone_config=PhoneConfiguration(
            color=ColorOption.BLACK,
            storage=StorageOption.GB_256,
            size=PhoneSize.INCH_6_3,
            quantity=1,
        ),
        options=ProductOptions(
            trade_in=TradeInOption.NO,
            applecare=AppleCareOption.NO,
        ),
        shipping_address=ShippingAddress(
            firstName="John",
            lastName="Doe",
            street="123 Hennessy Road",
            street2="Suite 450",
            email="john.doe@example.com",
            mobilePhone="91234567",
            isBusinessAddress=False,
        ),
        payment=PaymentCard(
            cardNumber="4000123456789010",
            expiration="12/28",
            cvv="123",
        ),
        timing=TimingConfig(
            input_delay_min=0.2,
            input_delay_max=0.5,
        ),
        proxy="DIRECT"
    )
    # Enable dry run mode on config if supported
    setattr(config, "dry_run", True)
    config.validate()
    return config


async def run_single_test(simulate_failure: bool = False):
    task_id = "TEST_FAIL_001" if simulate_failure else "TEST_SUCCESS_001"
    config = create_test_config(task_id=task_id)

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=["--start-maximized"]
        )
        context = await browser.new_context(no_viewport=True)
        page = await context.new_page()

        # If testing failure flow, navigate to an invalid page or force error
        if simulate_failure:
            await page.goto("https://www.apple.com/hk/shop/buy-iphone")
            # Break locator intentionally or let execution fail on missing element

        automation = iPhoneAutomation(page=page, config=config)

        try:
            if simulate_failure:
                # Force failure scenario
                raise RuntimeError("Simulated failure for screenshot verification")

            result = await automation.run()
        except Exception as e:
            # Fallback report dict matching multi_runner error handling
            os.makedirs("reports/screenshots", exist_ok=True)
            screenshot_path = f"reports/screenshots/error_{task_id}.png"
            await page.screenshot(path=screenshot_path, full_page=True)

            result = {
                "status": "failed",
                "order_number": None,
                "pdf_report_path": None,
                "screenshot_path": screenshot_path,
                "error": str(e)
            }

        print("\n" + "=" * 60)
        print(f"RUN MODE: {'FAILURE TEST' if simulate_failure else 'SUCCESS TEST'}")
        print("=" * 60)
        print(f"Status:          {result.get('status')}")
        print(f"Order Ref:       {result.get('order_number')}")
        print(f"PDF Report Path: {result.get('pdf_report_path')}")
        print(f"Screenshot Path: {result.get('screenshot_path')}")
        print("=" * 60 + "\n")

        await browser.close()


async def main():
    # 1. Test SUCCESS path (Triggers PDF generation in dry-run mode)
    print("🚀 Starting Success Test (PDF Generation Check)...")
    await run_single_test(simulate_failure=False)

    # 2. Test FAILURE path (Triggers Error Screenshot Capture)
    print("🚀 Starting Failure Test (Screenshot Check)...")
    await run_single_test(simulate_failure=True)


if __name__ == "__main__":
    asyncio.run(main())