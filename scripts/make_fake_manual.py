"""Generate the synthetic fixture manual. Nothing in it is a real procedure."""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "fixtures" / "manuals" / "fake_manual.pdf"


def build(path: Path = OUT, pages: int = 60) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    for number in range(1, pages + 1):
        pdf.add_page()
        pdf.set_font("Helvetica", size=14)
        if number == 55 and pages >= 55:
            pdf.set_fill_color(30, 30, 30)
            pdf.rect(20, 40, 160, 80, style="F")
            continue
        if number == 2:
            pdf.cell(0, 10, "CONTENTS", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=11)
            pdf.multi_cell(
                0,
                6,
                "ABS (EATC) . . . . . . . . . . 131\n"
                "WHEEL NUTS . . . . . . . . . . 369\n"
                "This contents page is fictional and should not be a search hit.\n",
            )
            continue
        if number == 8:
            pdf.cell(0, 10, "E306781", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=11)
            pdf.multi_cell(0, 6, "Figure only. Not a procedure.\n")
            continue
        if number == 12:
            pdf.cell(0, 10, "FRONT AXLE", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=11)
            pdf.multi_cell(
                0,
                6,
                "Front axle hub nut torque specification (fictional fixture): "
                "250 N-m (2550 kgf-cm, 184 ft-lbf). "
                "Verify against the original manual page. This sentence is not from any factory book.",
            )
            continue
        if number == 18:
            pdf.cell(0, 10, "WARNING LAMPS AND INDICATORS", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=11)
            pdf.multi_cell(
                0,
                6,
                "Powertrain malfunction (wrench). This warning lamp means the gasoline "
                "powertrain needs service. It is not the lug wrench and not an interior lamp. "
                "Fictional fixture text.\n",
            )
            continue
        if number == 19:
            pdf.cell(0, 10, "INTERIOR LAMPS", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=11)
            pdf.multi_cell(
                0,
                6,
                "Dome light and map light. A small wrench icon is printed near the lamp switch. "
                "Fictional fixture text.\n",
            )
            continue
        if number == 22:
            pdf.cell(0, 10, "LUG WRENCH", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=11)
            pdf.multi_cell(
                0,
                6,
                "The lug wrench is stored with the jack. Use it on the wheel nuts. "
                "Fictional fixture text.\n",
            )
            continue
        if number == 30:
            pdf.cell(0, 10, "P0420 CATALYST SYSTEM", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=11)
            pdf.multi_cell(
                0,
                6,
                "Code P0420 appears in this fictional section so the indexer can link a trouble code "
                "to a page. Check the catalyst and the oxygen sensors using the real factory procedure. "
                "This paragraph is synthetic.",
            )
            continue
        if number == 40:
            pdf.cell(0, 10, "P0171 SYSTEM TOO LEAN", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=11)
            pdf.multi_cell(
                0,
                6,
                "Code P0171 is mentioned here as a second fictional diagnostic section. "
                "Do not treat this page as a repair instruction.",
            )
            continue
        pdf.cell(0, 10, f"SECTION {number} SERVICE INFORMATION", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=11)
        pdf.multi_cell(
            0,
            6,
            (
                "Fictional service text used only to exercise search. "
                "No torque value and no trouble code on this page. "
            )
            * 8,
        )
    pdf.output(path)
    return path


if __name__ == "__main__":
    print(build())
