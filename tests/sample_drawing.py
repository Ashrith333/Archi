"""Produce an original, synthetic two-sheet drawing for local tests."""
import sys
from io import BytesIO
from pathlib import Path
from reportlab.pdfgen import canvas

def sample():
    data=BytesIO()
    doc=canvas.Canvas(data)
    def page(lines):
        for i,line in enumerate(lines):
            doc.drawString(36,790-i*25,line)
        doc.showPage()
    page([
        "A101 | SYNTHETIC WORKSHOP PLAN",
        "All dimensions in mm; SW corner is local (0, 0); finished floor = 0.",
        "6400 OVERALL E-W", "4400 OVERALL N-S", "EXTERIOR WALLS: 180 thick",
        "D01 C/L 1750", "D01 850", "W01 C/L 2200", "W01 1250",
    ])
    page([
        "A201 | SYNTHETIC WORKSHOP SCHEDULE",
        "2900 WALL HEIGHT", "SL01 | 160 thick",
        "D01 | South wall | 850 W x 2050 H | no threshold",
        "W01 | East wall | 1250 W x 1050 H | sill 910",
    ])
    doc.save()
    return data.getvalue()

if __name__=="__main__":
    Path(sys.argv[1] if len(sys.argv)>1 else "example.pdf").write_bytes(sample())
