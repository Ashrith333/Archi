"""Exercise native Rhino 7 inventory and section through the public CLI."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import UUID

try:
    import rhino3dm as r
except ImportError:
    r = None

CLI = Path(__file__).resolve().parents[1] / "tools" / "review_rhino_faces.py"


@unittest.skipIf(r is None, "Rhino dependency not installed")
class RhinoFaceReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "plate.3dm"
        self.doc = r.File3dm()
        self.doc.Settings.ModelUnitSystem = r.UnitSystem.Millimeters

    def box(self, x0, y0, x1, y1, top):
        return r.Brep.CreateFromBox(r.BoundingBox(
            r.Point3d(x0, y0, top-100), r.Point3d(x1, y1, top)))

    def add(self, geo):
        attrs = r.ObjectAttributes()
        attrs.Name = "untrusted imported CAD name"
        return str(self.doc.Objects.AddBrep(geo, attrs))

    def write(self):
        self.assertTrue(self.doc.Write(str(self.path), 7))
        self.digest = sha256(self.path.read_bytes()).hexdigest()

    def call(self, mode, *args, digest=None):
        before = self.path.read_bytes()
        files = sorted(self.path.parent.iterdir())
        call = subprocess.run([sys.executable, "-B", str(CLI), mode, str(self.path),
                               "--sha256", digest if digest is not None else self.digest, *args],
                              capture_output=True, text=True, timeout=12)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(sorted(self.path.parent.iterdir()), files)
        return call

    def accepted(self, call):
        self.assertEqual(call.returncode, 0, call.stderr)
        self.assertEqual(call.stderr, "")
        result = json.loads(call.stdout)
        self.assertEqual(result["source_sha256"], self.digest)
        return result

    def refused(self, call, reason):
        self.assertEqual(call.returncode, 2, call.stderr)
        self.assertEqual(call.stdout, "")
        self.assertIn(reason, call.stderr)

    def pick_level(self, review, level):
        chosen, = [face for face in review["faces"]
                   if face.get("elevation_range_mm") == [level,level]]
        return chosen["selector"]

    def test_no_guess_rotated_plate_inventory_and_section(self):
        g = self.box(0,0,100,50,3000)
        xf = r.Transform.Identity
        xf.M00,xf.M01,xf.M10,xf.M11 = .6,-.8,.8,.6
        self.assertTrue(g.Transform(xf))
        obj = self.add(g)
        unrequested = self.add(self.box(-50,0,80,100,3250))
        self.write()
        self.assertEqual(r.File3dm.Read(str(self.path)).ArchiveVersion,70)
        call = self.call("inventory", "--object", obj)
        inventory = self.accepted(call)
        self.assertNotIn("untrusted imported CAD name", call.stdout)
        self.assertNotIn(unrequested, call.stdout)
        self.assertIsNone(inventory["selected_face"])
        review, = inventory["requested_objects"]
        self.assertEqual([f["status"] for f in review["faces"]].count("unsupported"),4)
        chosen = self.pick_level(review,3000)
        section = self.accepted(self.call("section","--face",chosen,"--y","55",
                                         "--start","-50","--end","60","--level","3000"))
        self.assertEqual([(v["kind"],v["x_mm"]) for v in section["intervals"]], [
            ("missing", ["-50","-85/4"]), ("level", ["-85/4","165/4"]),
            ("missing", ["165/4","60"])])
        self.assertEqual(section["intervals"][1]["evidence_ids"], [chosen])
        self.assertEqual(section["section_level_jumps"], [])

    def test_two_reviewed_plate_faces_report_25_mm_step(self):
        a = self.add(self.box(0,0,40,130,3000))
        b = self.add(self.box(40,0,100,130,2975))
        self.write()
        results = self.accepted(self.call("inventory","--object",a,"--object",b))
        left, right = results["requested_objects"]
        p, q = self.pick_level(left,3000), self.pick_level(right,2975)
        out = self.accepted(self.call("section","--face",p,"--face",q,
                                     "--y","70","--start","0","--end","100","--level","3000"))
        self.assertEqual(out["section_level_jumps"],[{"x_mm":"40","right_minus_left_mm":"-25"}])
        self.assertEqual(out["intervals"][1]["delta_z_mm"],["-25","-25"])

    def test_exact_source_pin_required_in_both_modes(self):
        a = self.add(self.box(0,0,100,100,3000))
        self.write()
        out = self.accepted(self.call("inventory","--object",a))
        chosen = self.pick_level(out["requested_objects"][0],3000)
        with self.path.open("ab") as handle:
            handle.write(b"stale")
        self.refused(self.call("inventory","--object",a),"digest does not match")
        self.refused(self.call("section","--face",chosen,"--y","50",
                               "--start","0","--end","100","--level","3000"),"digest does not match")

    def test_perforated_cap_is_refused_not_filled_by_outer_boundary(self):
        def rect(coords):
            return r.PolylineCurve([r.Point3d(x,y,0) for x,y in coords])
        x = r.Extrusion.Create(rect([(0,0),(100,0),(100,100),(0,100),(0,0)]),3000,True)
        self.assertTrue(x.AddInnerProfile(rect([(15,20),(15,30),(35,30),(35,20),(15,20)])))
        a = self.add(x.ToBrep(True))
        self.write()
        loaded = r.File3dm.Read(str(self.path)).Objects.FindId(UUID(a)).Geometry
        cap, = [i for i,f in enumerate(loaded.Faces)
                if f.DuplicateFace(False).GetBoundingBox(True).Min.Z == 3000]
        review, = self.accepted(self.call("inventory","--object",a))["requested_objects"]
        self.assertEqual(review["faces"][cap]["status"],"unsupported")
        self.assertNotIn("selector", review["faces"][cap])
        self.refused(self.call("section","--face",f"{a}:{cap}","--y","25","--start","0",
                               "--end","100","--level","3000"),"trimmed faces or holes")

    def test_inventory_records_nonbrep_open_and_unknown_without_ranking(self):
        a = str(self.doc.Objects.AddPoint(r.Point3d(0,0,0)))
        b = self.add(self.box(0,0,100,100,3000).Faces[0].DuplicateFace(False))
        c = str(UUID(int=123))
        self.write()
        out = self.accepted(self.call("inventory","--object",a,"--object",b,"--object",c))
        self.assertEqual([i["status"] for i in out["requested_objects"]],
                         ["unsupported_not_brep","unsupported_not_valid_closed_brep","not_found"])

    def test_inch_units_refuse(self):
        self.doc.Settings.ModelUnitSystem = r.UnitSystem.Inches
        a = self.add(self.box(0,0,100,100,3000))
        self.write()
        self.refused(self.call("inventory","--object",a),"Rhino 7 file in millimetres")

    def test_out_of_range_and_duplicate_picks_refuse(self):
        a = self.add(self.box(0,0,100,100,3000))
        self.write()
        args=("--y","50","--start","0","--end","100","--level","3000")
        self.refused(self.call("section","--face",f"{a}:999",*args),"face index not in")
        self.refused(self.call("section","--face",f"{a}:0","--face",f"{a}:0",*args),"distinct face")
        self.refused(self.call("inventory","--object",a,"--object",a),"distinct object")
