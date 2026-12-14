"""Normal HTTP only: a native North split rehearsal cannot write a revision or change an asset."""
from copy import deepcopy
import unittest
import test_project_chat as harness
from test_dxf import read_step

BASE=("Courtyard concept 16.3 m east-west by 12.3 m north-south; open court 4.7 m by 3.3 m; "
      "covered walk 1.3 m clear; walls 190 mm thick and 3200 mm high; floor slab 185 mm thick; "
      "canopy 145 mm thick, underside 2820 mm; rooms north Studio, east Library, south Common Room, "
      "west Service Room; entrance south; doors 930 mm wide and 2130 mm high.")

def create(case,brief=BASE):
    d=case.call("/api/brief/preview",{"brief":brief})
    return case.call("/api/projects/from-brief",{"brief":brief,"review_token":d["review_token"]})

def draft(active):
    return {"revision":active["revision"],"fingerprint":active["project_features"]["north_split_review"]["fingerprint"],
            "divider":{"center_mm":8130,"thickness_mm":180},"rooms":[
        {"name":name,"door":{"center_mm":x,"clear_width_mm":930,"height_mm":2130,"sill_mm":0}}
        for name,x in (("Music Room",6200),("Guest Room",10100))]}

class TestReview(unittest.TestCase):
    for f in ("request","setUp","launch","call","reject","snapshot"):
        locals()[f]=getattr(harness.ProjectChatWorkflow,f)
    stop=staticmethod(harness.ProjectChatWorkflow.stop)

    def test_native_cut_and_no_writes(self):
        self.launch()
        saved=create(self)
        at="/api/projects/"+saved["id"]
        self.assertNotIn("north_split_review",saved["project_features"])
        head=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        packet=draft(head)
        url=at+"/north-split-review"
        store=self.snapshot()
        before_chat=self.call(at+"/chat")
        before_history=self.call(at+"/history")
        old=self.call(at+"/export/step?revision=1")
        live=self.call(at+"/export/step?revision=2")
        self.assertEqual(len(read_step(live,self.folder)),20)
        out=self.call(url,packet)
        self.assertEqual(set(out),{"kind","revision","fingerprint","committed","rooms","court","walk","doors","section","native_change","review_token"})
        self.assertFalse(out["committed"])
        self.assertEqual((out["section"]["scope"],out["section"]["plane"]["coordinate_mm"]),("unsaved_candidate",1000))
        self.assertEqual([(r["id"],r["area_mm2"]) for r in out["rooms"]],
                         [("room_north_west",22137000),("room_north_east",22249800)])
        self.assertEqual(out["court"],head["model"]["court"])
        self.assertEqual([(p["station_mm"],p["nodes"]) for p in out["doors"]],
                         [([5735,6665],["room_north_west","walk_north"]),([9635,10565],["room_north_east","walk_north"])])
        self.assertEqual([(r["layer"],r["added_mm3"],r["removed_mm3"]) for r in out["native_change"]],
                         [("room_divider_north_split",1624320000,0),("walk_wall_north",376371000,752742000)])
        def bounds(p):
            x,y=zip(*p["points_mm"]);return min(x),min(y),max(x),max(y)
        self.assertEqual(sorted(bounds(p) for p in out["section"]["paths"] if p["layer"]=="walk_wall_north"),
                         [(4310,9100,5735,9290),(6665,9100,9635,9290),(10565,9100,11990,9290)])
        for bad in ({**packet,"revision":1},{**packet,"fingerprint":"0"*64},{**packet,"operation":"save"},
                    {**packet,"divider":{"center_mm":8130,"thickness_mm":True}}):
            self.reject(url,bad,422)
        bad=deepcopy(packet);bad["rooms"][0]["door"]["center_mm"]=8100
        self.reject(url,bad,422)
        bad=deepcopy(packet);bad["rooms"][0]["door"].pop("sill_mm")
        self.reject(url,bad,422)
        bad=deepcopy(packet);bad["rooms"][0].pop("name")
        self.reject(url,bad,422)
        self.reject(url+"/apply",packet,422)
        self.reject(url,None,404)
        self.assertNotIn("north_split_review",self.call(at+"?revision=1")["project_features"])
        self.assertEqual(self.call(at+"/export/step?revision=1"),old)
        self.assertEqual(self.call(at+"/export/step?revision=2"),live)
        self.assertEqual(self.call(at+"/history"),before_history)
        self.assertEqual(self.call(at+"/chat"),before_chat)
        self.assertEqual(self.snapshot(),store)
        other=create(self)
        separate="/api/projects/"+other["id"]
        other=self.call(separate+"/rules",{"revision":1,"exterior_locked":True})
        self.assertIn("north_split_review",other["project_features"])
        self.reject(separate+"/north-split-review",packet,422)
        locked=self.call(at+"/layer-locks",{"revision":2,"target":{"kind":"layer","id":"outside_south"},"locked":True})
        self.assertNotIn("north_split_review",locked["project_features"])
        self.reject(url,packet,422)
        from test_courtyard_authoring_intake import request_for, DATA, PREVIEW, CREATE
        authored=request_for(DATA[0])
        signed=self.call(PREVIEW,authored)
        from_dxf=self.call(CREATE,{**authored,"review_token":signed["review_token"]})
        self.assertTrue(from_dxf["policy"]["exterior_locked"])
        self.assertNotIn("north_split_review",from_dxf["project_features"])
        self.reject("/api/projects/"+from_dxf["id"]+"/north-split-review",packet,422)

if __name__=="__main__": unittest.main()
