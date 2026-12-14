"""Two exact same-project move checks; each reopens and validates its immediate predecessor."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import math
from urllib.error import HTTPError
import unittest

import test_five_room_divider_save as prior

MOVE=prior.MOVE
from test_dxf import read_step
from test_ifc import BRepCheck_Analyzer,bounds,box,common_volume,volume

class Repeat(unittest.TestCase):
    for f in ("request","setUp","launch","call","reject","snapshot","split"):
        locals()[f]=getattr(prior.TestDividerSave,f)
    stop=staticmethod(prior.TestDividerSave.stop)
    def test_two_signed_moves_cold_chain_cap_race_and_native_geometry(self):
        service=self.launch()
        pid,at,r3=self.split()
        base=at+"/five-room-divider"
        a,b=base+"/propose",base+"/apply"
        def move(op,token):
            return self.call(b,{"operation":op,"review_token":token})
        def proposed(op):
            return self.call(a,{"operation":op})
        def asset(n,k):return self.call(at+"/export/"+k+"?revision="+str(n))
        def disk(n):return (self.store/pid/f"revision-{n}"/"revision.json").read_bytes()
        old3=asset(3,"step")
        right={**MOVE,"delta_mm":1100}
        # Same explicit request is legal on R3, then invalid relative to actual R4.
        self.assertEqual(proposed(right)["kind"],"five_room_divider_preview")
        first=proposed(MOVE)
        r4=move(MOVE,first["review_token"])
        self.assertEqual(r4["revision"],4)
        self.assertTrue(r4["project_features"]["north_divider_review"])
        self.assertFalse(self.call(at+"?revision=3")["project_features"].get("north_divider_review"))
        saved={(n,k):asset(n,k) for n in (3,4) for k in ("step","glb","mesh","split-plan")}
        self.assertEqual(saved[3,"step"],old3)
        first_r4=proposed({**MOVE,"base_revision":4,"delta_mm":-90})
        snap=self.snapshot()
        self.stop(service);service=self.launch()
        self.assertEqual(self.snapshot(),snap)
        self.reject(b,{"operation":first_r4["operation"],"review_token":first_r4["review_token"]},422)
        self.reject(b,{"operation":MOVE,"review_token":first["review_token"]},422)
        self.reject(a,{"operation":right},422)
        self.reject(a,{"operation":{**right,"base_revision":4}},422)
        self.assertEqual(self.snapshot(),snap)
        parsed=self.call(a,{"instruction":"Move the divider between Music Room and Guest Room 90 mm west."})
        final=parsed["operation"]
        self.assertEqual(final,{**MOVE,"base_revision":4,"delta_mm":-90})
        self.assertEqual([r["area_mm2"] for r in parsed["rooms"]],[23067600,21319200])
        self.assertEqual(self.snapshot(),snap)
        def race(_):
            try:return 201,move(final,parsed["review_token"])
            except HTTPError as e:
                e.close();return e.code,None
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies=list(pool.map(race,(0,1)))
        self.assertCountEqual([r[0] for r in replies],[201,422])
        r5=next(r for s,r in replies if s==201)
        self.assertEqual(r5["revision"],5)
        self.assertTrue(r5["project_features"].get("north_divider_review"))
        self.assertEqual(r5["model"]["portals"],r4["model"]["portals"])
        self.assertEqual(r5["model"]["court"],r3["model"]["court"])
        self.assertEqual([r["id"] for r in r5["model"]["rooms"]],[r["id"] for r in r3["model"]["rooms"]])
        self.assertEqual(r5["project_features"]["north_divider_moves_remaining"],6)
        self.reject(b,{"operation":final,"review_token":parsed["review_token"]},422)
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[5,4,3,2,1])
        self.assertEqual([r["operation"].get("delta_mm") for r in self.call(at+"/chat")["turns"][-2:]],[420,-90])
        before_restart=self.snapshot()
        self.stop(service);self.launch()
        self.assertEqual(self.snapshot(),before_restart)
        self.assertEqual(self.call(at)["model"],r5["model"])
        for (n,k),blob in saved.items():self.assertEqual(asset(n,k),blob)
        row4,row5=(json.loads(disk(n)) for n in (4,5))
        ref=lambda n:{"revision":n,"sha256":sha256(disk(n)).hexdigest()}
        self.assertEqual((row4["split"],row4["previous"],row5["split"],row5["previous"]),(ref(3),ref(3),ref(3),ref(4)))
        partitions=[read_step(asset(n,"step"),self.folder) for n in (3,4,5)]
        self.assertEqual([len(s) for s in partitions],[21,21,21])
        index=lambda data:{tuple(round(x,6) for x in bounds(s)):s for s in data}
        older,current,newest=map(index,partitions)
        r3b=(8040,9290,0,8220,12110,3200);r4b=(8460,9290,0,8640,12110,3200)
        r5b=(8370,9290,0,8550,12110,3200)
        self.assertEqual(set(current)-set(older),{r4b})
        self.assertEqual(set(newest)-set(current),{r5b})
        for k,old in current.items():
            if k==r4b:continue
            self.assertAlmostEqual(volume(old)+volume(newest[k])-2*common_volume(old,newest[k]),0,delta=.001)
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in newest.values()))
        self.assertAlmostEqual(volume(older[r3b]),volume(newest[r5b]),delta=.001)
        for empty in ((5735,8900,15,6665,9470,2115),(9635,8900,15,10565,9470,2115),(5800,4500,-185,10500,7800,3300)):
            self.assertLess(math.fsum(common_volume(s,box(*empty)) for s in newest.values()),.001)
