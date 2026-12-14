"""Public signed five-room save with real restart, immutable V1 assets and exact CAD."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import threading
from unittest.mock import patch
import math
import unittest

import test_project_chat as harness
from test_north_split_review_http import BASE, create, draft
from test_dxf import read_step
from test_ifc import bounds,box,common_volume,volume
from urllib.error import HTTPError

class TestSplitSave(unittest.TestCase):
    for f in ("request","setUp","launch","call","reject","snapshot"):
        locals()[f]=getattr(harness.ProjectChatWorkflow,f)
    stop=staticmethod(harness.ProjectChatWorkflow.stop)

    def locked(self):
        born=create(self)
        at="/api/projects/"+born["id"]
        p=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        return at,p,draft(p)

    def test_cold_reopen_and_native_archives(self):
        server=self.launch()
        at,p,packet=self.locked()
        review=at+"/north-split-review";apply=review+"/apply"
        archived={(n,a):self.call(at+"/export/"+a+"?revision="+str(n))
                  for n in (1,2) for a in ("step","mesh","drawing-set")}
        archive=archive_subset(self.snapshot(),p["id"])
        (self.store/("0"*32)).mkdir()  # unrelated hex is not a UUID4 project
        (self.store/"00000000000040008000000000000000").write_text("not a project")
        (self.store/"unrelated").mkdir()
        self.assertEqual([r["id"] for r in self.call("/api/projects")["projects"]],[p["id"]])
        start=self.snapshot()
        # A complete preview can be discarded and independently reproduced without any writes.
        first=self.call(review,packet)
        self.assertTrue(first["review_token"]);self.assertFalse(first["committed"])
        self.assertEqual(self.snapshot(),start)
        out=self.call(review,packet)
        self.assertEqual(self.snapshot(),start)
        ticket=out["review_token"]
        self.reject(apply,{"draft":packet},422)
        self.reject(apply,{"draft":packet,"review_token":ticket},422)
        self.reject(apply,{"draft":packet,"review_token":ticket,"acknowledge_read_only":False},422)
        self.reject(apply,{"draft":packet,"review_token":ticket,"acknowledge_read_only":1},422)
        changed=deepcopy(packet);changed["rooms"][0]["door"]["center_mm"]+=25
        self.reject(apply,{"draft":changed,"review_token":ticket,"acknowledge_read_only":True},422)
        other,_,foreign=self.locked()
        self.reject(other+"/north-split-review/apply",{"draft":foreign,"review_token":ticket,"acknowledge_read_only":True},422)
        # In the original project, a valid HMAC bound to a different revision cannot apply.
        self.reject(apply,{"draft":{**packet,"revision":1},"review_token":ticket,"acknowledge_read_only":True},422)
        self.assertEqual(archive_subset(self.snapshot(),p["id"]),archive)
        active=self.call(apply,{"draft":packet,"review_token":ticket,"acknowledge_read_only":True})
        self.assertEqual((active["id"],active["revision"],active["checks"]["solids"]),(p["id"],3,21))
        self.assertIn((p["id"],3),[(r["id"],r["current_revision"]) for r in self.call("/api/projects")["projects"]])
        self.assertEqual(active["model"]["court"],p["model"]["court"])
        self.assertEqual(active["policy"],{"exterior_locked":True})
        self.reject(apply,{"draft":packet,"review_token":ticket,"acknowledge_read_only":True},422)
        self.reject(at+"/restore",{"revision":3,"target_revision":2},422)
        self.reject(at+"/export/dxf?revision=3",None,422)
        self.reject(at+"/drawings?revision=3",None,422)
        new_files=self.snapshot()
        self.stop(server);self.launch()
        r3=self.call(at)
        self.assertEqual(r3["model"],active["model"])
        self.assertEqual(self.snapshot(),new_files)
        self.assertEqual(archive_subset(self.snapshot(),p["id"]),archive)
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[3,2,1])
        self.assertEqual(self.call(at+"/chat")["turns"][-1]["operation"]["type"],"courtyard_north_split")
        for (n,a),before in archived.items():
            self.assertEqual(self.call(at+"/export/"+a+"?revision="+str(n)),before)
        svg=self.call(at+"/export/split-plan?revision=3")
        for item in (b"room_north_west",b"room_north_east",b"portal_north_west",b"portal_north_east"):
            self.assertIn(item,svg)
        self.assertTrue(self.call(at+"/export/glb?revision=3").startswith(b"glTF"))
        exact=read_step(self.call(at+"/export/step?revision=3"),self.folder)
        prior=read_step(archived[2,"step"],self.folder)
        self.assertEqual((len(prior),len(exact)),(20,21))
        key=lambda s:tuple(round(v,3) for v in bounds(s))
        current={key(s):s for s in exact}
        for s in prior:
            if key(s)==(4310,9100,0,11990,9290,3200):continue
            self.assertAlmostEqual(common_volume(s,current[key(s)]),volume(s),delta=1)
        for probe in ((5735,8900,15,6665,9470,2115),(9635,8900,15,10565,9470,2115),(5800,4500,-185,10500,7800,3300)):
            self.assertLess(math.fsum(common_volume(s,box(*probe)) for s in exact),1)
        self.assertEqual(self.snapshot(),new_files)

    def test_stale_rule_change_restart_and_parallel_approval(self):
        initial=self.launch()
        at,p,packet=self.locked()
        review=at+"/north-split-review"; apply=review+"/apply"
        old=self.call(review,packet)["review_token"]
        self.stop(initial);self.launch()
        frozen=self.snapshot()
        self.reject(apply,{"draft":packet,"review_token":old,"acknowledge_read_only":True},422)
        self.assertEqual(self.snapshot(),frozen)
        prior=self.store/p["id"]/"revision-1"; saved=prior.with_name("temporarily-hidden-r1")
        prior.rename(saved)
        self.reject(review,packet,422)
        saved.rename(prior)
        live=self.call(review,packet)["review_token"]
        unlocked=self.call(at+"/rules",{"revision":2,"exterior_locked":False})
        self.assertEqual(unlocked["revision"],3)
        frozen=self.snapshot()
        self.reject(apply,{"draft":packet,"review_token":live,"acknowledge_read_only":True},422)
        self.assertEqual(self.snapshot(),frozen)
        at,p,packet=self.locked()
        review=at+"/north-split-review";apply=review+"/apply"
        ticket=self.call(review,packet)["review_token"]
        archive=archive_subset(self.snapshot(),p["id"])
        def submit(_):
            try:return 201,self.call(apply,{"draft":packet,"review_token":ticket,"acknowledge_read_only":True})["revision"]
            except HTTPError as err:return err.code,None
        with ThreadPoolExecutor(max_workers=2) as workers:
            replies=sorted(workers.map(submit,(0,1)))
        self.assertEqual(replies,[(201,3),(422,None)])
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[3,2,1])
        self.assertEqual(archive_subset(self.snapshot(),p["id"]),archive)
        self.assertFalse(any(".north-split-" in name for name in self.snapshot()))

    def test_complete_orphan_keeps_prior_head_and_cannot_be_overwritten(self):
        from intake import InputError
        import north_split_save as save
        self.launch()
        at,p,packet=self.locked()
        pid=p["id"]
        archive=archive_subset(self.snapshot(),pid)
        old_step=self.call(at+"/export/step?revision=2")
        old_pdf=self.call(at+"/export/drawing-set?revision=2")
        key=b"test isolated signing key"
        lock=threading.RLock()
        token=save.token(key,save.source(self.store,pid,packet))
        request={"draft":packet,"review_token":token,"acknowledge_read_only":True}
        with patch.object(save.os,"replace",side_effect=OSError("Injected failure at current replacement")):
            with self.assertRaisesRegex(InputError,"old revision remains current"):
                save.apply(self.store,pid,request,key,lock)
        self.assertEqual(self.call(at)["revision"],2)
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[2,1])
        self.assertEqual(self.call(at+"/export/step"),old_step)
        self.assertEqual(self.call(at+"/export/drawing-set?revision=2"),old_pdf)
        self.reject(at+"?revision=3",None,404)
        complete=[n for n in self.snapshot() if n.startswith(pid+"/revision-3/")]
        self.assertEqual(sorted(n.rsplit("/",1)[1] for n in complete),
                         ["mesh.json","model.glb","model.step","plan-z1000.svg","revision.json"])
        frozen=self.snapshot()
        with self.assertRaisesRegex(InputError,"Cannot overwrite"):
            save.apply(self.store,pid,request,key,lock)
        self.assertEqual(self.snapshot(),frozen)
        self.assertEqual(archive_subset(self.snapshot(),pid),archive)

    def test_second_size_door_svg_labels_follow_native_walk(self):
        from xml.etree import ElementTree as ET
        from north_split_review import eligible,prepare,native_review
        from north_split_save import plan_svg
        from courtyard_ring import parse_brief, METHOD
        b=BASE.replace("16.3 m east-west by 12.3 m","14.6 m east-west by 13.2 m").replace(
          "4.7 m by 3.3 m","4.1 m by 3.4 m").replace("walk 1.3 m","walk 1.25 m").replace("190 mm thick","180 mm thick")
        doc={"id":"123456789abc4ade8f0123456789abcd","revision":2,"source":{"kind":"brief","method":METHOD},
             "model":parse_brief(b),"policy":{"exterior_locked":True}}
        draft={"revision":2,"fingerprint":eligible(doc)[1],"divider":{"center_mm":7300,"thickness_mm":170},
               "rooms":[{"name":name,"door":{"center_mm":x,"clear_width_mm":w,"height_mm":h,"sill_mm":0}}
                        for name,x,w,h in (("Art Room",5600,870,2220),("Garden Room",9090,1100,2090))]}
        from project_library import _MAX_ENTRIES
        self.assertIsNone(eligible({**doc,"revision":_MAX_ENTRIES}))
        report,_=native_review(*prepare(doc,draft))
        graph=report["graph"]
        walk=next(b for b in graph["circulation"]["bands"] if b["id"]=="walk_north")["rect_mm"]
        self.assertGreater(walk[1],8790-750)
        tree=ET.fromstring(plan_svg(report,3))
        for p in (p for p in graph["portals"] if p["host"]=="walk_wall_north"):
            label=next(n for n in tree.iter() if n.get("id")==p["id"])
            a,b=p["station_mm"]
            self.assertEqual(float(label.attrib["x"]),(a+b)/2)
            y=-float(label.attrib["y"])
            self.assertLess(walk[1],y)
            self.assertLess(y,walk[3])
            self.assertNotAlmostEqual(y,(8790+8920)/2)
            self.assertLess(float(label.attrib["font-size"])*len(label.text),b-a)

def archive_subset(data,pid):
    return {name:value for name,value in data.items()
            if name.startswith((pid+"/revision-1/",pid+"/revision-2/"))}
