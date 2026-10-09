"""
apply_patches.py
Patches automation.py and user_config.py in place for the order-lines restructure.

    python apply_patches.py            # run in the project folder
    python apply_patches.py path/to/project

Every edit replaces one exact piece of text. If any piece is not found exactly once the script
stops WITHOUT changing that file and says which edit failed. Originals are saved as *.bak.
Running it twice is safe: files that already contain the patch are skipped.
"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent

# ----------------------------------------------------------------------------------------------
# user_config.py
# ----------------------------------------------------------------------------------------------
USER_CONFIG = [
    ("unique_id and line_id fields",
     "    timing: TimingConfig = field(default_factory=TimingConfig)\n",
     "    timing: TimingConfig = field(default_factory=TimingConfig)\n"
     "    unique_id: str = \"\"   # e.g. 2610091530-AB12-L01-003, set by the planner\n"
     "    line_id: int = 0       # order line this order belongs to\n"),
]

# ----------------------------------------------------------------------------------------------
# automation.py
# ----------------------------------------------------------------------------------------------
HELPERS = '''    # ------------------------------------------------------------------
    # Place-order outcome: order number, site rejection, or nothing
    # ------------------------------------------------------------------
    # Visible, short messages that read like a rejection (English and Chinese).
    DECLINE_JS = r"""() => {
        const rx = /declin|invalid|not accepted|not valid|incorrect|unable to|could not|try again|problem with|拒絕|拒绝|失敗|失败|無法|无法|無效|无效|不正確|不正确|請重試|请重试|有問題|有问题/i;
        const sel = '[role="alert"], .form-message-error, .form-textbox-error, .rs-checkout-error, [class*="error" i], [data-autom*="error" i]';
        const seen = new Set();
        for (const el of document.querySelectorAll(sel)) {
            if (!el.getClientRects().length) continue;
            const t = (el.innerText || '').trim().replace(/\\s+/g, ' ');
            if (t && t.length <= 200 && rx.test(t)) seen.add(t);
        }
        return [...seen].join(' | ').slice(0, 300);
    }"""

    async def _detect_decline(self) -> str:
        """Visible rejection text on the page, or ''."""
        try:
            return (await self.page.evaluate(self.DECLINE_JS)) or ""
        except Exception as e:
            self._raise_if_closed(e)
            return ""

    async def _wait_outcome(self, baseline: str, timeout: int = 30000):
        """After Place Order: ('ok', order_number) | ('declined', text) | ('timeout', '')."""
        order_el = self.page.locator('[data-autom="order-number"]').first
        deadline = time.time() + timeout / 1000
        while time.time() < deadline:
            try:
                if await order_el.is_visible():
                    return "ok", (await order_el.text_content() or "").strip()
            except Exception as e:
                self._raise_if_closed(e)
            text = await self._detect_decline()
            if text and text != baseline:
                return "declined", text
            await asyncio.sleep(0.4)
        return "timeout", ""

'''

AUTOMATION = [
    ("import max_qty_for",
     "from pdf_generator import PDFReportGenerator\n",
     "from pdf_generator import PDFReportGenerator\nfrom order_planner import max_qty_for\n"),

    ("quantity dropdown selector (the hidden twin must not match)",
     "    QUANTITY_CSS = (\n"
     "        'select[data-autom*=\"quantity\" i], select[id*=\"quantity\" i], '\n"
     "        'select[name*=\"quantity\" i], select[data-autom*=\"qty\" i], select[class*=\"quantity\" i]'\n"
     "    )\n",
     "    # Apple's visible dropdown. Its hidden twin (.rs-quantity-hidden-select) must not match.\n"
     "    QUANTITY_CSS = 'select[data-autom=\"item-quantity-dropdown\"], select.rs-quantity-dropdown'\n"),

    ("uid and place_clicked in __init__",
     "        self.start_time = time.time()\n",
     "        self.start_time = time.time()\n"
     "        self.uid = getattr(config, \"unique_id\", \"\") or config.task_id\n"
     "        self.place_clicked = False\n"),

    ("screenshot file name carries the unique id",
     "        filename = f\"{prefix}_{self.config.task_id}_{timestamp}.png\"\n",
     "        filename = f\"{prefix}_{self.uid}_{self.config.task_id}_{timestamp}.png\"\n"),

    ("PDF gets id, color, storage and the verified quantity",
     "            pdf_path = pdf_generator.generate_report(pdf_payload)\n",
     "            qty = self.order_result.get(\"items_in_bag\") or self.config.phone_config.quantity\n"
     "            self.order_result[\"quantity\"] = qty\n"
     "            pdf_payload.update({\n"
     "                \"unique_id\": self.uid,\n"
     "                \"color\": self.config.phone_config.color.value,\n"
     "                \"storage\": self.config.phone_config.storage.value,\n"
     "                \"quantity\": qty,\n"
     "            })\n"
     "            pdf_path = pdf_generator.generate_report(pdf_payload)\n"),

    ("max quantity check in _validate_product",
     "        if product.get(\"has_size\") and not product.get(\"default_size\"):\n",
     "        _limit = max_qty_for(product_lower, self.config.phone_config.color.value,\n"
     "                             self.config.phone_config.storage.value)\n"
     "        if self.config.phone_config.quantity > _limit:\n"
     "            raise ValueError(\n"
     "                f\"Quantity {self.config.phone_config.quantity} is above the limit of {_limit} for \"\n"
     "                f\"{product['name']} {self.config.phone_config.color.value} \"\n"
     "                f\"{self.config.phone_config.storage.value}\"\n"
     "            )\n\n"
     "        if product.get(\"has_size\") and not product.get(\"default_size\"):\n"),

    ("check the site really offers the wanted quantity",
     "        sel = sel_all.first\n"
     "        current = await sel.input_value()\n",
     "        sel = sel_all.first\n"
     "        offered = [int(v) for v in await sel.evaluate(\"(el) => [...el.options].map(o => o.value)\")\n"
     "                   if str(v).isdigit()]\n"
     "        if offered and qty not in offered:\n"
     "            raise Exception(f\"The site offers at most {max(offered)} of this phone per order (wanted {qty})\")\n"
     "        current = await sel.input_value()\n"),

    ("remember what the page says before Place Order is clicked",
     "        # 11d: click \"Place Your Order\"\n"
     "        order_placed = False\n",
     "        baseline = await self._detect_decline()\n\n"
     "        # 11d: click \"Place Your Order\"\n"
     "        order_placed = False\n"),

    ("mark the click; report a rejection before it",
     "        if not order_placed:\n"
     "            raise Exception(\"Could not locate or click the final 'Place Order' button.\")\n",
     "        if not order_placed:\n"
     "            text = await self._detect_decline()\n"
     "            if text:\n"
     "                logger.error(f\"   DECLINED: {text}\")\n"
     "                raise Exception(f\"Card or address rejected before the order was placed: {text}\")\n"
     "            raise Exception(\"Could not locate or click the final 'Place Order' button.\")\n"
     "        self.place_clicked = True\n"
     "        logger.info(\"   PLACE_CLICKED - order submitted, waiting for the result\")\n"),

    ("wait for order number OR a rejection (a timeout is now 'unverified')",
     "        order_number = None\n"
     "        try:\n"
     "            order_number_el = self.page.locator('[data-autom=\"order-number\"]').first\n"
     "            if await self._visible(order_number_el, 30000):\n"
     "                order_number = (await order_number_el.text_content() or \"\").strip()\n"
     "        except Exception as e:\n"
     "            self._raise_if_closed(e)\n",
     "        outcome, text = await self._wait_outcome(baseline, 30000)\n"
     "        if outcome == \"declined\":\n"
     "            logger.error(f\"   DECLINED: {text}\")\n"
     "            raise Exception(f\"Order rejected by the site: {text}\")\n"
     "        if outcome == \"timeout\":\n"
     "            raise Exception(\"No order number or error appeared 30s after Place Order; \"\n"
     "                            \"the order may or may not exist\")\n"
     "        order_number = text\n"),

    ("outcome helper methods",
     "    async def _step_place_order(self):\n",
     HELPERS + "    async def _step_place_order(self):\n"),
]

JOBS = [("user_config.py", USER_CONFIG, "unique_id: str"), ("automation.py", AUTOMATION, "def _wait_outcome")]


def patch(name, edits, done_marker):
    path = ROOT / name
    if not path.exists():
        print(f"[skip] {name} not found in {ROOT}")
        return True
    text = path.read_text(encoding="utf-8")
    if done_marker in text:
        print(f"[skip] {name} already patched")
        return True
    failed = []
    for label, old, new in edits:
        n = text.count(old)
        if n != 1:
            failed.append(f"  - {label}: found {n} times (expected 1)")
        else:
            text = text.replace(old, new)
    if failed:
        print(f"[FAIL] {name} was NOT changed. These pieces did not match:")
        print("\n".join(failed))
        return False
    path.with_name(name + ".bak").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    path.write_text(text, encoding="utf-8")
    try:
        compile(text, name, "exec")
    except SyntaxError as e:
        print(f"[WARN] {name} patched but does not compile: {e}. Restore from {name}.bak")
        return False
    print(f"[ok]   {name}: {len(edits)} edits applied (backup: {name}.bak)")
    return True


if __name__ == "__main__":
    ok = all([patch(*j) for j in JOBS])
    sys.exit(0 if ok else 1)