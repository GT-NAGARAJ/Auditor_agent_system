"""Convert markdown audit reports to PDF format."""

import re
from pathlib import Path
from datetime import datetime
from fpdf import FPDF

from src.utils.config import REPORTS_DIR


class _ReportPDF(FPDF):
    def header(self):
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(100, 100, 100)
        self.cell(95, 8, "ISO 27001:2022 Audit Report - Meridian Pay Sdn. Bhd.", align="L")
        self.cell(95, 8, "CONFIDENTIAL", align="R", new_x="LMARGIN", new_y="NEXT")
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(4)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(128, 128, 128)
        self.cell(0, 10, f"Page {self.page_no()}/{{nb}}", align="C")


def _sanitize(text):
    """Strip markdown formatting and ensure latin-1 safe output."""
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"\*(.*?)\*", r"\1", text)
    text = re.sub(r"`(.*?)`", r"\1", text)
    # Replace emoji with ASCII
    for emoji, replacement in [("\u2705", "[OK]"), ("\u26a0\ufe0f", "[!]"), ("\u274c", "[X]")]:
        text = text.replace(emoji, replacement)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def generate_pdf(markdown_content: str) -> Path:
    """Convert markdown report to PDF. Returns path to generated file."""
    pdf = _ReportPDF()
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()

    lines = markdown_content.split("\n")
    i = 0

    while i < len(lines):
        stripped = lines[i].strip()

        if not stripped:
            pdf.ln(3)
            i += 1
            continue

        # Headings
        if stripped.startswith("# "):
            pdf.set_font("Helvetica", "B", 16)
            pdf.set_text_color(0, 51, 102)
            pdf.multi_cell(0, 8, _sanitize(stripped[2:]), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(4)
        elif stripped.startswith("## "):
            pdf.ln(4)
            pdf.set_font("Helvetica", "B", 13)
            pdf.set_text_color(0, 76, 153)
            pdf.multi_cell(0, 7, _sanitize(stripped[3:]), new_x="LMARGIN", new_y="NEXT")
            pdf.line(10, pdf.get_y(), 200, pdf.get_y())
            pdf.ln(3)
        elif stripped.startswith("### "):
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 11)
            pdf.set_text_color(0, 0, 0)
            pdf.multi_cell(0, 6, _sanitize(stripped[4:]), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)

        # Tables
        elif stripped.startswith("|") and stripped.endswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                row = lines[i].strip()
                if not all(c in "|-: " for c in row):
                    rows.append([_sanitize(c.strip()) for c in row.split("|")[1:-1]])
                i += 1
            if rows:
                ncols = len(rows[0])
                w = 190 / max(ncols, 1)
                for ri, row in enumerate(rows):
                    pdf.set_font("Helvetica", "B" if ri == 0 else "", 8)
                    pdf.set_text_color(0, 0, 0)
                    for cell in row:
                        pdf.cell(w, 5, cell[:45], border=1)
                    pdf.ln()
                pdf.ln(2)
            continue

        # Bullets
        elif stripped.startswith("- ") or stripped.startswith("* "):
            pdf.set_font("Helvetica", "", 10)
            pdf.set_text_color(0, 0, 0)
            pdf.multi_cell(0, 5, f"    - {_sanitize(stripped[2:])}", new_x="LMARGIN", new_y="NEXT")

        # Numbered lists
        elif re.match(r"^\d+\.", stripped):
            pdf.set_font("Helvetica", "", 10)
            pdf.set_text_color(0, 0, 0)
            pdf.multi_cell(0, 5, f"  {_sanitize(stripped)}", new_x="LMARGIN", new_y="NEXT")

        # Normal text
        else:
            pdf.set_font("Helvetica", "", 10)
            pdf.set_text_color(0, 0, 0)
            pdf.multi_cell(0, 5, _sanitize(stripped), new_x="LMARGIN", new_y="NEXT")

        i += 1

    # Save
    out_path = REPORTS_DIR / f"audit_report_{datetime.now().strftime('%Y-%m-%d')}.pdf"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out_path))
    return out_path
