"""
Dynamic Selector Builders with XPath → Regex Fallback
Provides methods to build selectors that gracefully degrade from XPath to Regex
"""

import re
from typing import Optional, Tuple, Dict, Any
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)

# ===== DATACLASS FOR SELECTOR RESULTS =====

@dataclass
class SelectorResult:
    """Result from selector building"""
    xpath: str
    regex_pattern: Optional[str] = None
    data_autom: Optional[str] = None
    description: str = ""
    
    def __repr__(self):
        return (
            f"SelectorResult("
            f"xpath={self.xpath}, "
            f"regex={self.regex_pattern}, "
            f"data_autom={self.data_autom}, "
            f"desc={self.description})"
        )


# ===== REGEX PATTERNS =====

REGEX_PATTERNS = {
    "purchase_button": r'(buy\s+now|pre[\s-]?order|add\s+to\s+(bag|cart))',
    "continue_button": r'(continue|proceed|next)',
    "color_name": r'[a-z\s]+',
    "review_button": r'(review|confirm)',
    "place_order": r'(place\s+order|complete|finalize)',
}


# ===== SELECTOR BUILDERS =====

class DimensionSelectors:
    """Builders for dimension selection (color, storage, size)"""

    @staticmethod
    def build_color_selector(color_code: str) -> SelectorResult:
        """
        Build selector for color dimension
        Apple HK colors are in a list with hidden input + visible label (image + text)

        Primary: Click the label (not the input) since input is hidden behind styled label
        Fallback: Regex to match input

        Args:
            color_code: e.g., "burgundy", "glacier", "silver" (lowercase, no spaces)

        Returns:
            SelectorResult with XPath and Regex fallback
        """
        data_autom = f"dimensionColor{color_code}"

        # Primary strategy: Click the label that's associated with the input
        # The label is a sibling in the same <li> and is the visible clickable element
        xpath = (
            f"//input[@data-autom='{data_autom}']/../label | "  # Click label (the visible element)
            f"//input[@data-autom='{data_autom}']/../label//img | "  # Fallback: click the color swatch image
            f"//input[@data-autom='{data_autom}']"  # Fallback: click input directly
        )

        # Fallback regex: match the input with color data-autom
        regex_pattern = (
            rf"<input[^>]*?data-autom=['\"]dimensionColor{re.escape(color_code)}['\"][^>]*?>"
        )

        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom=data_autom,
            description=f"Select color: {color_code}"
        )

    @staticmethod
    def build_storage_selector(storage_code: str) -> SelectorResult:
        """
        Build selector for storage capacity
        Apple HK storage options have input + label structure where label is clickable

        Primary: Click the label (visible, styled element)
        Fallback: Click the form-selector-title text inside

        Args:
            storage_code: e.g., "256gb", "1tb", "2tb"

        Returns:
            SelectorResult with XPath and Regex fallback
        """
        data_autom = f"dimensionCapacity{storage_code}"

        # Primary strategy: Click the associated label (the visible element)
        # Labels are siblings of the input in the form-selector structure
        xpath = (
            f"//input[@data-autom='{data_autom}']/../label | "  # Click label
            f"//input[@data-autom='{data_autom}']/../label//span[contains(@class, 'form-selector-title')] | "  # Click title span
            f"//input[@data-autom='{data_autom}']"  # Fallback: click input directly
        )

        # Fallback regex
        regex_pattern = (
            rf"<input[^>]*?data-autom=['\"]dimensionCapacity{re.escape(storage_code)}['\"][^>]*?>"
        )

        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom=data_autom,
            description=f"Select storage: {storage_code}"
        )

    @staticmethod
    def build_size_selector(size_code: str) -> SelectorResult:
        """
        Build selector for screen size (if applicable)
        Apple HK actual format: data-autom="dimensionScreensize6_3inch" (underscore, not dot!)

        Args:
            size_code: e.g., "6.3inch", "6.9inch"

        Returns:
            SelectorResult with XPath and Regex fallback
        """
        # Convert format: "6.3inch" -> "6_3inch" (underscore instead of dot)
        size_value = size_code.replace(".", "_")
        data_autom = f"dimensionScreensize{size_value}"

        # Build XPath with multiple strategies
        xpath = (
            # Primary: direct input match with correct data-autom format
            f"//input[@data-autom='{data_autom}'] | "
            # Fallback: label containing the size measurement
            f"//label[contains(@class, 'form-selector-label')]//span[contains(., '{size_code.replace('inch', '')}')]/ancestor::label | "
            # Fallback: Try the old format just in case
            f"//input[@data-autom='dimensionSize{size_code}']"
        )

        regex_pattern = (
            rf"<input[^>]*?data-autom=['\"]dimensionScreensize{re.escape(size_value)}['\"][^>]*?>"
        )

        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom=data_autom,
            description=f"Select size: {size_code}"
        )


