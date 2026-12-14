"""Actual West signed app route, cold archive dispatch and native output limits."""
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
import unittest
from xml.etree.ElementTree import fromstring

import test_north_split_review_http as harness
from test_west_split_review import PACKET
from test_dxf import read_step
from test_ifc import bounds,BRepCheck_Analyzer,common_volume,volume

ACK="acknowledge_west_view_export_only"

class WestSaved(unittest.TestCase):
    for f in ("request","setUp","launch","call","reject","snapshot"):
        locals()[f]=getattr(harness.TestReview,f)
    stop=staticmethod(harness.TestReview.stop)
    def test_actual_signed_save_archive_dispatch(self):
        server=self.launch()
        def locked():
            initial=harness.create(self)
            at="/api/projects/"+initial["id"]
            p=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
            return at,{**PACKET,"revision":2,"fingerprint":p["project_features"]["west_split_review"]["fingerprint"]}
        at,q=locked();other,foreign=locked()
        start={n:{k:self.call(at+"/export/"+k+"?revision="+str(n)) for k in ("step","mesh","drawing-set")} for n in (1,2)}
        old_png=self.call(at+"/drawings/C101?revision=1")
        snap=self.snapshot()
        review=self.call(at+"/west-split-review",q)
        self.assertNotIn("review_token",review)
        prepare=at+"/west-split-save/prepare";apply=at+"/west-split-save/apply"
        ticket=self.call(prepare,{"draft":q})
        self.assertFalse(ticket["committed"]);self.assertTrue(ticket["read_only"])
        signed={"draft":q,ACK:True,"review_token":ticket["review_token"]}
        for ordinary in ({**signed,ACK:1},{**signed,ACK:False},{k:v for k,v in signed.items() if k!=ACK},
                         {**signed,"draft":{**q,"divider":{**q["divider"],"center_mm":6151}}}):
            self.reject(apply,ordinary,422)
        self.reject(other+"/west-split-save/apply",{**signed,"draft":foreign},422)
        self.assertEqual(snap,self.snapshot())
        self.stop(server);server=self.launch()
        self.reject(apply,signed,422)
        self.assertEqual(snap,self.snapshot())
        signed={**signed,"review_token":self.call(prepare,{"draft":q})["review_token"]}
        def attempt(_):
            try:return self.call(apply,signed)
            except HTTPError as e:
                e.close();return e.code
        with ThreadPoolExecutor(max_workers=2) as pool: outcomes=list(pool.map(attempt,(0,1)))
        actual,=[r for r in outcomes if isinstance(r,dict)]
        self.assertIn(next(r for r in outcomes if isinstance(r,int)),(404,422))
        self.assertEqual((actual["profile"],actual["revision"]),("saved-west-split",3))
        self.assertEqual(actual["export_formats"],["step","glb","split-plan"])
        self.assertTrue(actual["lineage_read_only"])
        self.assertEqual(actual["project_features"],{"west_divider_move":True})
        self.stop(server);self.launch()
        self.assertEqual(self.call(at)["model"],actual["model"])
        self.assertIn((actual["id"],3),[(r["id"],r["current_revision"]) for r in self.call("/api/projects")["projects"]])
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[3,2,1])
        self.assertIn("West rooms",self.call(at+"/chat")["turns"][-1]["summary"])
        for n in (1,2):
            self.assertEqual(self.call(at+"?revision="+str(n))["model"]["schema"],"courtyard-ring-v1")
            for k,expected in start[n].items():self.assertEqual(self.call(at+"/export/"+k+"?revision="+str(n)),expected)
        self.assertEqual(self.call(at+"/drawings/C101?revision=1"),old_png)
        for k in ("ifc","dxf","split-plan-dxf","split-plan-a3","archi-snapshot"):
            self.reject(at+"/export/"+k+"?revision=3",None,422)
        self.reject(at+"/drawings/C101?revision=3",None,422)
        self.reject(at+"/restore",{},422)
        self.reject(at+"/five-room-divider/propose",{"operation":{}},422)
        svg=self.call(at+"/export/split-plan?revision=3")
        info=fromstring(svg)
        self.assertEqual({o.attrib["data-opening"] for o in info.iter() if "data-opening" in o.attrib},
                         {"portal_west_south","portal_west_north"})
        self.assertTrue(self.call(at+"/export/glb?revision=3").startswith(b"glTF"))
        new=read_step(self.call(at+"/export/step?revision=3"), self.folder)
        old=read_step(start[2]["step"],self.folder)
        idx=lambda rows:{tuple(round(x,6) for x in bounds(r)):r for r in rows}
        old,new=idx(old),idx(new)
        self.assertEqual((len(old),len(new)),(20,21))
        self.assertTrue(all(BRepCheck_Analyzer(r,True).IsValid() for r in new.values()))
        for key,r in old.items():
            if key!=(4310,3200,0,4500,9100,3200):
                self.assertAlmostEqual(volume(r)+volume(new[key])-2*common_volume(r,new[key]),0,delta=.001)
