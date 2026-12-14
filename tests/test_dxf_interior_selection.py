"""Independent ordinary CAD drawing: shell + two measured jamb-side rectangles."""
import base64
import io
import unittest

import ezdxf

import test_project_chat as http
import test_ifc as native
from test_dxf import read_step
import test_dxf_partition_exchange as tagged


def drawing(mode="good"):
    f = ezdxf.new("R2013")
    f.units = 5  # centimetres, nonzero source translation (-2500, 1350 mm)
    p = f.modelspace()
    for layer in ("Outside Face", "Inside Face", "A-WALL-INTR", "A-ANNO-REF"):
        f.layers.new(layer)
    def rect(bounds, layer):
        a,b,c,d = bounds
        transform = lambda x,y: ((x - 2500) / 10, (y + 1350) / 10)
        p.add_lwpolyline([transform(x,y) for x,y in [(a,b),(a,d),(c,d),(c,b)]],
                         close=True,dxfattribs={"layer":layer})
    rect((0,0,8200,5800),"Outside Face")
    rect((190,190,8010,5610),"Inside Face")
    rect((1550,2540,3330,2660),"A-WALL-INTR")
    rect((4210,2540,6410,2670 if mode=="misaligned" else 2660),"A-WALL-INTR")
    rect((510,620,1110,1030),"A-ANNO-REF")
    if mode=="duplicate":
        rect((4210,2540,6410,2660),"A-WALL-INTR")
    if mode=="hidden":
        f.layers.get("A-WALL-INTR").off()
    if mode=="frozen":
        f.layers.get("A-WALL-INTR").freeze()
    if mode=="filled_gap":
        rect((3330,2540,4210,2660),"A-WALL-INTR")
    z=io.StringIO(); f.write(z)
    raw=z.getvalue().encode("ascii")
    if mode=="negative_color":
        # Tag-level synthetic input; ezdxf's programmatic color setter rejects negatives.
        groups=raw.splitlines(keepends=True)
        layer_marks=[i for i,g in enumerate(groups) if g.strip()==b"A-WALL-INTR"]
        i=layer_marks[-1]+1
        assert groups[i-2].strip()==b"8"
        groups[i:i]=[b" 62\n",b"-2\n"]
        raw=b"".join(groups)
    return raw