class OptionSelectors:
    """Builders for product options (trade-in, AppleCare, etc.)"""

    @staticmethod
    def build_tradein_selector(option: str) -> SelectorResult:
        """
        Build selector for trade-in option
        Trade-in options have input + label structure where label is clickable

        Args:
            option: "choose-tradeIn" or "choose-noTradeIn"

        Returns:
            SelectorResult with XPath and Regex fallback
        """
        if option not in ["choose-tradeIn", "choose-noTradeIn"]:
            raise ValueError(f"Invalid trade-in option: {option}")

        # Click the associated label (visible, styled element)
        xpath = (
            f"//input[@data-autom='{option}']/../label | "  # Click label
            f"//input[@data-autom='{option}']/../label//span[contains(@class, 'form-selector-title')] | "  # Click title
            f"//input[@data-autom='{option}']"  # Fallback: click input directly
        )

        # Fallback regex
        regex_pattern = (
            rf"<input[^>]*?data-autom=['\"]choose-(tradeIn|noTradeIn)['\"][^>]*?>"
        )

        label = "Add trade-in" if option == "choose-tradeIn" else "No trade-in"

        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom=option,
            description=f"Trade-in option: {label}"
        )

    @staticmethod
    def build_applecare_selector(option: str) -> SelectorResult:
        """
        Build selector for AppleCare option
        AppleCare options have input + label structure where label is clickable

        Args:
            option: "acp" (with AppleCare) or "noapplecare" (without)

        Returns:
            SelectorResult with XPath and Regex fallback
        """
        if option not in ["acp", "noapplecare"]:
            raise ValueError(f"Invalid AppleCare option: {option}")

        # Click the associated label (visible, styled element)
        xpath = (
            f"//input[@data-autom='{option}']/../label | "  # Click label
            f"//input[@data-autom='{option}']/../label//span[contains(@class, 'form-selector-title')] | "  # Click title
            f"//input[@data-autom='{option}']"  # Fallback: click input directly
        )

        # Fallback regex
        regex_pattern = (
            rf"<input[^>]*?data-autom=['\"](?:acp|noapplecare)['\"][^>]*?>"
        )

        label = "AppleCare+" if option == "acp" else "No AppleCare"

        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom=option,
            description=f"AppleCare option: {label}"
        )


class ProductSelectors:
    """Builders for product selection"""

    @staticmethod
    def build_product_selector(product_id: str) -> SelectorResult:
        """
        Build selector for product selection

        Args:
            product_id: e.g., "IPHONEDUO_MAIN", "IPHONE18PRO_MAIN"

        Returns:
            SelectorResult with XPath and Regex fallback
        """
        xpath = f"//a[@data-autom='{product_id}']"

        # Fallback regex: match anchor tag with product data-autom
        regex_pattern = (
            rf"<a[^>]*?data-autom=['\"](?:IPHONE\w+_MAIN|{re.escape(product_id)})['\"][^>]*?>"
        )

        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom=product_id,
            description=f"Select product: {product_id}"
        )


