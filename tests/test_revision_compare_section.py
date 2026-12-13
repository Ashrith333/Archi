"""Actual pinned HTTP section overlays checked against independent swept rectangles."""
import unittest

import cadquery as cq

import test_project_chat as harness
from test_chat_opening_courtesy import BRIEF
from revision_section import compare_sections

class RevisionCompareSection(unittest.TestCase):
    setUp=harness.ProjectChatWorkflow.setUp
    launch=harness.ProjectChatWorkflow.launch
    stop=staticmethod(harness.ProjectChatWorkflow.stop)
    request=harness.ProjectChatWorkflow.request
    call=harness.ProjectChatWorkflow.call
    reject=harness.ProjectChatWorkflow.reject
    snapshot=harness.ProjectChatWorkflow.snapshot

    def endpoint(self,at,a,b,z):
        return at+f"/compare-section?from_revision={a}&to_revision={b}&coordinate_mm={z}"

    def region(self,view,limits):
        self.assertEqual(view["area_mm2"],46000)
        region,=view["regions"]
        expected={limits[0],limits[1]}
        loop,=region["loops_mm"]
        self.assertEqual(loop[0],loop[-1])
        self.assertEqual({float(x) for x,y in loop},expected)
        self.assertEqual({float(y) for x,y in loop},{0,184})
        self.assertEqual(region["area_mm2"],(limits[1]-limits[0])*184)

    def test_pinned_occupied_plan_cut_is_not_whole_solid_volume(self):
        self.launch()
        a=self.call("/api/projects/from-brief",{"brief":BRIEF})
        b=self.call("/api/projects/from-brief",{"brief":BRIEF})
        at="/api/projects/"+a["id"]
        other="/api/projects/"+b["id"]
        body={"revision":1,"instruction":"Move D17 250 mm east"}
        draft=self.call(at+"/chat/propose",body)
        self.call(at+"/chat/apply",{**body,"proposal_token":draft["proposal_token"]})
        self.call(at+"/rules",{"revision":2,"exterior_locked":True})
        for project in (at,other):
            self.assertTrue(self.call(project+"/history")["revisions"])
        first=self.call(at+"/export/step?revision=1")
        before=self.snapshot()
        view=self.call(self.endpoint(at,1,2,1000))
        self.assertEqual((view["id"],view["from_revision"],view["to_revision"],view["method"],
                          view["units"],view["committed"],view["plane"]),
                         (a["id"],1,2,"occt_xy_section_occupancy_difference","mm2",False,
                          {"axis":"z","coordinate_mm":1000,"u_world_axis":"x","v_world_axis":"y"}))
        # Door opening before [2303,3217] and after [2553,3467].
        # Clay was added at the closing left and removed at the opening right,
        # across the entire 184 mm wall. These dimensions are from the input.
        self.region(view["added"],(2303,2553))
        self.region(view["removed"],(3217,3467))
        shell=9340*6680-(9340-2*184)*(6680-2*184)-914*184-1264*184
        self.assertEqual((view["before"]["area_mm2"],view["after_area_mm2"]),(shell,shell))
        reversed=self.call(self.endpoint(at,2,1,1000))
        self.assertEqual((reversed["added"],reversed["removed"]),(view["removed"],view["added"]))
        # The plane above the door misses the edit even though the model changed.
        high=self.call(self.endpoint(at,1,2,2500))
        no_area={"area_mm2":0,"regions":[]}
        self.assertEqual((high["added"],high["removed"]),(no_area,no_area))
        self.assertEqual(
            self.call(at+"/compare?from_revision=1&to_revision=2")["totals"]["added_mm3"],
            250*184*2110)
        rules=self.call(self.endpoint(at,2,3,1000))
        self.assertEqual((rules["added"],rules["removed"]),(no_area,no_area))
        for bad in ("-176","0","821","2003","2110","3180","999999","inf","1e3","nan"):
            self.reject(self.endpoint(at,1,2,bad),None,422)
        self.reject(self.endpoint(at,1,1,1000),None,422)
        self.reject(self.endpoint(at,1,9,1000),None,404)
        self.reject(self.endpoint(other,1,2,1000),None,404)
        self.reject(self.endpoint(at,1,2,1000)+"&coordinate_mm=900",None,422)
        self.reject(self.endpoint(at,1,2,1000)+"&revision=3",None,422)
        self.reject(self.endpoint(at,1,2,1000),{"revision":3},404)
        self.assertEqual(self.call(at+"/export/step?revision=1"),first)
        self.assertEqual(self.snapshot(),before)

    def test_interior_layer_addition_has_exact_area_and_closed_geometry(self):
        self.launch()
        a=self.call("/api/projects/from-brief",{"brief":BRIEF})
        at="/api/projects/"+a["id"]
        self.call(at+"/partitions",{"revision":1,"partition":{
            "id":"P58","axis":"y","start":1150,"end":4790,"centerline":4610,"thickness":127,
            "height":2750,"doorway":{"id":"D43","center":2622,"width":901,"height":2129}}})
        z=self.call(self.endpoint(at,1,2,1500))
        self.assertEqual(z["removed"],{"area_mm2":0,"regions":[]})
        self.assertEqual(z["added"]["area_mm2"],(4790-1150-901)*127)
        self.assertEqual(len(z["added"]["regions"]),2)
        for region in z["added"]["regions"]:
            outline,=region["loops_mm"]
            self.assertEqual(outline[0],outline[-1])
            self.assertEqual({x for x,y in outline},{4546.5,4673.5})
        above=self.call(self.endpoint(at,1,2,2500))
        self.assertEqual(len(above["added"]["regions"]),1)
        self.assertEqual(above["added"]["area_mm2"],(4790-1150)*127)
        # A cut through the solid slab produces known area on both revisions.
        slab=self.call(self.endpoint(at,1,2,-90))
        self.assertEqual(slab["before"]["area_mm2"],9340*6680)
        self.assertEqual(slab["added"]["area_mm2"],0)


    def test_global_occupancy_ignores_layer_identity_and_preserves_holes(self):
        block=lambda x,y,w,d:cq.Solid.makeBox(w,d,140,cq.Vector(x,y,0))
        opts={"from_revision":1,"to_revision":2,"z_mm":58}
        # An identical footprint divided across new layers must not look like a change.
        before={"original":block(0,0,500,370)}
        after={"first":block(0,0,230,370),"second":block(230,0,270,370)}
        cut=compare_sections(before,after,**opts)
        self.assertEqual(cut["before"]["area_mm2"],500*370)
        self.assertEqual((cut["added"]["area_mm2"],cut["removed"]["area_mm2"]),(0,0))
        # Cut away an independently sized rectangular hole in the interior. The
        # earlier outline is intact, later face subtracts exactly the material cut away.
        hole=(80,95,130,92)
        ring=block(0,0,500,370).cut(block(*hole))
        cut=compare_sections(before,{"new_name":ring},**opts)
        self.assertEqual(cut["removed"]["area_mm2"],130*92)
        outline,=cut["removed"]["regions"][0]["loops_mm"]
        self.assertEqual({p[0] for p in outline},{80,210})
        self.assertEqual({p[1] for p in outline},{95,187})
        reverse=compare_sections({"new_name":ring},before,**opts)
        self.assertEqual(len(reverse["before"]["regions"][0]["loops_mm"]),2)
        self.assertEqual(reverse["added"],cut["removed"])
