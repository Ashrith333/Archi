"""Real API review, native +1000 mm, no authority or writes."""
import copy
import unittest
import test_north_split_review_http as harness

PACKET={"divider":{"line_axis":"x","station_axis":"y","center_mm":6150,"thickness_mm":180},
        "rooms":[{"name":label,"door":{"axis":"y","center_mm":y,"width_mm":900,"height_mm":2100,"sill_mm":0}}
                 for label,y in (("Reading Room",5300),("Craft Studio",7000))]}

class West(unittest.TestCase):
    for f in ("request","setUp","launch","call","reject","snapshot"):
        locals()[f]=getattr(harness.TestReview,f)
    stop=staticmethod(harness.TestReview.stop)

    def test_read_only_real_cut_and_refusals(self):
        self.launch()
        def locked(brief=harness.BASE):
            project=harness.create(self,brief);at="/api/projects/"+project["id"]
            p=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
            return at,p
        at,p=locked()
        fid=p["project_features"]["west_split_review"]
        self.assertEqual(fid["walk_station_mm"],[4500,7800])
        self.assertIn("north_split_review",p["project_features"])
        req={**PACKET,"revision":2,"fingerprint":fid["fingerprint"]}
        review=at+"/west-split-review"
        stamps=self.snapshot()
        assets={k:self.call(at+"/export/"+k+"?revision=2") for k in ("step","mesh","drawing-set")}
        result=self.call(review,req)
        self.assertEqual(set(result),{"kind","committed","revision","project_id","fingerprint","rooms","doors","divider",
                                     "court","walk","section","changed_layers"})
        self.assertFalse(result["committed"])
        self.assertEqual(result["court"],p["model"]["court"])
        self.assertEqual(result["section"]["plane"]["coordinate_mm"],1000)
        self.assertEqual(result["section"]["scope"],"unsaved_candidate")
        self.assertEqual(result["changed_layers"],["walk_wall_west","room_divider_west_split"])
        self.assertEqual([q["area_mm2"] for q in result["rooms"]],[11783200,11783200])
        self.assertEqual([r["station_mm"] for r in result["doors"]],[[4850,5750],[6550,7450]])
        self.assertEqual([r["nodes"] for r in result["doors"]],
                         [["room_west_south","walk_west"],["room_west_north","walk_west"]])
        spans=[]
        for r in result["section"]["paths"]:
            if r["layer"]=="walk_wall_west":
                yy=[p[1] for p in r["points_mm"]];spans.append((min(yy),max(yy)))
        self.assertEqual(sorted(spans),[(3200,4850),(5750,6550),(7450,9100)])
        for field,target in (("axis","x"),("center_mm",4450),("name","Craft Studio"),("width_mm",True)):
            bad=copy.deepcopy(req)
            if field=="name":bad["rooms"][0]["name"]=target
            else:bad["rooms"][0]["door"][field]=target
            self.reject(review,bad,422)
        self.reject(review,{**req,"revision":1},422)
        self.reject(review,{**req,"fingerprint":"0"*64},422)
        self.reject(review+"/apply",req,404)
        self.assertEqual(self.snapshot(),stamps)
        for k,data in assets.items():self.assertEqual(self.call(at+"/export/"+k+"?revision=2"),data)
        west,unavailable=locked(harness.BASE.replace("entrance south","entrance west"))
        self.assertNotIn("west_split_review",unavailable["project_features"])
        self.reject(west+"/west-split-review",req,422)
        self.call(at+"/rules",{"revision":2,"exterior_locked":False})
        self.reject(review,req,422)
