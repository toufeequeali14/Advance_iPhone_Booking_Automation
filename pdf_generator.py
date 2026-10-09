"""
pdf_generator.py
One PDF receipt per successful order. File name: Receipt_<unique_id>_<task_id>.pdf
Handles non-latin text safely (core fonts are latin-1 only).
"""

import os
from typing import Any, Dict
from fpdf import FPDF


def clean_text(text: Any) -> str:
    """Make text safe for FPDF core fonts (latin-1)."""
    if text is None:
        return "N/A"
    if not isinstance(text, str):
        text = str(text)
    replacements = {
        "•": "*", "…": "...", "—": "-", "–": "-",
        "“": '"', "”": '"', "‘": "'", "’": "'",
        "™": "(TM)", "®": "(R)", "©": "(C)",
    }
    for orig, repl in replacements.items():
        text = text.replace(orig, repl)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _bag_check(d: Dict[str, Any]) -> str:
    found, removed, final = d.get("bag_phones_found", ""), d.get("bag_phones_removed", ""), d.get("bag_phones_final", "")
    if found == "" and final == "":
        return "N/A"
    return f"found {found or 0}, removed {removed or 0}, final {final or 0}"


class PDFReportGenerator:

    def __init__(self, output_dir: str = "reports/pdf"):
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    def generate_report(self, task_data: Dict[str, Any]) -> str:
        task_id = str(task_data.get("task_id", "unknown_task"))
        unique_id = str(task_data.get("unique_id") or "")
        stem = f"{unique_id}_{task_id}" if unique_id else task_id
        pdf_path = os.path.join(self.output_dir, f"Receipt_{stem}.pdf")

        pdf = FPDF()
        pdf.add_page()
        pdf.set_auto_page_break(auto=True, margin=15)

        pdf.set_font("Helvetica", "B", 18)
        pdf.cell(0, 10, clean_text("Order Execution Summary"), ln=True, align="C")
        pdf.set_font("Helvetica", "I", 10)
        pdf.cell(0, 10, clean_text(f"Order {unique_id or task_id}"), ln=True, align="C")
        pdf.ln(10)

        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(60, 10, clean_text("Parameter"), border=1)
        pdf.cell(120, 10, clean_text("Execution Details"), border=1, ln=True)

        pdf.set_font("Helvetica", "", 10)
        details = [
            ("Order ID", unique_id or task_id),
            ("Task ID", task_id),
            ("Order Reference", task_data.get("order_number", "N/A")),
            ("Product Model", task_data.get("product_model", "N/A")),
            ("Color", task_data.get("color", "N/A")),
            ("Storage", task_data.get("storage", "N/A")),
            ("Quantity", task_data.get("quantity", "N/A")),
            ("Bag Check", _bag_check(task_data)),
            ("Recipient Name", task_data.get("contact_name", "N/A")),
            ("Delivery Schedule", task_data.get("delivery_schedule", "N/A")),
            ("Payment Method", task_data.get("payment_card_ref", "**** Card")),
            ("Execution Time", f"{task_data.get('duration_seconds', 0.0)} seconds"),
            ("Status", str(task_data.get("status", "SUCCESS")).upper()),
        ]
        for label, val in details:
            pdf.cell(60, 8, clean_text(label), border=1)
            pdf.cell(120, 8, clean_text(str(val)), border=1, ln=True)

        pdf.output(pdf_path)
        return pdf_path


if __name__ == "__main__":
    path = PDFReportGenerator(output_dir="reports").generate_report({
        "task_id": "task_001", "unique_id": "2610091530-AB12-L01-001", "order_number": "W1029384756",
        "product_model": "iPhone 18 Pro - 256gb", "color": "silver", "storage": "256gb", "quantity": 2,
        "bag_phones_found": 2, "bag_phones_removed": 0, "bag_phones_final": 2,
        "delivery_schedule": "Thu Oct 15, 2026", "contact_name": "John Doe",
        "payment_card_ref": "•••• •••• •••• 8812", "duration_seconds": 42.5,
    })
    print(f"Generated sample report at: {path}")