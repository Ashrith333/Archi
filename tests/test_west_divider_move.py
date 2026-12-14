"""Actual signed single West divider move through cold sealed history."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json,math,unittest
from urllib.error import HTTPError
import test_north_split_review_http as harness
from test_west_split_review import PACKET
from test_dxf import read_step
from test_ifc import bounds,box,common_volume,volume,BRepCheck_Analyzer

class Move(unittest.TestCase):
    for f in ("setUp","request","call","reject","launch","snapshot"):
        locals()[f]=getattr(harness.TestReview,f)
    stop=staticmethod(harness.TestReview.stop)

    def test_signed_exact_move_legacy_and_west_archives(self):
        server=self.launch()
        born=harness.create(self);pid=born["id"];at="/api/projects/"+pid
        h=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        d={**PACKET,"revision":2,"fingerprint":h["project_features"]["west_split_review"]["fingerprint"]}
        token=self.call(at+"/west-split-save/prepare",{"draft":d})["review_token"]
        r3=self.call(at+"/west-split-save/apply",{"draft":d,"review_token":token,"acknowledge_west_view_export_only":True})
        self.assertTrue(r3["project_features"]["west_divider_move"])
        base=at+"/west-divider"
        drafts={"type":"courtyard_west_divider_move","base_revision":3,"delta_mm":90}
        before=self.snapshot()
        old={(n,k):self.call(at+f"/export/{k}?revision={n}") for n in (1,2,3)
             for k in (("step","glb","mesh","drawing-set") if n<3 else ("step","glb","mesh","split-plan"))}
        png=self.call(at+"/drawings/C101?revision=1")
        for bad in ({**drafts,"delta_mm":150},{**drafts,"base_revision":2},{**drafts,"delta_mm":90.0}):
            self.reject(base+"/propose",{"operation":bad},422)
        preview=self.call(base+"/propose",{"operation":drafts})
        self.assertFalse(preview["committed"])
        self.assertEqual([r["area_mm2"] for r in preview["rooms"]],[12154000,11412400])
        self.assertEqual(self.snapshot(),before)
        signed={"operation":drafts,"review_token":preview["review_token"]}
        self.stop(server);server=self.launch()
        self.reject(base+"/apply",signed,422)
        self.assertEqual(self.snapshot(),before)
        signed["review_token"]=self.call(base+"/propose",{"operation":drafts})["review_token"]
        self.reject(base+"/apply",{**signed,"operation":{**drafts,"delta_mm":89}},422)
        def race(_):
            try:return self.call(base+"/apply",signed)
            except HTTPError as e:
                e.close();return e.code
        with ThreadPoolExecutor(max_workers=2) as pool: outcomes=list(pool.map(race,(0,1)))
        r4,=[r for r in outcomes if isinstance(r,dict)]
        self.assertIn(422,outcomes)
        self.assertEqual((r4["revision"],r4["profile"]),(4,"saved-west-split"))
        self.assertFalse(r4["project_features"])
        self.assertEqual(r4["model"]["portals"],r3["model"]["portals"])
        self.assertEqual(r4["model"]["court"],r3["model"]["court"])
        self.reject(base+"/propose",{"operation":{**drafts,"base_revision":4}},422)
        self.reject(base+"/apply",signed,422)
        self.stop(server);self.launch()
        self.assertEqual(self.call(at)["model"],r4["model"])
        self.assertEqual(self.call(at+"?revision=3")["model"],r3["model"])
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[4,3,2,1])
        self.assertIn("90 mm north",self.call(at+"/chat")["turns"][-1]["summary"])
        path=self.store/pid
        rec3=(path/"revision-3/revision.json").read_bytes()
        rec4=json.loads((path/"revision-4/revision.json").read_bytes())
        self.assertEqual(rec4["split"],rec4["previous"])
        self.assertEqual(rec4["split"],{"revision":3,"sha256":sha256(rec3).hexdigest()})
        for (n,k),blob in old.items():self.assertEqual(self.call(at+f"/export/{k}?revision={n}"),blob)
        self.assertEqual(self.call(at+"/drawings/C101?revision=1"),png)
        for k in ("split-plan-a3","split-plan-dxf","ifc","dxf"):
            self.reject(at+f"/export/{k}?revision=4",None,422)
        self.reject(at+"/five-room-divider/propose",{"operation":{}},422)
        self.reject(at+"/restore",{},422)
        for n in (3,4):
            self.assertIn(b"portal_west_south",self.call(at+f"/export/split-plan?revision={n}"))
        native=lambda b:{tuple(round(x,6) for x in bounds(s)):s for s in read_step(b,self.folder)}
        left=native(old[3,"step"]);right=native(self.call(at+"/export/step?revision=4"))
        self.assertEqual((len(left),len(right)),(21,21))
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in right.values()))
        orig=(190,6060,0,4310,6240,3200); new=(190,6150,0,4310,6330,3200)
        self.assertEqual(set(left)-set(right),{orig})
        self.assertEqual(set(right)-set(left),{new})
        for k in left.keys()&right.keys():
            self.assertAlmostEqual(volume(left[k])+volume(right[k])-2*common_volume(left[k],right[k]),0,delta=.001)
        for p in ((4310,4850,0,4500,5750,2100),(4310,6550,0,4500,7450,2100),(5800,4500,-185,10500,7800,3200)):
            self.assertLess(math.fsum(common_volume(v,box(*p)) for v in right.values()),.001)