class DxfInteriorSelection(unittest.TestCase):
    setUp = http.ProjectChatWorkflow.setUp
    launch = http.ProjectChatWorkflow.launch
    stop = staticmethod(http.ProjectChatWorkflow.stop)
    request = http.ProjectChatWorkflow.request
    call = http.ProjectChatWorkflow.call
    reject = http.ProjectChatWorkflow.reject
    snapshot = http.ProjectChatWorkflow.snapshot
    upload = tagged.DxfPartitionExchangeQA.upload
    req = tagged.DxfPartitionExchangeQA.req

    def load_drawing(self, raw):
        request={"dxf_base64":base64.b64encode(raw).decode(),"outer_index":1,"inner_index":2,
                 "wall_height_mm":2950,"slab_thickness_mm":170}
        review=self.call("/api/dxf-shell/preview",request)
        created=self.call("/api/projects/from-dxf-shell-review",{**request,"review_token":review["review_token"]})
        return "/api/projects/"+created["id"],created

    def test_ordinary_drawing_has_measured_interior_gap_that_shell_import_does_not_edit(self):
        self.launch()
        raw=drawing()
        report=self.request("/api/dxf-inspection",raw,"application/dxf")[0]
        self.assertEqual([q["index"] for q in report["whole_mm_rectangles"]],[1,2,3,4,5])
        initial=self.snapshot()
        from urllib.error import HTTPError
        with self.assertRaises(HTTPError) as fail:
            self.upload(raw)
        self.assertEqual(fail.exception.code,422,fail.exception.read())
        self.assertEqual(self.snapshot(),initial)
        at,created=self.load_drawing(raw)
        self.assertEqual((created["revision"],created["model"].get("partitions"),created["policy"]),
                         (1,None,{"exterior_locked":True}))
        self.reject(at+"/chat/propose",{"revision":1,"instruction":"Move D48 150 mm east"},422)
        self.assertEqual(len(read_step(self.call(at+"/export/step?revision=1"),self.folder)),5)

    def test_reviewed_selection_edits_same_project_and_reopens_exact_step(self):
        self.launch()
        raw=drawing()
        at,created=self.load_drawing(raw)
        other,_=self.load_drawing(raw)
        before_step=self.call(at+"/export/step?revision=1")
        before_pdf=self.call(at+"/export/pdf?revision=1")
        keys={"revision":1,"dxf_base64":base64.b64encode(raw).decode(),"piece_indices":[3,4],
              "partition_id":"P48","door_id":"D48","height_mm":2520,"door_height_mm":2110}
        before=self.snapshot()
        route=at+"/dxf-interior"
        draft=self.call(route+"/propose",keys)
        self.assertEqual(draft["kind"],"dxf_interior_review")
        self.assertFalse(draft["committed"])
        self.assertEqual(created["source"]["dxf_shell_review"]["source_length_unit"],"cm")
        evidence=draft["operation"]["selection"]["pieces"]
        self.assertEqual([item["bounds_mm"] for item in evidence],
                         [[-950,3890,830,4010],[1710,3890,3910,4010]])
        self.assertEqual(draft["operation"]["partition"],
                         {"id":"P48","axis":"x","start":1550,"end":6410,"centerline":2600,
                          "thickness":120,"height":2520,
                          "doorway":{"id":"D48","center":3770,"width":880,"height":2110}})
        self.assertEqual(draft["preview"]["layer_id"],"partition_p48")
        volume=4860*120*2520-880*120*2110
        self.assertAlmostEqual(draft["preview"]["change"]["added_mm3"],volume,delta=.01)
        self.assertEqual(draft["preview"]["change"]["removed_mm3"],0)
        token={**keys,"review_token":draft["review_token"]}
        self.reject(other+"/dxf-interior/apply",token,422)
        annotated=bytes((57,57,57,10))+b"source annotation changed without moving any geometry"+bytes((10,))+raw
        self.assertEqual(self.request("/api/dxf-inspection",annotated,"application/dxf")[0]["whole_mm_rectangles"],
                         self.request("/api/dxf-inspection",raw,"application/dxf")[0]["whole_mm_rectangles"])
        for changed in ({**token,"door_height_mm":2111}, {**token,"piece_indices":[3,5]},
                        {**token,"piece_indices":[1,2]}, {**token,"review_token":"é"},
                        {**token,"dxf_base64":base64.b64encode(annotated).decode()}):
            self.reject(route+"/apply",changed,422)
        self.assertEqual(self.snapshot(),before)
        rev2=self.call(route+"/apply",token)
        self.assertEqual((rev2["id"],rev2["revision"],rev2["policy"],rev2["source"]),
                         (created["id"],2,created["policy"],created["source"]))
        self.reject(route+"/apply",token,409)
        payload={"revision":2,"instruction":"Move D48 150 mm east"}
        proposal=self.call(at+"/chat/propose",payload)
        rev3=self.call(at+"/chat/apply",{**payload,"proposal_token":proposal["proposal_token"]})
        self.assertEqual((rev3["revision"],rev3["source"],rev3["policy"]),
                         (3,created["source"],created["policy"]))
        self.assertEqual(self.call(at+"/export/step?revision=1"),before_step)
        self.assertEqual(self.call(at+"/export/pdf?revision=1"),before_pdf)
        fitted=[]
        bounds=lambda s:tuple(round(v,3) for v in native.bounds(s))
        base={bounds(s):s for s in read_step(before_step,self.folder)}
        for rev,c in ((2,3770),(3,3920)):
            now={bounds(s):s for s in read_step(self.call(at+f"/export/step?revision={rev}"),self.folder)}
            added=now.pop((1550,2540,0,6410,2660,2520))
            self.assertEqual(now.keys(),base.keys())
            for pos,shape in now.items():
                self.assertAlmostEqual(native.common_volume(shape,base[pos]),native.volume(base[pos]),delta=1)
            exact=native.cut(native.box(1550,2540,0,6410,2660,2520),
                             native.box(c-440,2540,0,c+440,2660,2110))
            self.assertAlmostEqual(native.common_volume(added,exact),volume,delta=1)
            self.assertAlmostEqual(native.volume(added),volume,delta=1)
            # The apparent linework gap is an explicit doorway below the
            # reviewed height, with solid measured pieces and a real header.
            pieces=(native.box(1550,2540,0,c-440,2660,2520),
                    native.box(c+440,2540,0,6410,2660,2520),
                    native.box(c-440,2540,2110,c+440,2660,2520))
            for block in pieces:
                self.assertAlmostEqual(native.common_volume(added,block),native.volume(block),delta=1)
            self.assertAlmostEqual(native.common_volume(added,native.box(c-440,2540,0,c+440,2660,2110)),0,delta=1)
            fitted.append(added)
        shared=native.common_volume(*fitted)
        self.assertAlmostEqual(volume-shared,150*120*2110,delta=1)

    def test_mismatch_and_duplicate_rectangles_refuse_without_writes(self):
        self.launch()
        for mode in ("misaligned","duplicate","hidden","frozen","negative_color","filled_gap"):
            raw=drawing(mode)
            at,_=self.load_drawing(raw)
            args={"revision":1,"dxf_base64":base64.b64encode(raw).decode(),"piece_indices":[3,4],
                  "partition_id":"P48","door_id":"D48","height_mm":2520,"door_height_mm":2110}
            before=self.snapshot()
            self.reject(at+"/dxf-interior/propose",args,422)
            self.assertEqual(self.snapshot(),before)
