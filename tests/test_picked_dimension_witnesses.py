from copy import deepcopy
from hashlib import sha256
import io
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import fitz
from reportlab.pdfgen.canvas import Canvas
from dimension_witnesses import FIELDS, compare
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from review_picked_dimension_witnesses import review
import json


def fixture(*,duplicate=False,wrong_label=False,shift=False):
    stream=io.BytesIO()
    c=Canvas(stream,pagesize=(500,600),invariant=1,pageCompression=0)
    marks=[
        (35,520,237.25,520, "10000"),
        (35,360,35,540,"9000"),
        (45,250,205,250,"8000"),
        (40,75,40,195,"6000"),
    ]
    picks={}
    for i,(key,(x,y,X,Y,mm)) in enumerate(zip(FIELDS,marks)):
        c.line(x,y,X+(.125 if i==0 and shift else 0),Y)
        if i==0 and duplicate:
            c.line(x,y,X,Y)
        label_y=90+88*i
        c.setFont("Helvetica",8)
        tag=key.replace("_"," ").upper()
        c.drawString(270,label_y,f"{tag} {'FT' if i==0 and wrong_label else 'MM'} {mm}")
        picks[key]={"line_endpoints_pt":[str(v) for v in (x,y,X,Y)],
                    "caption_crop_pt":["265",str(label_y-5),"410",str(label_y+12)]}
    c.showPage();c.save()
    pdf=stream.getvalue()
    return pdf,{"profile":"explicit-axis-picks-v1","pdf_sha256":sha256(pdf).hexdigest(),
                "page_box_pt":["0","0","500","600"],"picks":picks}


class PickedWitnessTests(unittest.TestCase):
    def test_exact_quarter_point_and_printed_value_feed_comparator(self):
        pdf,spec=fixture()
        r=review(pdf,spec)
        self.assertEqual(r["pdf_sha256"],spec["pdf_sha256"])
        self.assertEqual(r["spans_pt_mm"]["site_x"],["202.25","10000"])
        self.assertEqual(r["pairing"],"reviewer_declared_not_inferred")
        self.assertEqual(r["authority"],"unresolved")
        self.assertEqual(r["reviewer_picks"],spec["picks"])
        self.assertFalse(r["can_construct_model"])
        raw=json.dumps(dict(profile="archi-witness-v1",plot_unit="pt",written_unit="mm",
                            panels={"A1":r["spans_pt_mm"]})).encode()
        nominal=compare(raw,sha256(raw).hexdigest())
        self.assertEqual(nominal["panels"]["A1"]["anchors"]["building_x"]["plot_minus_written_mm_exact"]["site_x"],"225/2")
        self.assertFalse(nominal["can_construct_model"])

    def test_duplicate_missing_and_unit_mismatch_refuse(self):
        for bad in ({"duplicate":True},{"wrong_label":True},{"shift":True}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                review(*fixture(**bad))

    def test_stale_digest_and_invented_scale_refuse(self):
        pdf,spec=fixture()
        with self.assertRaises(ValueError): review(pdf,{**spec,"pdf_sha256":"0"*64})
        with self.assertRaises(ValueError): review(pdf,{**spec,"scale_mm_per_pt":"50"})
        with fitz.open(stream=pdf,filetype="pdf") as doc:
            doc.xref_set_key(doc[0].xref,"UserUnit","2")
            altered=doc.tobytes()
        with self.assertRaisesRegex(ValueError,"point units"):
            review(altered,{**spec,"pdf_sha256":sha256(altered).hexdigest()})

    def test_diagonal_off_end_bad_axis_and_bad_caption_selection_refuse(self):
        pdf,spec=fixture()
        for key,value in (("line_endpoints_pt",["35","520","237.25","520.25"]),
                          ("line_endpoints_pt",["35","520","236","520"]),
                          ("line_endpoints_pt",["35","520","35","530"]),
                          ("caption_crop_pt",["275","85","410","102"]),
                          ("caption_crop_pt",["265","85","410","200"])):
            bad=deepcopy(spec);bad["picks"]["site_x"][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):review(pdf,bad)

    def test_cli_report_and_refusal_preserve_inputs(self):
        pdf,spec=fixture()
        script=Path(__file__).resolve().parents[1]/"tools/review_picked_dimension_witnesses.py"
        with TemporaryDirectory() as path:
            root=Path(path)
            drawing=root/"one.pdf"
            pick=root/"pick.json"
            drawing.write_bytes(pdf)
            for raw, success in ((json.dumps(spec).encode(), True),
                                 (b'{"profile":1,"profile":2}', False),
                                 (json.dumps({**spec, "pdf_sha256":"0"*64}).encode(), False)):
                with self.subTest(success=success, length=len(raw)):
                    pick.write_bytes(raw)
                    result=subprocess.run([sys.executable,"-I","-B",str(script),str(drawing),str(pick)],
                                          cwd=root,capture_output=True,timeout=10)
                    self.assertEqual(result.returncode,0 if success else 2,result.stderr)
                    if success:
                        output=json.loads(result.stdout)
                        self.assertEqual(output["spans_pt_mm"]["site_x"],["202.25","10000"])
                        self.assertEqual(output["pairing"],"reviewer_declared_not_inferred")
                        self.assertFalse(output["can_construct_model"])
                    else:
                        self.assertFalse(result.stdout)
                    self.assertEqual(drawing.read_bytes(),pdf)
                    self.assertEqual(pick.read_bytes(),raw)
                    self.assertEqual(set(root.iterdir()),{drawing,pick})