class ActionSelectors:
    """Builders for action buttons (add to cart, checkout, etc.)"""

    @staticmethod
    def build_add_to_cart_selector() -> SelectorResult:
        """
        Build selector for 'Add to Cart' or 'Buy' or 'Pre-order' button

        Returns:
            SelectorResult with XPath and Regex fallback
        """
        xpath = "//button[@data-autom='add-to-cart']"

        # Fallback regex: match button with add-to-cart or similar action
        regex_pattern = (
            r"<button[^>]*?data-autom=['\"](?:add-to-cart|purchase)['\"][^>]*?>.*?"
            r"(?:buy|pre[\s-]?order|add\s+to\s+(?:bag|cart)).*?</button>"
        )

        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom="add-to-cart",
            description="Add to Cart / Buy / Pre-order Button"
        )

    @staticmethod
    def build_proceed_selector() -> SelectorResult:
        """
        Build selector for standard 'Check Out' button on /shop/bag page.
        Explicitly targets 'Check Out' buttons while excluding Apple Pay options.
        """
        xpath = (
            # 1. Direct IDs from Apple's cart DOM structure
            "//button[@id='shoppingCart.actions.navCheckoutOtherPayments'] | "
            "//button[@id='shoppingCart.actions.navCheckout'] | "
            # 2. Specific wrapper divs for standard checkout buttons
            "//div[contains(@class, 'rs-bag-checkout-otheroptions')]//button[@data-autom='checkout'] | "
            "//div[contains(@class, 'rs-bag-checkout-mainbutton')]//button[@data-autom='checkout'] | "
            # 3. Text fallback excluding Apple Pay
            "//button[@data-autom='checkout' and not(contains(@id, 'Apw')) and not(contains(@data-autom, 'apple-pay'))]"
        )

        regex_pattern = (
            r"id=['\"]shoppingCart\.actions\.navCheckout(?:OtherPayments)?['\"]|"
            r"class=['\"][^'\"]*?rs-bag-checkout-(?:otheroptions|mainbutton)[^'\"]*?['\"]"
        )

        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom="checkout",
            description="Standard Check Out Button (Excluding Apple Pay)"
        )

    @staticmethod
    def build_fulfillment_continue_selector() -> SelectorResult:
        """
        Build selector for 'Continue to Shipping Address' button on checkout fulfillment step
        """
        xpath = (
            "//button[@id='rs-checkout-continue-button-bottom'] | "
            "//button[@data-autom='fulfillment-continue-button'] | "
            "//button[contains(@class, 'form-button') and .//span[contains(text(), 'Continue to Shipping Address')]] | "
            "//button[contains(@class, 'form-button') and .//span[contains(text(), '繼續填寫送貨地址')]]"
        )
        regex_pattern = (
            r"id=['\"]rs-checkout-continue-button-bottom['\"]|data-autom=['\"]fulfillment-continue-button['\"]"
        )
        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom="fulfillment-continue-button",
            description="Continue to Shipping Address Button"
        )

    @staticmethod
    def build_guest_checkout_selector() -> SelectorResult:
        """Build selector for 'Guest Checkout' button"""
        xpath = "//button[@data-autom='guest-checkout-btn']"

        regex_pattern = (
            r"<button[^>]*?data-autom=['\"]guest-checkout-btn['\"][^>]*?>.*?"
            r"(?:guest|checkout).*?</button>"
        )

        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom="guest-checkout-btn",
            description="Guest Checkout Button"
        )

    @staticmethod
    def build_place_order_selector() -> SelectorResult:
        """Build selector for 'Place Order' button"""
        xpath = "//*[@data-autom='continue-button-placeOrder']"

        regex_pattern = (
            r"(?:<button|<div)[^>]*?data-autom=['\"]continue-button-placeOrder['\"][^>]*?>"
            r".*?place\s+order.*?(?:</button>|</div>)"
        )

        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom="continue-button-placeOrder",
            description="Place Order Button"
        )

    @staticmethod
    def build_review_order_selector() -> SelectorResult:
        """Build selector for 'Review Order' button"""
        xpath = "//*[@data-autom='continue-button-review']"

        regex_pattern = (
            r"(?:<button|<div)[^>]*?data-autom=['\"]continue-button-review['\"][^>]*?>"
            r".*?(?:review|continue).*?(?:</button>|</div>)"
        )

        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom="continue-button-review",
            description="Review Order Button"
        )

class AddressSelectors:
    """Builders for checkout address inputs and submit button"""

    @staticmethod
    def get_shipping_field_selectors() -> Dict[str, Dict[str, str]]:
        """
        Returns XPath mapping for shipping address input fields on Apple Store HK
        """
        return {
            "firstName": {
                "xpath": "//input[@id='checkout.shipping.addressSelector.newAddress.address.firstName' or @data-autom='firstName' or @name='firstName']",
                "desc": "First Name"
            },
            "lastName": {
                "xpath": "//input[@id='checkout.shipping.addressSelector.newAddress.address.lastName' or @data-autom='lastName' or @name='lastName']",
                "desc": "Last Name"
            },
            "street": {
                "xpath": "//input[@id='checkout.shipping.addressSelector.newAddress.address.street' or @data-autom='street' or @name='street']",
                "desc": "Street / District"
            },
            "street2": {
                "xpath": "//input[@id='checkout.shipping.addressSelector.newAddress.address.street2' or @data-autom='street2' or @name='street2']",
                "desc": "Flat / Unit / Floor"
            },
            "email": {
                "xpath": "//input[@id='checkout.shipping.addressContactEmail.addressContactEmail.emailAddress' or @data-autom='email' or @type='email' or @name='emailAddress']",
                "desc": "Email Address"
            },
            "mobilePhone": {
                "xpath": "//input[@id='checkout.shipping.addressContactPhone.addressContactPhone.daytimePhone' or @data-autom='mobilePhone' or @name='daytimePhone' or @type='tel']",
                "desc": "Mobile Phone Number"
            }
        }

    @staticmethod
    def build_continue_to_payment_selector() -> SelectorResult:
        """
        Build selector for 'Continue to Payment' button after filling shipping info
        """
        xpath = (
            "//button[@id='rs-checkout-continue-button-bottom'] | "
            "//button[@data-autom='shipping-continue-button'] | "
            "//button[contains(@class, 'form-button') and .//span[contains(text(), 'Continue to Payment')]] | "
            "//button[contains(@class, 'form-button') and .//span[contains(text(), '繼續填寫付款資料')]]"
        )
        regex_pattern = r"id=['\"]rs-checkout-continue-button-bottom['\"]|data-autom=['\"]shipping-continue-button['\"]"
        return SelectorResult(
            xpath=xpath,
            regex_pattern=regex_pattern,
            data_autom="shipping-continue-button",
            description="Continue to Payment Button"
        )

