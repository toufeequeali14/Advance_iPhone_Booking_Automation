"""
Element Finder with XPath → Regex Fallback Mechanism
Primary strategy: XPath selectors
Fallback strategy: Regex pattern matching on page HTML
"""

import re
import logging
import asyncio
from typing import Optional, Tuple, Dict, Any, List
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)

# ===== ENUMS =====

class FinderStrategy(str, Enum):
    """Strategy used to find element"""
    XPATH_SUCCESS = "xpath_success"
    REGEX_FALLBACK = "regex_fallback"
    REGEX_HTML_SCAN = "regex_html_scan"
    MANUAL_FALLBACK = "manual_fallback"
    NOT_FOUND = "not_found"


# ===== DATACLASS =====

@dataclass
class FinderResult:
    """Result from element finder"""
    found: bool
    locator: Optional[Any] = None  # Playwright locator or element
    strategy: FinderStrategy = FinderStrategy.NOT_FOUND
    xpath_used: Optional[str] = None
    regex_used: Optional[str] = None
    html_match: Optional[str] = None
    error: Optional[str] = None
    attempt_count: int = 0
    
    def __repr__(self):
        status = "✅" if self.found else "❌"
        return (
            f"{status} FinderResult("
            f"found={self.found}, "
            f"strategy={self.strategy.value}, "
            f"xpath={self.xpath_used}, "
            f"attempts={self.attempt_count})"
        )


# ===== ELEMENT FINDER CLASS =====

