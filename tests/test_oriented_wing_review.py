"""One typed East/South API; independent geometry output and no saved changes."""
import unittest
import test_north_split_review_http as harness
from test_north_split_suggestion import TIGHT

CASES={"east":("y",6150,180,[(5300,900,2100,"Reading"),(7000,900,2100,"Ceramics")]),
       "south":("x",8150,184,[(6240,880,2060,"Music"),(10060,920,2150,"Workshop")])}

def draft(head,wing):
    a,c,t,rows=CASES[wing]
    return {"wing":wing,"revision":head["revision"],"fingerprint":head["project_features"]["oriented_wing_review"][wing]["fingerprint"],
            "divider":{"axis":a,"center_mm":c,"thickness_mm":t},
            "rooms":[{"name":n,"door":{"axis":a,"center_mm":x,"width_mm":w,"head_mm":h,"sill_mm":0}}
                     for x,w,h,n in rows]}

class Review(unittest.TestCase):
    for f in ("request","setUp","launch","call","reject","snapshot"):
        locals()[f]=getattr(harness.TestReview,f)
    stop=staticmethod(harness.TestReview.stop)
    def test_separate_east_or_south_no_write_or_token(self):
        self.launch()
        def locked(brief):
            p=harness.create(self,brief);at="/api/projects/"+p["id"]
            return at,self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        at,head=locked(harness.BASE.replace("entrance south","entrance west"))
        endpoint=at+"/oriented-wing-review"
        original=self.snapshot()
        old={(n,k):self.call(at+f"/export/{k}?revision={n}") for n in (1,2) for k in ("drawing-set","step","mesh")}
        png=self.call(at+"/drawings/C101?revision=1")
        self.assertIn("north_split_review",head["project_features"])
        self.assertEqual(set(head["project_features"]["oriented_wing_review"]),{"east","south"})
        expected={"east":[[4850,5750],[6550,7450]],"south":[[5800,6680],[9600,10520]]}
        for wing in ("east","south"):
            p=draft(head,wing)
            out=self.call(endpoint,p)
            self.assertEqual(out["kind"],"oriented_wing_read_only")
            self.assertNotIn("review_token",out)
            self.assertFalse(out["committed"])
            self.assertEqual(out["section"]["plane"]["coordinate_mm"],1000)
            self.assertEqual([x["station_mm"] for x in out["doors"]],expected[wing])
            self.assertTrue(all(x["nodes"][1]=="walk_"+wing for x in out["doors"]))
            self.assertEqual(sum(x["layer"]=="walk_wall_"+wing for x in out["section"]["paths"]),3)
            self.reject(endpoint,{**p,"revision":1},422)
            self.reject(endpoint,{**p,"fingerprint":"0"*64},422)
            self.reject(endpoint,{**p,"divider":{**p["divider"],"axis":"y" if wing=="south" else "x"}},422)
            self.reject(endpoint+"/apply",p,404)
        self.assertEqual(self.snapshot(),original)
        for (n,k),body in old.items():self.assertEqual(self.call(at+f"/export/{k}?revision={n}"),body)
        self.assertEqual(self.call(at+"/drawings/C101?revision=1"),png)
        conflict,blocked=locked(harness.BASE.replace("entrance south","entrance east"))
        self.assertNotIn("east",blocked["project_features"]["oriented_wing_review"])
        self.reject(conflict+"/oriented-wing-review",draft(head,"east"),422)
        at2,narrow=locked(TIGHT.replace("entrance east","entrance south"))
        p=draft(narrow,"east");p["divider"]["center_mm"]=4000
        p["rooms"][0]["door"].update(center_mm=3700,width_mm=1200)
        p["rooms"][1]["door"].update(center_mm=4300,width_mm=1200)
        self.reject(at2+"/oriented-wing-review",p,422)
