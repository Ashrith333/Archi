"""Separate vertical authority and exact readback tests for reviewed wall boxes."""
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
from multi_level_vector_wall_step import export_wall_step, _read_step
from test_multi_level_vector_wall_evidence import wall_fixture

BOXES = (
    (1000, 1200, 0, 4400, 1400, 2840),
    (2000, 2400, 3000, 4600, 2700, 5650),
    (6600, 1000, 6000, 6900, 4200, 8800),
    (6600, 1000, 9000, 6900, 4200, 11760),
    (6600, 1000, 12000, 6900, 4200, 14700),
)


def inputs():
    raw, manifest = wall_fixture()
    authority = {"profile":"reviewed-wall-height-authority-v1",
                 "wall_manifest_sha256":sha256(json.dumps(manifest, sort_keys=True, separators=(",",":")).encode()).hexdigest(),
                 "height_mm_by_level":dict(zip(("L1","L2","L3","L4","L5"), ("2840","2650","2800","2760","2700"))),
                 "top_floor_ceiling_elevation_mm":"14720"}
    return raw, manifest, authority


def independent_read(path):
    shape = cq.importers.importStep(str(path)).val()
    rows = sorted(shape.Solids(), key=lambda b:b.BoundingBox().zmin)
    assert len(rows) == 5
    for solid, expect in zip(rows, BOXES):
        box = solid.BoundingBox()
        got = (box.xmin,box.ymin,box.zmin,box.xmax,box.ymax,box.zmax)
        assert solid.isValid() and solid.Shells()[0].wrapped.Closed()
        assert max(abs(a-b) for a,b in zip(got,expect)) < 1e-5
        x,y,z,X,Y,Z = expect
        assert abs(solid.Volume()-(X-x)*(Y-y)*(Z-z)) < .05


class ReviewedWallStep(unittest.TestCase):
    def test_positive_native_reopen_against_independent_boxes(self):
        raw, manifest, authority = inputs()
        with TemporaryDirectory() as work:
            path=Path(work)/"walls.step"
            result=export_wall_step(raw, manifest, authority, path)
            self.assertEqual(result["step_sha256"],sha256(path.read_bytes()).hexdigest())
            self.assertEqual(result["height_source"],"separate_reviewed_input_not_source_extracted")
            self.assertEqual(result["units"],"mm")
            self.assertEqual([tuple(map(int,row["bounds_mm"])) for row in result["walls"]],list(BOXES))
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
            independent_read(path)

    def test_separate_authority_refuses_missing_invalid_or_crossing_heights(self):
        raw, manifest, authority = inputs()
        with TemporaryDirectory() as work:
            path=Path(work)/"walls.step"
            for key, value, msg in (
                ("L1","2840.000001","vertical limit"),("L4","2841","vertical limit"),
                ("L5","2720.000001","vertical limit"),("L3","0","export range"),
                ("L3","NaN","decimal"),("L3",2800,"decimal"),("L2",None,"explicit height"),
                ("ceiling","14700.0",None),("ceiling","14699.99","vertical limit"),
                ("ceiling",None,"separate reviewed"),
            ):
                with self.subTest(key=key,value=value):
                    changed=deepcopy(authority)
                    d,k = ((changed,"top_floor_ceiling_elevation_mm") if key=="ceiling"
                           else (changed["height_mm_by_level"],key))
                    if value is None:
                        del d[k]
                    else:
                        d[k]=value
                    if msg is None:
                        export_wall_step(raw, manifest, changed, path)
                        path.unlink()
                    else:
                        with self.assertRaisesRegex(ValueError,msg):
                            export_wall_step(raw, manifest, changed, path)
                    self.assertEqual(list(Path(work).iterdir()),[])

    def test_stale_pdf_and_changed_but_valid_vertical_manifest_refused(self):
        raw, manifest, authority = inputs()
        altered=deepcopy(manifest)
        altered["stack"]["levels"][3]["slab_thickness_mm"]="155"
        with TemporaryDirectory() as work:
            dest=Path(work)/"out.step"
            with self.assertRaisesRegex(ValueError,"digest"):
                export_wall_step(raw+b"\n",manifest,authority,dest)
            with self.assertRaisesRegex(ValueError,"canonical wall manifest digest"):
                export_wall_step(raw,altered,authority,dest)
            self.assertEqual(list(Path(work).iterdir()),[])

    def test_native_readback_rejects_same_volume_wrong_location(self):
        shapes=[]
        for i,(x,y,z,X,Y,Z) in enumerate(BOXES):
            shapes.append(cq.Solid.makeBox(X-x,Y-y,Z-z,cq.Vector(x+(1 if i==0 else 0),y,z)))
        with TemporaryDirectory() as work:
            p=Path(work)/"wrong.step"
            cq.Compound.makeCompound(shapes).exportStep(str(p))
            with self.assertRaisesRegex(ValueError,"bounds differ"):
                _read_step(p,list(zip(("L1","L2","L3","L4","L5"),BOXES)))

    def test_cli_confirmation_and_duplicate_authority_do_not_write_and_no_overwrite(self):
        raw, manifest, authority=inputs()
        tool=Path(__file__).resolve().parents[1]/"archi"/"multi_level_vector_wall_step.py"
        with TemporaryDirectory() as work:
            q=Path(work)
            pdf,ground,heights,out=[q/n for n in ("source.pdf","wall.json","heights.json","new.step")]
            def run(*extra):
                return subprocess.run([sys.executable,"-B",str(tool),str(pdf),str(ground),
                                       str(heights),str(out),*extra],capture_output=True,text=True,timeout=30)
            pdf.write_bytes(raw)
            ground.write_text(json.dumps(manifest))
            heights.write_text('{"profile":"x",'+json.dumps(authority)[1:])
            self.assertEqual(run().returncode,2)
            flag="--confirm-reviewed-wall-export"
            self.assertIn("Duplicate",run(flag).stderr)
            self.assertFalse(out.exists())
            self.assertEqual(len(list(q.iterdir())),3)
            heights.write_text(json.dumps(authority))
            out.symlink_to(q/"missing.step")
            self.assertIn("already exists",run(flag).stderr)
            self.assertTrue(out.is_symlink())
            out.unlink()
            got=run(flag)
            self.assertEqual(got.returncode,0,got.stderr)
            independent_read(out)
            old=out.read_bytes()
            self.assertIn("already exists",run(flag).stderr)
            self.assertEqual(out.read_bytes(),old)
            self.assertEqual(len(list(q.iterdir())),4)


if __name__=="__main__":
    q=Path(sys.argv[1]); q.mkdir(mode=0o700)
    raw, manifest, authority=inputs()
    (q/"drawing.pdf").write_bytes(raw)
    (q/"wall.json").write_text(json.dumps(manifest,indent=2)+"\n")
    (q/"heights.json").write_text(json.dumps(authority,indent=2)+"\n")
