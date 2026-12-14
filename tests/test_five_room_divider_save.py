"""Cold HTTP + physical native proof for one signed move of a saved five-room divider."""
import json
import math
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError

import test_project_chat as harness
from courtyard_local_authority import Interrupted,HEAD
from five_room_divider_save import apply as privileged_apply,preview as private_preview
from test_dxf import read_step
from test_ifc import bounds,box,common_volume,volume
from test_north_split_review_http import create,draft

MOVE={"type":"courtyard_north_divider_move","base_revision":3,"delta_mm":420}

class TestDividerSave(unittest.TestCase):
    for f in ("request","setUp","launch","call","reject","snapshot"):
        locals()[f]=getattr(harness.ProjectChatWorkflow,f)
    stop=staticmethod(harness.ProjectChatWorkflow.stop)

    def split(self):
        initial=create(self)
        pid=initial["id"]
        at="/api/projects/"+pid
        p=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        packet=draft(p)
        offered=self.call(at+"/north-split-review",packet)
        result=self.call(at+"/north-split-review/apply",{"draft":packet,"review_token":offered["review_token"],"acknowledge_read_only":True})
        self.assertEqual(result["revision"],3)
        return pid,at,result

    def test_signed_preview_cancel_race_and_cold_native_archives(self):
        server=self.launch()
        pid,at,prior=self.split()
        a,b=at+"/five-room-divider/propose",at+"/five-room-divider/apply"
        frozen=self.snapshot()
        self.assertEqual((self.store/pid/"current").read_bytes(),b"3")
        staged=self.call(a,{"operation":MOVE})
        self.assertFalse(staged["committed"])
        self.assertEqual(staged["changed_layers"],["room_divider_north_split"])
        self.assertEqual([r["area_mm2"] for r in staged["rooms"]],[23321400,21065400])
        # Cancel by discarding the preview; the server never persisted it.
        self.assertEqual(self.snapshot(),frozen)
        for delta in (0,420.0,420.5,-1220,1600,True):
            self.reject(a,{"operation":{**MOVE,"delta_mm":delta}},422)
        self.reject(a,{"operation":{**MOVE,"base_revision":2}},422)
        self.reject(a,{"operation":MOVE,"model":{}},422)
        offered=self.call(a,{"operation":MOVE})
        self.stop(server);server=self.launch()
        self.reject(b,{"operation":MOVE,"review_token":offered["review_token"]},422)
        self.assertEqual(self.snapshot(),frozen)
        offered=self.call(a,{"operation":MOVE})
        self.reject(b,{"operation":MOVE},422)
        self.reject(b,{"operation":{**MOVE,"delta_mm":419},"review_token":offered["review_token"]},422)
        old={(n,kind):self.call(at+"/export/"+kind+"?revision="+str(n)) for n in (1,2,3)
             for kind in (("step","drawing-set","mesh") if n<3 else ("step","glb","mesh","split-plan"))}
        c101=self.call(at+"/drawings/C101?revision=1")
        self.assertTrue(c101.startswith(b"\x89PNG"))
        self.assertEqual(self.snapshot(),frozen)
        foreign,other,_=self.split()
        other_snapshot=self.snapshot()
        self.reject(other+"/five-room-divider/apply",{"operation":MOVE,"review_token":offered["review_token"]},422)
        self.assertEqual(self.snapshot(),other_snapshot)
        def submit(_):
            try:
                result=self.call(b,{"operation":MOVE,"review_token":offered["review_token"]})
                return 201,result
            except HTTPError as e:
                e.close()
                return e.code,None
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies=list(pool.map(submit,(0,1)))
        self.assertCountEqual([status for status,_ in replies],[201,422])
        saved=next(result for status,result in replies if status==201)
        self.assertEqual(saved["revision"],4)
        self.assertEqual(saved["model"]["portals"],prior["model"]["portals"])
        self.assertEqual(saved["model"]["court"],prior["model"]["court"])
        self.assertEqual(json.loads((self.store/pid/"current").read_bytes())["format"],HEAD)
        self.reject(b,{"operation":MOVE,"review_token":offered["review_token"]},422)
        self.stop(server);self.launch()
        self.assertEqual(self.call(at)["operation"],MOVE)
        self.assertEqual(self.call(at+"?revision=3")["model"],prior["model"])
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[4,3,2,1])
        self.assertEqual(self.call(at+"/drawings/C101?revision=1"),c101)
        for (n,kind),expected in old.items():
            self.assertEqual(self.call(at+"/export/"+kind+"?revision="+str(n)),expected)
        self.reject(at+"/drawings?revision=4",None,422)
        self.reject(at+"/restore",{},422)
        self.assertEqual(self.call(a,{"operation":{**MOVE,"base_revision":4}})["base_revision"],4)
        baseline=read_step(old[3,"step"],self.folder)
        moved=read_step(self.call(at+"/export/step?revision=4"),self.folder)
        self.assertEqual((len(baseline),len(moved)),(21,21))
        index=lambda parts:{tuple(round(v,3) for v in bounds(s)):s for s in parts}
        older=index(baseline);newer=index(moved)
        old_divider=(8040,9290,0,8220,12110,3200);new_divider=(8460,9290,0,8640,12110,3200)
        self.assertEqual(set(older)-set(newer),{old_divider})
        self.assertEqual(set(newer)-set(older),{new_divider})
        for key,s in older.items():
            if key!=old_divider:self.assertAlmostEqual(common_volume(s,newer[key]),volume(s),delta=1)
        self.assertAlmostEqual(volume(older[old_divider]),volume(newer[new_divider]),delta=1)
        for empty in ((5735,8900,15,6665,9470,2115),(9635,8900,15,10565,9470,2115),(5800,4500,-185,10500,7800,3300)):
            self.assertLess(math.fsum(common_volume(s,box(*empty)) for s in moved),1)
        hashes=self.snapshot()
        for k,v in frozen.items():
            if "/revision-" in k:self.assertEqual(hashes[k],v)

    def test_narrow_english_preview_does_not_write(self):
        self.launch()
        at=self.split()[1]
        target=at+"/five-room-divider/propose"
        before=self.snapshot()
        history=self.call(at+"/history")
        source=self.call(at+"/export/step?revision=3")
        for phrase in (
            "Move the divider between Music Room and Guest Room 420 mm east.",
            'Could you shift the partition separating "Guest Room" from "Music Room" east by 42 cm?',
        ):
            proposal=self.call(target,{"instruction":phrase})
            self.assertEqual(proposal["operation"],MOVE)
            self.assertFalse(proposal["committed"])
            self.assertRegex(proposal["review_token"],r"^[0-9a-f]{64}$")
        for phrase,kind in (
            ("Move the divider between Music Room and Guest Room 420 east","clarification"),
            ("Move the divider between Music Room and Guest Room 420 mm east and move the doors","unsupported"),
            ("Move the south exterior wall 420 mm east","unsupported"),
        ):
            reply=self.call(target,{"instruction":phrase})
            self.assertEqual(reply["kind"],kind)
            self.assertNotIn("review_token",reply)
        self.reject(target,{"instruction":"Move the divider between Music Room and Guest Room 1220 mm west"},422)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.call(at+"/history"),history)
        self.assertEqual(self.call(at+"/export/step?revision=3"),source)

    def test_pre_and_post_switch_cold_boundary(self):
        server=self.launch()
        pid,at,_=self.split()
        original_current=(self.store/pid/"current").read_bytes()
        old_step=self.call(at+"/export/step?revision=3")
        before=self.snapshot()
        # Production API never accepts interruption controls. These calls are
        # direct, isolated fault injection and use its real write code/fence.
        mutex=threading.RLock()
        key=b"private local fault key"
        preview=private_preview(self.store,pid,{"operation":MOVE},key,mutex)
        body={"operation":MOVE,"review_token":preview["review_token"]}
        with self.assertRaisesRegex(Interrupted,"before-pointer"):
            privileged_apply(self.store,pid,body,key,mutex,interrupt="before-pointer")
        self.assertEqual((self.store/pid/"current").read_bytes(),original_current)
        self.stop(server);fresh=self.launch()
        self.assertEqual(self.call(at)["revision"],3)
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[3,2,1])
        self.assertEqual(self.call(at+"/export/step"),old_step)
        self.reject(at+"?revision=4",None,404)
        self.reject(at+"/export/step?revision=4",None,404)
        # Retry with the same exact approval while R3 remains current. It
        # quarantines the invisible complete orphan before staging a new R4.
        with self.assertRaisesRegex(Interrupted,"after-pointer"):
            privileged_apply(self.store,pid,body,key,mutex,interrupt="after-pointer")
        self.stop(fresh);self.launch()
        self.assertEqual(self.call(at)["revision"],4)
        self.assertEqual(self.call(at+"/export/step?revision=3"),old_step)
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[4,3,2,1])
        for k,v in before.items():
            if "/revision-" in k:self.assertEqual(self.snapshot()[k],v)

if __name__=="__main__":unittest.main()
