"""Native input, wrong-evidence and no-write CLI checks for vector-stack review."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from reportlab.pdfgen import canvas

from multi_level_vector_review import ReviewDiscrepancy, review_vector_stack


def fixture(defect=None):
    """Small explicit plan profile with source-stated horizontal, reviewed vertical data."""
    def panel(x):
        return {"crop_pt": [str(x), "10", str(x+96), "112"],
                "grid_pt": {"x": [str(x+2), str(x+34), str(x+86)],
                            "y": ["12", "39", "82"]},
                "dimensions_mm": {"x": ["3200", "5200"], "y": ["2700", "4300"]}}
    manifest = {"profile": "reviewed-vector-stack-v1", "pdf_sha256": "",
                "page": 1, "page_box_pt": ["0", "0", "345", "124"],
                "grid_mm": {"x": ["0", "3200", "8400"], "y": ["0", "2700", "7000"]},
                "templates": {k: panel(x) for k, x in zip("ABC", (8, 117, 231))},
                "levels": [{"id": f"L{i+1}", "template": k, "elevation_mm": str(z),
                            "slab_thickness_mm": str(t)}
                           for i, (k, z, t) in enumerate(zip("ABCCC", (0, 2850, 5900, 9070, 12120),
                                                             (160, 165, 170, 174, 182)))],
                "void": {"level": "L2", "box_pt": ["132", "23", "150", "35"]}}
    output = BytesIO()
    g = canvas.Canvas(output,pagesize=(345,124),pageCompression=0,invariant=1)
    g.setFont("Helvetica",6)
    for ident, t in manifest["templates"].items():
        x,y,X,Y = map(float,t["crop_pt"])
        g.rect(x,y,X-x,Y-y,stroke=1,fill=0)
        if ident!="B" or defect!="no_slab":
            g.rect(x+2,12,83 if ident=="B" and defect=="bad_slab" else 84,70,stroke=1,fill=0)
        g.drawString(x+7,48,"SLAB FOOTPRINT")
        label = ",".join(l["id"] for l in manifest["levels"] if l["template"] == ident)
        g.drawString(x+4, Y-10, f"PLAN {ident} LEVELS {label}")
        if ident=="B" and defect=="duplicate_caption":
            g.drawString(x+4,Y-10,f"PLAN {ident} LEVELS {label}")
        g.drawString(x+4,Y-20,"X MM 3200 5200")
        if ident=="B" and defect=="white_caption":
            g.setFillColorRGB(1,1,1)
        g.drawString(x+4,Y-(20 if ident=="B" and defect=="label_overlap" else 30),
                     "Y MM 2700 "+("4301" if ident=="B" and defect=="bad_print" else "4300"))
        g.setFillColorRGB(0,0,0)
        for v in map(float,t["grid_pt"]["x"]):
            g.line(v,y,v,Y)
        for j,v in enumerate(map(float,t["grid_pt"]["y"])):
            if ident=="C" and j==1 and defect=="missing_grid":
                continue
            g.line(x,v,X,v)
    a,b,c,d = map(float,manifest["void"]["box_pt"])
    g.rect(a,b,c-a,d-b,stroke=1,fill=0)
    g.setFont("Helvetica",4)
    g.drawString(a+1,b+3,"VOID "+("L1" if defect=="wrong_void" else "L2"))
    if defect=="extra":
        g.line(2,3,4,3)
    if defect=="fill":
        g.rect(80,95,18,9,stroke=0,fill=1)
    if defect=="rotate":
        g.setPageRotation(90)
    g.showPage()
    g.save()
    raw = output.getvalue()
    manifest["pdf_sha256"] = sha256(raw).hexdigest()
    return raw, manifest


class MultiLevelVectorReview(unittest.TestCase):
    def test_exact_printed_source_and_explicit_level_inputs(self):
        raw, manifest = fixture()
        evidence = review_vector_stack(raw, manifest)
        self.assertEqual(evidence["pdf_sha256"], sha256(raw).hexdigest())
        self.assertEqual(evidence["void"], {"level": "L2", "box_mm": ["1300", "1100", "3100", "2300"]})
        self.assertEqual(evidence["grid_mm"], manifest["grid_mm"])
        self.assertEqual(evidence["footprint_mm"], ["0", "0", "8400", "7000"])
        self.assertEqual(evidence["levels"], manifest["levels"])
        self.assertEqual(evidence["panels"]["C"],
                         {"levels": ["L3", "L4", "L5"], "mm_per_pdf_point": "100"})
        self.assertFalse(evidence["can_generate_geometry"])
        self.assertEqual(evidence["authority"]["vertical"], "explicit_reviewed_input_not_source_extracted")

    def test_redigested_and_visibly_wrong_input(self):
        for defect in ("duplicate_caption","white_caption","bad_print","missing_grid",
                       "wrong_void","extra","fill","rotate","no_slab","bad_slab","label_overlap"):
            with self.subTest(defect=defect), self.assertRaises(ReviewDiscrepancy):
                review_vector_stack(*fixture(defect))

    def test_same_pdf_must_match_bound_panels_and_heights(self):
        raw, manifest = fixture()
        cases = []
        changed = deepcopy(manifest); changed["levels"][1]["elevation_mm"] = "100"; cases.append(changed)
        changed = deepcopy(manifest); changed["levels"][2]["template"] = "B"; cases.append(changed)
        changed = deepcopy(manifest); changed["templates"]["A"], changed["templates"]["B"] = changed["templates"]["B"], changed["templates"]["A"]
        changed["void"]["box_pt"] = ["23","23","41","35"]; cases.append(changed)
        changed = deepcopy(manifest); changed["templates"]["A"]["dimensions_mm"]["x"][0] = "3201"; cases.append(changed)
        changed = deepcopy(manifest); changed["templates"]["A"]["grid_pt"]["x"][1] = "43"; cases.append(changed)
        changed = deepcopy(manifest); changed["void"]["box_pt"][0] = "118"; cases.append(changed)
        for index, invalid in enumerate(cases):
            with self.subTest(case=index), self.assertRaises(ReviewDiscrepancy):
                review_vector_stack(raw, invalid)
        with self.assertRaises(ReviewDiscrepancy):
            review_vector_stack(raw+b"\n", manifest)

    def test_cli_never_writes_or_accepts_duplicate_fields(self):
        raw, manifest = fixture()
        cli = Path(__file__).resolve().parents[1]/"tools"/"review_vector_stack.py"
        with tempfile.TemporaryDirectory() as temp:
            store = Path(temp)
            pdf, review = store/"source.pdf", store/"review.json"
            pdf.write_bytes(raw); review.write_text(json.dumps(manifest))
            snapshot = lambda: {p.name: p.read_bytes() for p in store.iterdir()}
            def invoke():
                return subprocess.run([sys.executable, "-B",str(cli), str(pdf), str(review)],
                                      cwd=store,capture_output=True,text=True,timeout=20)
            before = snapshot()
            result = invoke()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), review_vector_stack(raw,manifest))
            self.assertEqual(snapshot(), before)
            review.write_text('{"page":1,'+review.read_text()[1:])
            before = snapshot()
            result = invoke()
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
            self.assertIn("Duplicate JSON",result.stderr)
            self.assertEqual(snapshot(),before)
