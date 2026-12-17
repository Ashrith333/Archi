"""Independently authored three-panel wall evidence, not structural reconstruction."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from reportlab.pdfgen import canvas

from multi_level_vector_review import (ReviewDiscrepancy, review_vector_stack,
                                       review_vector_stack_wall_evidence)


def wall_fixture(defect=None, *, mark_opening=None, vertical_b=False):
    """Generate physical marks and separately authored expected plan dimensions."""
    panels = {
        "A": ((28, 28), 50, (16, 14, 201, 232), "L1"),
        "B": ((238, 32), 100, (225, 18, 345, 232), "L2"),
        "C": ((378, 36), 125, (365, 22, 474, 232), "L3,L4,L5"),
    }
    data = {
        "A": [1000, 1200, 3400, 200],
        "B": [2000, 2400, 2600, 300],
        "C": [6600, 1000, 300, 3200],
    }
    if vertical_b:
        data["B"] = [2000, 2400, 300, 2600]
    if defect == "outside":
        data["A"][0] = -50
    elif defect == "touch_void":
        data["B"][1] = 2900
    elif defect == "cross_void":
        data["B"][1] = 3100
    elif defect == "touch_perimeter":
        data["C"][0] = 0
    def decimal(value):
        return f"{float(value):.6f}".rstrip("0").rstrip(".")
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=(490, 250), invariant=1, pageCompression=0)
    stack = {"profile": "reviewed-vector-stack-v1", "page":1,
             "page_box_pt":["0","0","490","250"],
             "grid_mm":{"x":["0","3000","8000"], "y":["0","2250","6000"]},
             "levels":[{"id":f"L{i}", "template":"A" if i==1 else "B" if i==2 else "C",
                        "elevation_mm":str(3000*(i-1)), "slab_thickness_mm":"160"}
                        for i in range(1,6)], "templates":{}}
    walls={}
    for k, ((x,y),scale,(a,b,A,B),level) in panels.items():
        def px(p): return Fraction(x)+Fraction(p,scale)
        def py(p): return Fraction(y)+Fraction(p,scale)
        def rect(u,v,w,h,offset=0):
            pdf.rect(float(px(u))+offset,float(py(v)),float(Fraction(w,scale)),float(Fraction(h,scale)))
        pdf.rect(a,b,A-a,B-b)
        rect(0,0,8000,6000)
        xx,yy=[px(u) for u in (0,3000,8000)],[py(v) for v in (0,2250,6000)]
        for u in xx:
            pdf.line(float(u), b, float(u), B)
        for v in yy:
            pdf.line(a, float(v), A, float(v))
        pdf.setFont("Helvetica",6)
        pdf.drawString(x+4,float(py(6000))-10,"SLAB FOOTPRINT")
        pdf.drawString(a+8,B-12,f"PLAN {k} LEVELS {level}")
        pdf.drawString(a+8,B-24,"X MM 3000 5000")
        pdf.drawString(a+8,B-36,"Y MM 2250 3750")
        u,v,w,h=data[k]
        if defect!="missing_outline" or k!="B":
            offset=1 if defect=="shifted_outline" and k=="B" else 0
            rect(u,v,w,h,offset=offset)
            if defect=="duplicate_outline" and k=="A":
                rect(u,v,w,h)
        origin_label=k
        if defect=="wrong_panel" and k in "AB":
            origin_label="B" if k=="A" else "A"
        pdf.drawString(a+8,B-48,f"WALL {origin_label} ORIGIN MM {u} {v}")
        if defect!="missing_size" or k!="B":
            printed=w+50 if defect=="incorrect_size_label" and k=="B" else w
            pdf.drawString(a+8,B-60,f"WALL {k} SIZE MM {printed} {h}")
        if k=="B":
            rect(4000,3200,1800,1200)
            pdf.setFont("Helvetica",4)
            pdf.drawString(float(px(4000))+1, float(py(3200))+4,"VOID L2")
            stack["void"]={"level":"L2","box_pt":[decimal(p) for p in
                                                  (px(4000),py(3200),px(5800),py(4400))]}
        stack["templates"][k]={"crop_pt":list(map(str,(a,b,A,B))),
                                "grid_pt":{"x":list(map(decimal,xx)),"y":list(map(decimal,yy))},
                                "dimensions_mm":{"x":["3000","5000"],"y":["2250","3750"]}}
        walls[k]={"outline_pt":list(map(decimal,(px(u),py(v),px(u+w),py(v+h)))),
                  "written_origin_mm":list(map(str,(u,v))),
                  "written_size_mm":list(map(str,(w,h)))}
    if mark_opening:
        mark_opening(pdf)
    pdf.save()
    raw=output.getvalue()
    stack["pdf_sha256"]=sha256(raw).hexdigest()
    return raw, {"profile":"reviewed-vector-stack-walls-v1","stack":stack,"walls":walls}


class MultiLevelVectorWallEvidence(unittest.TestCase):
    def test_independent_calibrations_and_panel_binding(self):
        pdf,review=wall_fixture()
        got=review_vector_stack_wall_evidence(pdf,review)
        self.assertEqual(got["profile"],"reviewed-vector-stack-walls-v1")
        self.assertEqual(got["status"],"evidence_only")
        self.assertIs(got["can_generate_geometry"],False)
        self.assertEqual(got["walls"],[
            {"panel":"A","levels":["L1"],"axis":"X","outline_mm":["1000","1200","4400","1400"],
             "length_mm":"3400","thickness_mm":"200"},
            {"panel":"B","levels":["L2"],"axis":"X","outline_mm":["2000","2400","4600","2700"],
             "length_mm":"2600","thickness_mm":"300"},
            {"panel":"C","levels":["L3","L4","L5"],"axis":"Y","outline_mm":["6600","1000","6900","4200"],
             "length_mm":"3200","thickness_mm":"300"},
        ])
        self.assertEqual([v["mm_per_pdf_point"] for v in got["panels"].values()],["50","100","125"])

    def test_independently_drawn_and_printed_witnesses_are_all_required(self):
        defects=("missing_outline","shifted_outline","duplicate_outline","missing_size",
                 "incorrect_size_label","wrong_panel")
        for defect in defects:
            with self.subTest(defect=defect), self.assertRaises(ReviewDiscrepancy):
                review_vector_stack_wall_evidence(*wall_fixture(defect))

    def test_witnesses_do_not_authorize_wall_outside_footprint_or_over_void(self):
        for defect in ("outside","touch_perimeter","touch_void","cross_void"):
            with self.subTest(defect=defect), self.assertRaisesRegex(ReviewDiscrepancy,"footprint|void"):
                review_vector_stack_wall_evidence(*wall_fixture(defect))

    def test_conflicting_manifest_and_stale_pdf_are_refused(self):
        pdf,review=wall_fixture()
        changed=deepcopy(review); changed["walls"]["C"]["written_size_mm"][0]="350"
        with self.assertRaisesRegex(ReviewDiscrepancy,"printed dimensions"):
            review_vector_stack_wall_evidence(pdf,changed)
        with self.assertRaisesRegex(ReviewDiscrepancy,"digest"):
            review_vector_stack_wall_evidence(pdf+b"\n",review)

    def test_default_slab_review_cannot_silently_ignore_wall_marks(self):
        pdf,review=wall_fixture()
        with self.assertRaisesRegex(ReviewDiscrepancy,"bounded, separate evidence captions|Unexpected drawn or printed evidence"):
            review_vector_stack(pdf,review["stack"])

    def test_cli_read_only_explicit_opt_in(self):
        pdf,review=wall_fixture()
        cli=Path(__file__).resolve().parents[1]/"tools"/"review_vector_stack.py"
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            source=root/"drawing.pdf"; source.write_bytes(pdf)
            manifest=root/"manifest.json"; manifest.write_text(json.dumps(review))
            original={p.name:p.read_bytes() for p in root.iterdir()}
            def invoke(*args):
                return subprocess.run([sys.executable,"-B",str(cli),str(source),str(manifest),*args],
                                      cwd=root,capture_output=True,text=True,timeout=10)
            self.assertEqual(invoke().returncode,2)
            result=invoke("--wall-evidence")
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout),review_vector_stack_wall_evidence(pdf,review))
            self.assertEqual({p.name:p.read_bytes() for p in root.iterdir()},original)


if __name__ == "__main__":
    target = Path(sys.argv[1])
    target.mkdir(mode=0o700)
    source, manifest = wall_fixture()
    (target/"drawing.pdf").write_bytes(source)
    (target/"manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
