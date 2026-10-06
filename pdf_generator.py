"""
pdf_generator.py
Generates clean PDF order summary documents upon successful task completion.
Handles full UTF-8 / multi-language character encoding safely.
"""

import os
from typing import Any, Dict
from fpdf import FPDF


def clean_text(text: Any) -> str:
    """
    Sanitizes any input text so standard FPDF core fonts (latin-1)
    never throw encoding errors on non-ASCII / Chinese / Unicode characters.
    """
    if text is None:
        return "N/A"
    if not isinstance(text, str):
        text = str(text)

    # Normalize common Unicode characters to printable ASCII/Latin-1 equivalents
    replacements = {
        "•": "*",
        "…": "...",
        "—": "-",
        "–": "-",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "™": "(TM)",
        "®": "(R)",
        "©": "(C)"
    }
    for orig, repl in replacements.items():
        text = text.replace(orig, repl)

    # Encode to latin-1 replacing unencodable characters with '?'
    return text.encode("latin-1", errors="replace").decode("latin-1")


class PDFReportGenerator:

    def __init__(self, output_dir: str = "reports/pdf"):
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    def generate_report(self, task_data: Dict[str, Any]) -> str:
        """Generates a PDF order report safely handling any Unicode text."""
        task_id = str(task_data.get("task_id", "unknown_task"))
        pdf_path = os.path.join(self.output_dir, f"Receipt_{task_id}.pdf")

        pdf = FPDF()
        pdf.add_page()

        # Enable auto page break
        pdf.set_auto_page_break(auto=True, margin=15)

        # Header
        pdf.set_font("Helvetica", "B", 18)
        pdf.cell(0, 10, clean_text("Order Execution Summary"), ln=True, align="C")

        pdf.set_font("Helvetica", "I", 10)
        pdf.cell(
            0,
            10,
            clean_text(f"Generated automatically for Task: {task_id}"),
            ln=True,
            align="C",
        )
        pdf.ln(10)

        # Content Table Header
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(60, 10, clean_text("Parameter"), border=1)
        pdf.cell(120, 10, clean_text("Execution Details"), border=1, ln=True)

        pdf.set_font("Helvetica", "", 10)
        details = [
            ("Task ID", str(task_id)),
            ("Order Reference", str(task_data.get("order_number", "N/A"))),
            ("Product Model", str(task_data.get("product_model", "N/A"))),
            ("Recipient Name", str(task_data.get("contact_name", "N/A"))),
            ("Delivery Schedule", str(task_data.get("delivery_schedule", "N/A"))),
            ("Payment Method", str(task_data.get("payment_card_ref", "**** Card"))),
            (
                "Execution Time",
                f"{task_data.get('duration_seconds', 0.0)} seconds",
            ),
            ("Status", str(task_data.get("status", "SUCCESS")).upper()),
        ]

        # Render rows safely
        for label, val in details:
            safe_label = clean_text(label)
            safe_val = clean_text(val)
            pdf.cell(60, 8, safe_label, border=1)
            pdf.cell(120, 8, safe_val, border=1, ln=True)

        pdf.output(pdf_path)
        return pdf_path


if __name__ == "__main__":
    generator = PDFReportGenerator(output_dir="reports")
    sample_data = {
        "task_id": "TASK-8839",
        "order_number": "W1029384756",
        "product_model": "iPhone 16 Pro - 256GB Natural Titanium (檢視 訂單)",
        "delivery_schedule": "Thu Oct 8, 2026 - Standard Shipping",
        "contact_name": "Toufeeque Ali",
        "payment_card_ref": "•••• •••• •••• 8812",
        "duration_seconds": 42.5,
        "screenshot_path": "reports/screenshots/confirmation_TASK-8839.png",
        "browser_profile": "Playwright-Stealth-V2",
    }
    path = generator.generate_report(sample_data)
    print(f"Generated sample report safely at: {path}")