"""Signed untagged DXF shell review against independently drawn and measured solids."""
import base64
import hashlib
import unittest

import ezdxf
from OCP.BRepCheck import BRepCheck_Analyzer
from test_dxf import read_step
import test_dxf_inspection as inspection
import test_ifc as native
import test_project_chat as workflow


def fixture(variant=""):
    """Reverse winding and negative world origin, untagged R2013 inch model space."""
    doc=ezdxf.new("R2013")
    doc.units=1
    p=doc.modelspace()
    for key in ("Measured outer","Measured inner","Alternate inner","Reference lines"):
        doc.layers.new(key)
    def rect(a,b,A,B,name):
        p.add_lwpolyline([(a,b),(a,B),(A,B),(A,b)],close=True,dxfattribs={"layer":name})
    if variant=="diagonal":
        p.add_lwpolyline([(-20,-10),(370,230),(-20,230),(370,-10)],close=True,
                         dxfattribs={"layer":"Measured inner"})
    else:
        xmin={"touch":-25,"protrudes":-26}.get(variant,-20)
        rect(xmin,-10,369 if variant=="unequal" else 370,230,"Measured inner")
    rect(-25,-15,375,235,"Measured outer")
    rect(-15,-5,365,225,"Alternate inner")
    p.add_arc((0,0),2,315,45,dxfattribs={"layer":"Reference lines"})
    # The chooser never closes a visually similar open rectangle.
    p.add_lwpolyline([(450,10),(470,10),(470,30),(450,30)],
                     dxfattribs={"layer":"Reference lines"})
    if variant=="duplicate":
        rect(-25,-15,375,235,"Reference lines")
    raw=inspection.encode(doc)
    if variant=="precise":
        assert b"-25.0\n" in raw
        raw=raw.replace(b"-25.0\n",b"-25.0000000000000000000000000001\n")
    return raw


def body(raw=None,**kwargs):
    return {"dxf_base64":base64.b64encode(fixture() if raw is None else raw).decode(),
            "outer_index":2,"inner_index":1,"wall_height_mm":3025,"slab_thickness_mm":195,**kwargs}


