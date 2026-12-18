from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import fitz
from reportlab.pdfgen.canvas import Canvas
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from compare_picked_dimension_pages import collect


def author(site_x_pt):
    stream=BytesIO()
    c=Canvas(stream,pagesize=(470,510),invariant=1,pageCompression=0)
    strokes={
        "site_x": ((20,490,20+site_x_pt,490), "10000"),
        "site_y": ((20,175,20,355), "9000"),
        "building_x": ((30,160,190,160), "8000"),
        "building_y": ((30,25,30,145), "6000"),
    }
    picks={}
    c.setFont("Helvetica",8)
    for i,(key,(points,mm)) in enumerate(strokes.items()):
        c.line(*points)
        line_y=75+89*i
        c.drawString(290,line_y,key.replace("_"," ").upper()+" MM "+mm)
        picks[key]={"line_endpoints_pt":list(map(str,points)),
                    "caption_crop_pt":["285",str(line_y-5),"420",str(line_y+12)]}
    c.showPage();c.save(); source=stream.getvalue()
    return source,{"profile":"explicit-axis-picks-v1","pdf_sha256":sha256(source).hexdigest(),
                   "page_box_pt":["0","0","470","510"],"picks":picks}


def inputs(*levels):
    return [p for _,(p,m) in levels], {
        "profile":"explicit-axis-picks-stack-v1","plot_unit":"pt","written_unit":"mm",
        "panels":[{"id":k,"pick_manifest":m} for k,(_,m) in levels]}


class PanelCompositionTests(unittest.TestCase):
    def test_three_pages_keep_sources_and_fraction_signs_separate(self):
        pdfs,m=inputs(("Ground",author(202.25)),("First",author(198)),("Typical",author(200)))
        f=collect(pdfs,m)
        for name,pdf,residual,consistent in zip(("Ground","First","Typical"),pdfs,("225/2","-100","0"),
                                               (False,False,True),strict=True):
            self.assertEqual(f["source_checks"][name]["pdf_sha256"],sha256(pdf).hexdigest())
            declared=next(panel["pick_manifest"] for panel in m["panels"] if panel["id"]==name)
            self.assertEqual(f["source_checks"][name]["reviewer_picks"],declared["picks"])
            self.assertNotEqual(f["derived_comparison_manifest_sha256"],sha256(pdf).hexdigest())
            outcome=f["panel_comparison"][name]
            self.assertEqual(outcome["exact_single_panel_scale_exists"],consistent)
            self.assertEqual(outcome["anchors"]["building_x"]["plot_minus_written_mm_exact"]["site_x"],residual)
        self.assertFalse(f["exact_shared_scale_exists"])
        self.assertFalse(f["can_construct_model"])
        self.assertEqual(set(f["authority"].values()),{"unresolved"})
        self.assertEqual(f["measurement_provenance"],"source_marks_checked_reviewer_pairing")

    def test_exact_single_still_not_authority(self):
        f=collect(*inputs(("A",author(200))))
        self.assertTrue(f["exact_shared_scale_exists"])
        self.assertFalse(f["can_construct_model"])

    def test_repeated_id_repeated_digest_and_forged_receipt_fail(self):
        a,b=author(200),author(202)
        with self.assertRaisesRegex(ValueError,"identifier"):
            collect(*inputs(("A",a),("a",b)))
        with self.assertRaisesRegex(ValueError,"same PDF bytes"):
            collect(*inputs(("A",a),("B",a)))
        pdfs,m=inputs(("A",a));m["panels"][0]["pick_manifest"]={"pdf_sha256":sha256(pdfs[0]).hexdigest(),"spans_pt_mm":{}}
        with self.assertRaises(ValueError):
            collect(pdfs,m)

    def test_wrong_units_moved_sources_four_panels_and_noncanonical_pdf_fail(self):
        a,b=author(200),author(202)
        pdfs,m=inputs(("A",a),("B",b))
        with self.assertRaisesRegex(ValueError,"units"):
            collect(pdfs,{**m,"written_unit":"ft"})
        with self.assertRaisesRegex(ValueError,"exact PDF"):
            collect(pdfs[::-1],m)
        with self.assertRaisesRegex(ValueError,"one to three"):
            collect(*inputs(("A",a),("B",b),("C",a),("D",b)))
        with fitz.open(stream=pdfs[0],filetype="pdf") as doc:
            doc.xref_set_key(doc[0].xref,"UserUnit","2")
            changed=doc.tobytes()
        bad=deepcopy(m);bad["panels"][0]["pick_manifest"]["pdf_sha256"]=sha256(changed).hexdigest()
        with self.assertRaisesRegex(ValueError,"point units"):
            collect([changed,pdfs[1]],bad)

    def test_cli_refuses_reordered_pages_without_touching_inputs(self):
        pdfs,manifest=inputs(("A",author(202.25)),("B",author(198)))
        script=Path(__file__).resolve().parents[1]/"tools/compare_picked_dimension_pages.py"
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            file_a,file_b,json_path=(root/name for name in ("a.pdf","b.pdf","picks.json"))
            for p,raw in zip((file_a,file_b,json_path),(*pdfs,json.dumps(manifest).encode()),strict=True):
                p.write_bytes(raw)
            before={p.name:p.read_bytes() for p in root.iterdir()}
            for files,expected in (((file_a,file_b),0),((file_b,file_a),2)):
                with self.subTest(expected=expected):
                    r=subprocess.run([sys.executable,"-I","-B",str(script),str(json_path),
                                      "--pdf",str(files[0]),"--pdf",str(files[1])],
                                     cwd=tmp,capture_output=True,timeout=10)
                    self.assertEqual(r.returncode,expected,r.stderr)
                    if expected==0:
                        result=json.loads(r.stdout)
                        self.assertEqual(list(result["source_checks"]),["A","B"])
                        self.assertFalse(result["can_construct_model"])
                    else:
                        self.assertFalse(r.stdout)
                    self.assertEqual({p.name:p.read_bytes() for p in root.iterdir()},before)
