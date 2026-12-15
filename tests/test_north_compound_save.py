"""One pointer publication for two steps, through native authority and local HTTP."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier,RLock
import json
import unittest

from courtyard_local_authority import Interrupted,PENDING_PATH,recover
from intake import InputError
import north_compound_save as coupled
import test_north_composer_http as harness
from test_north_compound_review import PHRASE,REACHABLE
from test_north_split_review_http import create,draft

KEY=b"synthesized V40 test fixture key"


class TestNorthCompoundSave(unittest.TestCase):
    for name in ("setUp","request","call","reject","snapshot","split","launch"):
        locals()[name]=getattr(harness.TestNorthComposer,name)
    stop=staticmethod(harness.TestNorthComposer.stop)

    def fixture(self):
        initial=create(self,REACHABLE);pid=initial["id"];at="/api/projects/"+pid
        locked=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        body=draft(locked); preview=self.call(at+"/north-split-review",body)
        head=self.call(at+"/north-split-review/apply",{"draft":body,"review_token":preview["review_token"],
                       "acknowledge_read_only":True})
        self.assertEqual(head["revision"],3)
        return pid,at,head

    def archive(self,at):
        return {kind:self.call(at+"/export/"+kind+"?revision=3") for kind in ("step","glb","split-plan")}

    def before_files(self):
        return {k:v for k,v in self.snapshot().items() if "/revision-" in k}

    def check_archive(self,at,old,bytes_before):
        self.assertEqual(self.archive(at),old)
        found=self.snapshot()
        self.assertEqual({k:found[k] for k in bytes_before},bytes_before)

    def packet(self,review):
        return {k:review[k] for k in ("operation","review_token")}

    def assert_compound(self,at):
        live=self.call(at)
        self.assertEqual((live["revision"],live["current_revision"]),(4,4))
        self.assertEqual(live["operation"]["type"],"courtyard_north_compound_width_center")
        self.assertEqual(live["project_features"]["north_divider_moves_remaining"],7)
        self.assertEqual(live["project_features"]["north_walk_door_moves_remaining"],0)
        p={x["id"]:x for x in live["model"]["portals"]}
        self.assertEqual(p["portal_north_west"]["station_mm"],[3750,4680])
        self.assertEqual(p["portal_north_east"]["station_mm"],[9635,10565])
        rooms={x["id"]:x for x in live["model"]["rooms"]}
        self.assertEqual(rooms["room_north_west"]["rect_mm"],[190,9290,8240,12110])
        self.assertEqual([x["revision"] for x in self.call(at+"/history")["revisions"]],[4,3,2,1])
        return live

    def test_http_prepare_tamper_no_write_commit_and_legacy_readers(self):
        self.launch(True)
        pid,at,_=self.fixture()
        self.assertTrue(self.call(at)["project_features"]["north_compound_save"])
        old=self.archive(at);before_files=self.before_files();before=self.snapshot()
        ask={"base_revision":3,"instruction":PHRASE}
        url=at+"/north-compound"
        read=self.call(at+"/north-edit-chat/propose",ask)
        self.assertNotIn("review_token",read)
        approved=self.call(url+"/prepare",ask)
        self.assertEqual(approved["review"],read["result"])
        self.assertEqual(approved["operation"],{"type":"courtyard_north_compound_width_center","base_revision":3,
                         "room":"room_north_west","target_width_mm":8050})
        self.assertEqual(self.snapshot(),before)
        packet=self.packet(approved)
        for tamper in ({**packet,"review_token":"0"*64},
                       {**packet,"operation":{**packet["operation"],"target_width_mm":8052}},
                       {**packet,"operation":{**packet["operation"],"opening":"portal_north_east"}}):
            self.reject(url+"/apply",tamper,422)
        self.reject(at+"/five-room-door/apply",packet,422)
        self.reject(at+"/five-room-divider/apply",packet,422)
        self.assertEqual(self.snapshot(),before)
        committed=self.call(url+"/apply",packet)
        self.assertEqual(committed["revision"],4)
        self.assert_compound(at)
        new=self.call(at+"/export/step?revision=4")
        self.assertNotEqual(new,old["step"])
        self.check_archive(at,old,before_files)
        now=self.snapshot()
        self.reject(url+"/apply",packet,422)
        self.reject(url+"/prepare",ask,422)
        self.reject(at+"/five-room-door/propose",{"operation":{"type":"courtyard_north_walk_door_move",
                    "base_revision":4,"opening":"portal_north_east","delta_mm":100}},422)
        comparison=self.call(at+"/north-edit-chat/propose",{"base_revision":4,"instruction":"What changed since revision 3?"})["result"]
        self.assertEqual(comparison["divider"]["delta_mm"],200)
        self.assertEqual([p["delta_mm"] for p in comparison["doors"]],[-1985,0])
        mark=self.call(at+"/north-milestones")["revisions"][0]
        self.assertEqual(mark["revision"],4)
        checklist=at+"/north-checklist"
        r4,r3=self.call(checklist)["revisions"]
        self.assertEqual(r4["pin"],mark["pin"])
        template=json.dumps({"schema":"archi-studio-review","version":1,"checks":[
            {"id":"recorded_exterior_court_match"},{"id":"min_north_room_width","minimum_mm":7800}]})
        valid=self.call("/api/north-checklist/template",{"template_json":template})
        measured=self.call(checklist,{"selected":r4,"baseline":r3,"template_json":template,
                                    "template_fingerprint":valid["template_fingerprint"]})
        self.assertEqual([q["status"] for q in measured["results"]],["pass","fail"])
        self.assertEqual(self.snapshot(),now)
        stable_model=self.before_files()
        label={"title":"Both North changes","rationale":"One reviewed saved revision."}
        row=self.call(at+"/north-milestones",{"revision":4,"pin":mark["pin"],"version":mark["version"],
                                             "milestone":label})["row"]
        self.assertEqual(row["milestone"],label)
        self.assertEqual(self.before_files(),stable_model)
        single=self.call(at+"/five-room-divider/propose",{"operation":{
            "type":"courtyard_north_divider_move","base_revision":4,"delta_mm":30}})
        r5=self.call(at+"/five-room-divider/apply",{k:single[k] for k in ("operation","review_token")})
        self.assertEqual((r5["revision"],r5["project_features"]["north_divider_moves_remaining"]),(5,6))
        self.assertEqual(self.call(at+"/export/step?revision=4"),new)
        self.assertEqual(next(r for r in self.call(at+"/north-milestones")["revisions"] if r["revision"]==4),row)
        self.check_archive(at,old,before_files)

    def test_before_pointer_fault_exposes_neither_step_and_after_pointer_exposes_both(self):
        self.launch(True)
        ask={"base_revision":3,"instruction":PHRASE}
        for cut in ("before-pointer","after-pointer"):
            with self.subTest(cut=cut):
                pid,at,original=self.fixture()
                old=self.archive(at);before_files=self.before_files()
                lock=RLock();approval=coupled.prepare(self.store,pid,ask,KEY,lock)
                packet=self.packet(approval);folder=self.store/pid
                with self.assertRaisesRegex(Interrupted,cut):coupled.apply(self.store,pid,packet,KEY,lock,interrupt=cut)
                self.assertTrue((folder/PENDING_PATH).is_file())
                if cut=="before-pointer":
                    self.assertEqual(self.call(at)["model"],original["model"])
                    self.assertEqual(self.call(at)["revision"],3)
                    self.reject(at+"/export/step?revision=4",None,404)
                    self.assertEqual(recover(self.store,pid) if (folder/"current").read_bytes().startswith(b"{")
                                     else self.recover_initial(pid),"old-kept")
                    self.assertEqual(coupled.apply(self.store,pid,packet,KEY,lock),4)
                else:
                    self.assert_compound(at)
                    self.assertEqual(recover(self.store,pid),"new-kept")
                self.assertFalse((folder/PENDING_PATH).exists())
                self.assert_compound(at)
                self.check_archive(at,old,before_files)
                with self.assertRaises(InputError):coupled.apply(self.store,pid,packet,KEY,lock)

    def recover_initial(self,pid):
        from courtyard_local_authority import recover_locked,writer
        from five_room_divider_save import source_reference
        with writer(self.store,pid) as folder:
            return recover_locked(folder,pid,read=source_reference)

    def test_same_token_concurrent_and_foreign_retries_never_double_publish(self):
        self.launch(True)
        pid,at,_=self.fixture();foreign,foreign_at,_=self.fixture()
        ask={"base_revision":3,"instruction":PHRASE};lock=RLock()
        packet=self.packet(coupled.prepare(self.store,pid,ask,KEY,lock))
        old=self.snapshot()
        with self.assertRaises(InputError):coupled.apply(self.store,foreign,packet,KEY,lock)
        self.assertEqual(self.snapshot(),old)
        gate=Barrier(2)
        def submit(_):
            gate.wait(timeout=10)
            try:return coupled.apply(self.store,pid,packet,KEY,lock)
            except InputError:return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            answers=list(pool.map(submit,(1,2)))
        self.assertEqual(answers.count(4),1)
        self.assertEqual(answers.count(None),1)
        self.assert_compound(at)
        self.assertEqual(self.call(foreign_at)["revision"],3)
        self.assertFalse((self.store/pid/"revision-5").exists())