class DxfShellReview(unittest.TestCase):
    setUp=workflow.ProjectChatWorkflow.setUp
    launch=workflow.ProjectChatWorkflow.launch
    stop=staticmethod(workflow.ProjectChatWorkflow.stop)
    request=workflow.ProjectChatWorkflow.request
    call=workflow.ProjectChatWorkflow.call
    snapshot=workflow.ProjectChatWorkflow.snapshot
    reject=workflow.ProjectChatWorkflow.reject
    inspect=inspection.DxfDrawingInspection.inspect

    def test_explicit_shell_native_step_proven_equal_and_interior_remains_editable(self):
        self.launch()
        raw=fixture()
        opts=self.inspect(raw)
        self.assertEqual([v["index"] for v in opts["whole_mm_rectangles"]],[1,2,3])
        before=self.snapshot()
        choices=body(raw)
        report=self.call("/api/dxf-shell/preview",choices)
        self.assertEqual(report["kind"],"dxf_shell_review")
        self.assertFalse(report["committed"])
        self.assertEqual(report["policy"],{"exterior_locked":True})
        selected=report["selection"]
        self.assertEqual((selected["insunits_code"],selected["source_length_unit"],selected["dxf_version"]),(1,"in","R2013"))
        self.assertEqual(selected["outer"]["bounds_mm"],[-635,-381,9525,5969])
        self.assertEqual(selected["inner"]["bounds_mm"],[-508,-254,9398,5842])
        expected={"length":10160,"depth":6350,"thickness":127,"height":3025,"slab":195,"openings":[]}
        self.assertEqual(report["model"],expected)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.call("/api/projects")["projects"],[])
        confirm={**choices,"review_token":report["review_token"]}
        project=self.call("/api/projects/from-dxf-shell-review",confirm)
        self.assertEqual((project["revision"],project["model"]),(1,expected))
        self.assertTrue(project["policy"]["exterior_locked"])
        self.assertEqual(project["source"],{"kind":"dxf","sha256":hashlib.sha256(raw).hexdigest(),"dxf_shell_review":selected})
        route="/api/projects/"+project["id"]
        saved_dir=self.store/project["id"]
        files={str(p.relative_to(saved_dir)):p for p in saved_dir.rglob("*") if p.is_file()}
        self.assertEqual(set(files),{"current","revision-1/revision.json","revision-1/model.step",
                                     "revision-1/mesh.json","revision-1/model.glb","revision-1/sheets.pdf"})
        manifest=files["revision-1/revision.json"].read_bytes()
        self.assertNotIn(choices["dxf_base64"].encode(),manifest)
        self.assertNotIn(report["review_token"].encode(),manifest)
        self.assertFalse(any(f.read_bytes()==raw for f in files.values()))
        step=self.call(route+"/export/step")
        found=read_step(step,self.folder)
        boxes=((0,0,-195,10160,6350,0),(0,0,0,10160,127,3025),
               (0,6223,0,10160,6350,3025),(0,127,0,127,6223,3025),
               (10033,127,0,10160,6223,3025))
        self.assertEqual(len(found),len(boxes))
        for bounds in boxes:
            expected_solid=native.box(*bounds)
            match,=[shape for shape in found if all(abs(a-b)<1e-5 for a,b in zip(native.bounds(shape),bounds))]
            self.assertTrue(BRepCheck_Analyzer(match,True).IsValid())
            self.assertAlmostEqual(native.common_volume(match,expected_solid),native.volume(match),delta=1.)
            self.assertAlmostEqual(native.volume(expected_solid),native.volume(match),delta=1.)
        after=self.snapshot()
        repeat=self.call("/api/projects/from-dxf-shell-review",confirm)
        self.assertEqual((repeat["id"],repeat["revision"]),(project["id"],1))
        self.assertEqual(self.snapshot(),after)
        new=self.call(route+"/partitions",{"revision":1,"partition":{"id":"P07","axis":"x",
            "start":1400,"end":4800,"centerline":1900,"thickness":110,"height":2400}})
        self.assertEqual(new["revision"],2)
        self.assertTrue(new["policy"]["exterior_locked"])
        self.assertEqual(new["checks"]["solids"],6)
        self.assertEqual(self.call(route)["source"],project["source"])
        self.assertEqual(self.call(route+"/export/step?revision=1"),step)
        after=self.snapshot()
        self.assertEqual(self.call("/api/projects/from-dxf-shell-review",confirm)["revision"],2)
        self.assertEqual(len(self.call("/api/projects")["projects"]),1)
        self.assertEqual(self.snapshot(),after)

    def test_stale_proof_changes_and_invalid_topology_are_write_free(self):
        server=self.launch()
        before=self.snapshot()
        choices=body()
        report=self.call("/api/dxf-shell/preview",choices)
        token=report["review_token"]
        confirm={**choices,"review_token":token}
        # A normally ignored DXF comment keeps all numerical geometry identical.
        order=b"999\nchanged but non-geometric byte sequence\n"
        raw=order+base64.b64decode(choices["dxf_base64"])
        self.assertEqual(self.inspect(raw)["whole_mm_rectangles"],self.inspect(base64.b64decode(choices["dxf_base64"]))["whole_mm_rectangles"])
        mismatches=(
            {**confirm,"dxf_base64":base64.b64encode(raw).decode()},
            {**confirm,"wall_height_mm":3026},
            {**confirm,"slab_thickness_mm":194},
            {**confirm,"inner_index":3},
            {**confirm,"review_token":token[:-1]+("0" if token[-1]!="0" else "1")},
            {**confirm,"review_token":"0"*32+"."+token.split(".")[1]},
            choices,
        )
        for draft in mismatches:
            self.reject("/api/projects/from-dxf-shell-review",draft,422)
        for draft in (body(fixture("unequal")),body(fixture("touch")),body(fixture("protrudes")),
                      body(fixture("diagonal")),body(fixture("duplicate")),
                      body(fixture("precise")),body(outer_index=1,inner_index=2),body(outer_index=1,inner_index=1),
                      body(outer_index=5),body(outer_index=True),body(wall_height_mm=3025.0),
                      body(slab_thickness_mm=0),body(dxf_base64="not validated base64")):
            self.reject("/api/dxf-shell/preview",draft,422)
        self.assertNotIn(2,[v["index"] for v in self.inspect(fixture("precise"))["whole_mm_rectangles"]])
        self.assertEqual(self.snapshot(),before)
        self.stop(server)
        self.launch()
        self.reject("/api/projects/from-dxf-shell-review",confirm,422)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.call("/api/projects")["projects"],[])
