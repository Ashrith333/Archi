"""Executable STEP cut checks with independent native occupancy and geometry expectations."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import cadquery as cq
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT

from multi_level_vector_wall_cut_step import export_wall_cut_step, _verify
from test_multi_level_vector_opening_evidence import example
from test_multi_level_vector_wall_step import BOXES, inputs as wall_inputs


def digest(obj):
    return sha256(json.dumps(obj,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def inputs(vertical=False):
    raw, manifest=example(vertical=vertical)
    _,_,walls=wall_inputs()
    walls["wall_manifest_sha256"]=digest(manifest["wall_review"])
    opening={"profile":"reviewed-wall-opening-height-authority-v1",
             "opening_manifest_sha256":digest(manifest), "wall_height_authority_sha256":digest(walls),
             "sill_offset_mm":"600","header_offset_mm":"2100"}
    return raw,manifest,walls,opening


def independent_read(path,vertical=False):
    shape=cq.importers.importStep(str(path)).val()
    solids=sorted(shape.Solids(),key=lambda b:b.BoundingBox().zmin)
    assert len(solids)==5
    expected=list(BOXES)
    if vertical:
        expected[1]=(2000,2400,3000,2300,5000,5650)
    for i,(solid,row) in enumerate(zip(solids,expected)):
        bb=solid.BoundingBox()
        got=(bb.xmin,bb.ymin,bb.zmin,bb.xmax,bb.ymax,bb.zmax)
        assert max(abs(a-b) for a,b in zip(got,row))<1e-5
        assert solid.isValid() and len(solid.Shells())==1 and solid.Shells()[0].wrapped.Closed()
        x,y,z,X,Y,Z=row
        want=(X-x)*(Y-y)*(Z-z)-(427500000 if i==1 else 0)
        assert abs(solid.Volume()-want)<.05
        assert len(solid.Faces())==(10 if i==1 else 6)
        if i==1:
            samples=( ((2010,3500,4200),False),((2290,3500,4200),False),
                      ((2200,3000,4200),True),((2200,4500,4200),True),
                      ((2200,3500,3400),True),((2200,3500,5400),True) ) if vertical else (
                      ((3100,2410,4200),False),((3100,2690,4200),False),
                      ((2300,2550,4200),True),((4000,2550,4200),True),
                      ((3100,2550,3400),True),((3100,2550,5400),True) )
            for point,inside in samples:
                got=BRepClass3d_SolidClassifier(solid.wrapped,gp_Pnt(*point),1e-5).State()
                assert got==(TopAbs_IN if inside else TopAbs_OUT)


class ReviewedWallCutStep(unittest.TestCase):
    def test_both_axes_reopen_exact_l2_through_cut_and_intact_other_walls(self):
        with TemporaryDirectory() as work:
            for vertical in (False,True):
                with self.subTest(vertical=vertical):
                    path=Path(work)/f"{vertical}.step"
                    result=export_wall_cut_step(*inputs(vertical),path)
                    independent_read(path,vertical)
                    self.assertEqual(result["step_sha256"],sha256(path.read_bytes()).hexdigest())
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
                    self.assertEqual(result["opening"]["level"],"L2")
                    self.assertEqual(result["opening"]["bounds_mm"],list(map(str,
                        (2000,3200,3600,2300,4150,5100) if vertical else (2800,2400,3600,3750,2700,5100))))
                    self.assertEqual([int(w["volume_mm3"]) for w in result["walls"]],
                         [1931200000,1639500000,2688000000,2649600000,2592000000])

    def test_invalid_or_missing_vertical_offsets_refuse_without_artifact(self):
        raw,manifest,walls,opening=inputs()
        with TemporaryDirectory() as work:
            p=Path(work)/"refused.step"
            for key,value in (("sill_offset_mm","0"),("sill_offset_mm","-1"),
                    ("sill_offset_mm",600),("sill_offset_mm","NaN"),("sill_offset_mm",None),
                    ("header_offset_mm","600"),("header_offset_mm","600.001"),
                    ("header_offset_mm","2649.999999"),("header_offset_mm","2651"),("header_offset_mm",None),
                    ("door_type","door")):
                with self.subTest(key=key,value=value):
                    bad=dict(opening)
                    if value is None: del bad[key]
                    else: bad[key]=value
                    with self.assertRaises(ValueError):
                        export_wall_cut_step(raw,manifest,walls,bad,p)
                    self.assertEqual(list(Path(work).iterdir()),[])

    def test_bound_authorities_and_original_jambs_cannot_be_swapped(self):
        raw,manifest,walls,opening=inputs()
        with TemporaryDirectory() as work:
            p=Path(work)/"unused.step"
            changed_walls=deepcopy(walls)
            changed_walls["height_mm_by_level"]["L5"]="2699"
            moved=deepcopy(manifest);moved["opening"]["offset_mm"]="801"
            y_pdf,y_manifest,y_walls,_=inputs(True)
            # Even rebinding the digest does not stand in for printed jamb evidence.
            rebound=dict(opening,opening_manifest_sha256=digest(moved))
            for args,msg in (
                    ((raw+b"\n",manifest,walls,opening),"digest"),
                    ((raw,manifest,changed_walls,opening),"input digests"),
                    ((y_pdf,y_manifest,y_walls,opening),"input digests"),
                    ((raw,moved,walls,rebound),"jamb|caption")):
                with self.subTest(msg=msg),self.assertRaisesRegex(ValueError,msg):
                    export_wall_cut_step(*args,p)
            self.assertEqual(list(Path(work).iterdir()),[])

    def test_same_volume_but_shifted_native_cut_is_rejected(self):
        with TemporaryDirectory() as work:
            p=Path(work)/"wrong.step"
            shapes=[]
            for i,(x,y,z,X,Y,Z) in enumerate(BOXES):
                b=cq.Solid.makeBox(X-x,Y-y,Z-z,cq.Vector(x,y,z))
                if i==1:  # identical removed volume and bounds, wrong vertical placement
                    b=b.cut(cq.Solid.makeBox(950,302,1500,cq.Vector(2800,2399,3620)))
                shapes.append(b.Solids()[0])
            cq.Compound.makeCompound(shapes).exportStep(str(p))
            with self.assertRaisesRegex(ValueError,"vertices differ|classification|expected wall zones|solid material"):
                _verify(p,list(zip(("L1","L2","L3","L4","L5"),BOXES)),"L2","X",(2800,2400,3600,3750,2700,5100))

    def test_cli_confirmation_duplicate_authority_and_no_overwrite(self):
        tool=Path(__file__).resolve().parents[1]/"archi"/"multi_level_vector_wall_cut_step.py"
        with TemporaryDirectory() as work:
            q=Path(work); raw,manifest,walls,opening=inputs()
            pdf,m,w,o,p=[q/n for n in ("source.pdf","opening.json","walls.json","opening-heights.json","cut.step")]
            pdf.write_bytes(raw)
            for dest, value in ((m,manifest),(w,walls),(o,opening)): dest.write_text(json.dumps(value))
            def call(*flags):
                return subprocess.run((sys.executable,"-B",str(tool),str(pdf),str(m),str(w),str(o),str(p),*flags),
                    capture_output=True,text=True,timeout=30)
            flag="--confirm-reviewed-wall-cut-export"
            self.assertEqual(call().returncode,2)
            o.write_text('{"profile":"bad",'+json.dumps(opening)[1:])
            refused=call(flag)
            self.assertEqual((refused.returncode,refused.stdout),(2,""))
            self.assertIn("Duplicate",refused.stderr)
            self.assertEqual(len(list(q.iterdir())),4)
            o.write_text(json.dumps(opening))
            p.symlink_to(q/"nowhere.step")
            self.assertIn("already exists",call(flag).stderr)
            p.unlink()
            ok=call(flag)
            self.assertEqual(ok.returncode,0,ok.stderr)
            independent_read(p)
            before=p.read_bytes()
            self.assertIn("already exists",call(flag).stderr)
            self.assertEqual(p.read_bytes(),before)
            self.assertEqual(len(list(q.iterdir())),5)


if __name__=="__main__":
    q=Path(sys.argv[1]);q.mkdir(mode=0o700)
    raw,manifest,walls,opening=inputs()
    (q/"drawing.pdf").write_bytes(raw)
    for name,obj in (("opening.json",manifest),("wall-heights.json",walls),("opening-heights.json",opening)):
        (q/name).write_text(json.dumps(obj,indent=2)+"\n")