class ElementFinder:
    """
    Smart element finder with multi-strategy approach:
    1. Try XPath selector
    2. If XPath fails, try regex on page HTML
    3. If regex fails, provide detailed error log
    """
    
    def __init__(self, page, config: Dict[str, Any]):
        """
        Initialize finder
        
        Args:
            page: Playwright page object
            config: Configuration dict with timing settings
        """
        self.page = page
        self.config = config
        self.max_retries = config.get("max_retries", 3)
        self.retry_backoff = config.get("retry_backoff", 1.5)
    
    async def find_and_click(
        self,
        xpath: str,
        regex_pattern: Optional[str] = None,
        description: str = "",
        delay_before_click: float = 0,
        delay_after_click: float = 0
    ) -> FinderResult:
        """
        Find element using XPath → Regex fallback, then click it
        
        Args:
            xpath: XPath selector (primary)
            regex_pattern: Regex pattern (fallback)
            description: Description for logging
            delay_before_click: Delay before clicking (seconds)
            delay_after_click: Delay after clicking (seconds)
        
        Returns:
            FinderResult with click status
        """
        # First, try to find the element
        result = await self.find_element(
            xpath=xpath,
            regex_pattern=regex_pattern,
            description=description
        )
        
        if not result.found:
            return result
        
        # Element found, now click it
        try:
            if delay_before_click > 0:
                await asyncio.sleep(delay_before_click)
                logger.info(f"Delayed {delay_before_click}s before click")
            
            # Click based on strategy
            if result.strategy == FinderStrategy.XPATH_SUCCESS:
                locator = self.page.locator(xpath)
                await locator.click()
                logger.info(f"✅ Clicked element via XPath: {description}")

            elif result.strategy == FinderStrategy.REGEX_FALLBACK:
                # For regex fallback, we need to use JavaScript to click
                # because Playwright locator doesn't work with regex results
                await self._click_via_regex_match(result)
                logger.info(f"✅ Clicked element via Regex: {description}")

            if delay_after_click > 0:
                await asyncio.sleep(delay_after_click)

            result.found = True
            return result

        except Exception as e:
            logger.error(f"❌ Failed to click element: {str(e)}")
            result.found = False
            result.error = f"Click failed: {str(e)}"
            return result

    async def find_element(
        self,
        xpath: str,
        regex_pattern: Optional[str] = None,
        description: str = ""
    ) -> FinderResult:
        """
        Find element using multi-strategy approach

        Primary: XPath selector
        Fallback 1: Regex on page HTML
        Fallback 2: JavaScript element scan

        Args:
            xpath: XPath selector
            regex_pattern: Regex pattern for fallback
            description: Description for logging

        Returns:
            FinderResult
        """
        result = FinderResult(
            found=False,
            xpath_used=xpath,
            regex_used=regex_pattern,
            attempt_count=0
        )

        # Strategy 1: Try XPath
        logger.info(f"🔍 Finding element: {description}")
        logger.debug(f"   XPath: {xpath}")

        xpath_result = await self._try_xpath(xpath, result)
        if xpath_result:
            return xpath_result

        # Strategy 2: Try Regex on HTML
        if regex_pattern:
            logger.info(f"   Falling back to Regex pattern...")
            logger.debug(f"   Regex: {regex_pattern}")

            regex_result = await self._try_regex(regex_pattern, result)
            if regex_result:
                return regex_result

        # Strategy 3: JavaScript-based element scan
        logger.info(f"   Attempting JavaScript fallback...")
        js_result = await self._try_javascript_scan(xpath, result)
        if js_result:
            return js_result

        # All strategies failed
        logger.error(f"❌ Failed to find element: {description}")
        result.found = False
        result.strategy = FinderStrategy.NOT_FOUND
        result.error = f"Element not found with any strategy: {description}"

        return result

    async def _try_xpath(self, xpath: str, result: FinderResult) -> Optional[FinderResult]:
        """
        Strategy 1: Try XPath selector

        Returns:
            FinderResult if found, None if not found
        """
        try:
            result.attempt_count += 1

            # Wait for element with timeout
            timeout = self.config.get("element_timeout", 10000)
            locator = self.page.locator(xpath)

            await locator.wait_for(timeout=timeout, state="attached")

            # Verify it's visible
            is_visible = await locator.is_visible()

            if is_visible:
                logger.debug(f"   ✅ XPath found and visible")
                result.found = True
                result.locator = locator
                result.strategy = FinderStrategy.XPATH_SUCCESS
                return result
            else:
                logger.debug(f"   ⚠️  XPath found but not visible")
                return None

        except Exception as e:
            logger.debug(f"   ⚠️  XPath failed: {str(e)}")
            return None

    async def _try_regex(self, regex_pattern: str, result: FinderResult) -> Optional[FinderResult]:
        """
        Strategy 2: Try Regex on page HTML

        Returns:
            FinderResult if found, None if not found
        """
        try:
            result.attempt_count += 1

            # Get page HTML
            html_content = await self.page.content()

            # Try regex match
            match = re.search(regex_pattern, html_content, re.IGNORECASE | re.DOTALL)

            if match:
                logger.debug(f"   ✅ Regex pattern matched")
                result.found = True
                result.strategy = FinderStrategy.REGEX_FALLBACK
                result.html_match = match.group(0)[:200]  # First 200 chars
                return result
            else:
                logger.debug(f"   ⚠️  Regex pattern not found in HTML")
                return None

        except Exception as e:
            logger.debug(f"   ⚠️  Regex search failed: {str(e)}")
            return None

    async def _try_javascript_scan(self, xpath: str, result: FinderResult) -> Optional[FinderResult]:
        """
        Strategy 3: JavaScript-based element scan

        Uses client-side JavaScript to find elements that might be
        dynamically rendered or have unstable selectors

        Returns:
            FinderResult if found, None if not found
        """
        try:
            result.attempt_count += 1

            # Try XPath via JavaScript - escape single quotes in XPath
            safe_xpath = xpath.replace("'", "\\'")
            js_xpath = f"""
            (function() {{
                const xpath = '{safe_xpath}';
                const result = document.evaluate(
                    xpath,
                    document,
                    null,
                    XPathResult.FIRST_ORDERED_NODE_TYPE,
                    null
                );
                return result.singleNodeValue ? true : false;
            }})()
            """

            element_exists = await self.page.evaluate(js_xpath)

            if element_exists:
                logger.debug(f"   ✅ JavaScript found element")
                result.found = True
                result.strategy = FinderStrategy.MANUAL_FALLBACK
                # Store XPath for later use
                result.locator = self.page.locator(xpath)
                return result
            else:
                logger.debug(f"   ⚠️  JavaScript scan found no element")
                return None

        except Exception as e:
            logger.debug(f"   ⚠️  JavaScript scan failed: {str(e)}")
            return None

    async def _click_via_regex_match(self, result: FinderResult):
        """
        Click element when found via regex fallback
        Uses JavaScript to click the matched element
        """
        # Extract data-autom attribute from regex match if possible
        if result.html_match:
            autom_match = re.search(r'data-autom=[\'"]([^\'"]+)[\'"]', result.html_match)
            if autom_match:
                autom_value = autom_match.group(1)
                # Use data-autom to click - wrap in IIFE
                click_script = f"""
                (function() {{
                    const element = document.querySelector('[data-autom="{autom_value}"]');
                    if (element) {{
                        element.click();
                        return true;
                    }}
                    return false;
                }})()
                """
                try:
                    success = await self.page.evaluate(click_script)
                    if success:
                        return
                except Exception:
                    pass  # Continue to fallback

        # Fallback: try generic JavaScript click - wrap in IIFE and escape xpath
        safe_xpath = (result.xpath_used or "").replace("'", "\\'")
        click_script = f"""
        (function() {{
            const xpath = '{safe_xpath}';
            const evalResult = document.evaluate(
                xpath,
                document,
                null,
                XPathResult.FIRST_ORDERED_NODE_TYPE,
                null
            );
            const element = evalResult.singleNodeValue;
            if (element) {{
                element.click();
                return true;
            }}
            return false;
        }})()
        """
        try:
            success = await self.page.evaluate(click_script)
            if not success:
                raise Exception("Failed to click element via regex match")
        except Exception as e:
            raise Exception(f"Failed to click element via regex match: {str(e)}")

    async def find_button_by_text(
        self,
        text_patterns: List[str],
        description: str = ""
    ) -> Optional[FinderResult]:
        """
        Find button by text content using regex patterns

        Args:
            text_patterns: List of regex patterns to match button text
            description: Description for logging

        Returns:
            FinderResult if found
        """
        logger.info(f"🔍 Finding button by text: {description}")

        # Get all buttons with text
        buttons_script = """
        (function() {
            const buttons = document.querySelectorAll('button');
            const results = [];
            buttons.forEach(btn => {
                results.push({
                    text: btn.textContent.trim(),
                    dataAutom: btn.getAttribute('data-autom'),
                    visible: btn.offsetParent !== null
                });
            });
            return results;
        })()
        """

        try:
            buttons = await self.page.evaluate(buttons_script)

            # Search for matching button
            for pattern in text_patterns:
                for button in buttons:
                    if re.search(pattern, button['text'], re.IGNORECASE):
                        logger.info(f"✅ Found button: '{button['text']}' (data-autom: {button['dataAutom']})")

                        result = FinderResult(
                            found=True,
                            strategy=FinderStrategy.MANUAL_FALLBACK,
                            html_match=f"Button with text: {button['text']}"
                        )

                        # Create locator for this button
                        if button['dataAutom']:
                            xpath = f"//button[@data-autom='{button['dataAutom']}']"
                        else:
                            xpath = f"//button:has-text('{button['text']}')"

                        result.locator = self.page.locator(xpath)
                        return result

            logger.warning(f"❌ No button found matching patterns: {text_patterns}")
            return None

        except Exception as e:
            logger.error(f"Error finding button by text: {str(e)}")
            return None

    async def fill_input_field(
        self,
        xpath: str,
        value: str,
        regex_pattern: Optional[str] = None,
        clear_first: bool = True,
        description: str = ""
    ) -> FinderResult:
        """
        Find and fill an input field

        Args:
            xpath: XPath to input field
            value: Value to fill
            regex_pattern: Regex fallback pattern
            clear_first: Clear field before filling
            description: Description for logging

        Returns:
            FinderResult
        """
        logger.info(f"⌨️  Filling input field: {description}")

        # Find the input field
        result = await self.find_element(
            xpath=xpath,
            regex_pattern=regex_pattern,
            description=description
        )

        if not result.found:
            return result

        try:
            if result.strategy == FinderStrategy.XPATH_SUCCESS:
                locator = self.page.locator(xpath)

                if clear_first:
                    await locator.clear()

                await locator.fill(value)
                logger.info(f"✅ Filled input field: {description} = '{value}'")
                result.found = True

            else:
                # For regex fallback, use JavaScript - wrap in IIFE and escape quotes
                safe_xpath = xpath.replace("'", "\\'")
                safe_value = value.replace("'", "\\'")
                fill_script = f"""
                (function() {{
                    const xpath = '{safe_xpath}';
                    const result = document.evaluate(
                        xpath,
                        document,
                        null,
                        XPathResult.FIRST_ORDERED_NODE_TYPE,
                        null
                    );
                    const element = result.singleNodeValue;
                    if (element) {{
                        element.value = '{safe_value}';
                        element.dispatchEvent(new Event('change', {{ bubbles: true }}));
                        element.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        element.dispatchEvent(new Event('blur', {{ bubbles: true }}));
                        return true;
                    }}
                    return false;
                }})()
                """

                try:
                    success = await self.page.evaluate(fill_script)
                    if success:
                        logger.info(f"✅ Filled input field via JS: {description} = '{value}'")
                        result.found = True
                    else:
                        result.found = False
                        result.error = "Failed to fill input via JavaScript"
                except Exception as e:
                    logger.error(f"JS fill error: {str(e)}")
                    result.found = False
                    result.error = f"JavaScript error: {str(e)}"

            return result

        except Exception as e:
            logger.error(f"❌ Failed to fill input field: {str(e)}")
            result.found = False
            result.error = str(e)
            return result

    async def wait_for_element(
        self,
        xpath: str,
        timeout_ms: Optional[int] = None
    ) -> bool:
        """
        Wait for element to appear

        Args:
            xpath: XPath selector
            timeout_ms: Timeout in milliseconds

        Returns:
            True if element appears, False otherwise
        """
        try:
            timeout = timeout_ms or self.config.get("element_timeout", 10000)
            locator = self.page.locator(xpath)
            await locator.wait_for(timeout=timeout, state="attached")
            return True
        except:
            return False


# ===== LOGGING SETUP =====

def setup_logger(name: str, level=logging.INFO):
    """Setup logger for element finder"""
    logger = logging.getLogger(name)
    logger.setLevel(level)

    # Console handler
    handler = logging.StreamHandler()
    handler.setLevel(level)

    # Formatter
    formatter = logging.Formatter(
        '%(asctime)s | %(name)s | %(levelname)s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    handler.setFormatter(formatter)

    logger.addHandler(handler)
    return logger


if __name__ == "__main__":
    print("=" * 60)
    print("ELEMENT FINDER MODULE LOADED")
    print("=" * 60)
    print("\nAvailable classes:")
    print("  - ElementFinder: Multi-strategy element finding")
    print("  - FinderResult: Result dataclass")
    print("  - FinderStrategy: Strategy enum")
    print("\nUsage:")
    print("  finder = ElementFinder(page, config)")
    print("  result = await finder.find_and_click(xpath, regex_pattern, description)")