class ButtonDetector:
    """Regex-based button detection for flexible matching"""
    
    @staticmethod
    def detect_purchase_button_text(button_text: str) -> Optional[str]:
        """
        Detect if button is a purchase button (Buy/Pre-order/Add to Cart)
        
        Args:
            button_text: Text content of the button
        
        Returns:
            "buy" | "preorder" | "add_to_cart" | None
        """
        button_text_lower = button_text.lower().strip()
        
        if re.search(r'\bpre[\s-]?order\b', button_text_lower):
            return "preorder"
        elif re.search(r'\bbuy\b|\badd\s+to\s+(?:bag|cart)\b', button_text_lower):
            return "buy"
        else:
            return None
    
    @staticmethod
    def detect_continue_button_text(button_text: str) -> bool:
        """
        Detect if button is a continue/proceed button
        
        Args:
            button_text: Text content of the button
        
        Returns:
            True if button is continue/proceed, False otherwise
        """
        button_text_lower = button_text.lower().strip()
        return bool(re.search(r'\b(?:continue|proceed|next)\b', button_text_lower))
    
    @staticmethod
    def detect_by_html_content(html_content: str, pattern: str, flags=re.IGNORECASE | re.DOTALL) -> bool:
        """
        Detect if HTML content matches a regex pattern
        
        Args:
            html_content: HTML string to search
            pattern: Regex pattern
            flags: Regex flags
        
        Returns:
            True if pattern found, False otherwise
        """
        return bool(re.search(pattern, html_content, flags))
    
    @staticmethod
    def extract_all_buttons_with_text(html_content: str) -> Dict[str, str]:
        """
        Extract all buttons and their text content from HTML
        
        Args:
            html_content: HTML string
        
        Returns:
            Dict of {button_locator: button_text}
        """
        buttons = {}
        
        # Match button tags with content
        button_pattern = r'<button[^>]*?data-autom=[\'"]([^\'"]+)[\'"][^>]*?>([^<]*)</button>'
        
        for match in re.finditer(button_pattern, html_content, re.IGNORECASE):
            data_autom = match.group(1)
            text = match.group(2).strip()
            buttons[data_autom] = text
        
        return buttons


# ===== SELECTOR REGISTRY =====

class SelectorRegistry:
    """Centralized registry of all selectors"""
    
    def __init__(self):
        self.selectors: Dict[str, SelectorResult] = {}
    
    def register(self, name: str, selector: SelectorResult):
        """Register a selector"""
        self.selectors[name] = selector
        logger.info(f"Registered selector: {name} -> {selector.data_autom}")
    
    def get(self, name: str) -> Optional[SelectorResult]:
        """Get a registered selector"""
        return self.selectors.get(name)
    
    def get_xpath(self, name: str) -> Optional[str]:
        """Get XPath for a selector"""
        selector = self.get(name)
        return selector.xpath if selector else None
    
    def get_regex(self, name: str) -> Optional[str]:
        """Get Regex pattern for a selector"""
        selector = self.get(name)
        return selector.regex_pattern if selector else None


if __name__ == "__main__":
    # Test selector building
    print("=" * 60)
    print("TESTING SELECTOR BUILDERS")
    print("=" * 60)
    
    # Test color selector
    color_sel = DimensionSelectors.build_color_selector("starwhite")
    print(f"\n✅ Color Selector:\n{color_sel}")
    
    # Test storage selector
    storage_sel = DimensionSelectors.build_storage_selector("256gb")
    print(f"\n✅ Storage Selector:\n{storage_sel}")
    
    # Test trade-in selector
    tradein_sel = OptionSelectors.build_tradein_selector("choose-noTradeIn")
    print(f"\n✅ Trade-in Selector:\n{tradein_sel}")
    
    # Test AppleCare selector
    applecare_sel = OptionSelectors.build_applecare_selector("noapplecare")
    print(f"\n✅ AppleCare Selector:\n{applecare_sel}")
    
    # Test button detection
    print("\n" + "=" * 60)
    print("TESTING BUTTON DETECTION")
    print("=" * 60)
    
    test_texts = [
        "Pre-order",
        "Buy Now",
        "Add to Cart",
        "Add to Bag",
        "View Pricing",
        "Notify Me",
        "Continue",
        "Proceed"
    ]
    
    for text in test_texts:
        purchase = ButtonDetector.detect_purchase_button_text(text)
        continue_btn = ButtonDetector.detect_continue_button_text(text)
        print(f"  '{text}' -> purchase={purchase}, continue={continue_btn}")