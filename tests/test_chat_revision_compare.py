"""Actual HTTP chat-history comparisons against independently measured STEP."""
import unittest

from test_dxf import read_step
import test_courtyard_authoring_intake as authoring
import test_ifc as cad
import test_project_chat as chat

BRIEF=("Rectangular shell 8.15 m by 5.34 m; walls 200 mm thick and 3.14 m high; "
       "slab 182 mm thick; door D31 on south wall, center 2.18 m, width 912 mm, "
       "height 2100 mm, sill 0 mm; window W42 on east wall, center 3.05 m, "
       "width 1135 mm, height 1110 mm, sill 845 mm")
FRAME={"approach_side":"north","approach_basis":"assumed","occupants":None,"measurement_basis":"concept"}
NO_RULES={"exterior_locked":None,"added_locks":[],"removed_locks":[],"brief_fields":[]}


class ChatRevisionCompare(unittest.TestCase):
    request=chat.ProjectChatWorkflow.request
    setUp=chat.ProjectChatWorkflow.setUp
    launch=chat.ProjectChatWorkflow.launch
    stop=staticmethod(chat.ProjectChatWorkflow.stop)
    call=chat.ProjectChatWorkflow.call
    reject=chat.ProjectChatWorkflow.reject
    snapshot=chat.ProjectChatWorkflow.snapshot

    def point(self):
        return self.snapshot(),tuple(sorted(str(p.relative_to(self.store)) for p in self.store.rglob("*")))

    def create(self):
        project=self.call("/api/projects/from-brief",{"brief":BRIEF})
        return "/api/projects/"+project["id"]

    def signed_move(self,at,delta):
        values={"revision":1,"instruction":f"Move D31 {delta} mm east"}
        draft=self.call(at+"/chat/propose",values)
        result=self.call(at+"/chat/apply",{**values,"proposal_token":draft["proposal_token"]})
        self.assertEqual(result["revision"],2)
        return draft["proposal_token"]

    def answer(self,at,now,left,right,instruction=None):
        if instruction is None:
            instruction=f"Compare revision {left} to revision {right}."
        out=self.call(at+"/chat/propose",{"revision":now,"instruction":instruction})
        self.assertEqual(set(out),{"kind","id","revision","from_revision","to_revision","committed",
                                   "totals","affected_layers","recorded_changes"})
        self.assertEqual((out["kind"],out["id"],out["revision"],out["from_revision"],out["to_revision"],out["committed"]),
                         ("revision_compare_answer",at.rsplit("/",1)[1],now,left,right,False))
        exact=self.call(at+f"/compare?from_revision={left}&to_revision={right}")
        self.assertEqual(out["totals"],exact["totals"])
        self.assertEqual(out["affected_layers"],sum(x["status"]!="unchanged" for x in exact["layers"]))
        return out,exact

    def exact_delta(self,before,after,expected):
        old=read_step(before,self.folder); new=read_step(after,self.folder)
        self.assertEqual((len(old),len(new)),(5,5))
        self.assertTrue(all(cad.BRepCheck_Analyzer(s,True).IsValid() for s in old+new))
        after_by={tuple(round(x,3) for x in cad.bounds(s)):s for s in new}
        changed=[]
        for a in old:
            where=tuple(round(x,3) for x in cad.bounds(a))
            b=after_by[where]
            common=cad.common_volume(a,b)
            forward,reversed=(cad.volume(s)-common for s in (a,b))
            if forward>1 or reversed>1:
                changed.append(where)
                self.assertAlmostEqual(forward,expected,delta=1)
                self.assertAlmostEqual(reversed,expected,delta=1)
        self.assertEqual(changed,[(0,0,0,8150,200,3140)])

    def test_shell_pin_project_isolation_rules_and_exact_native_delta(self):
        self.launch()
        a,b=self.create(),self.create()
        self.assertNotEqual(a,b)
        step=lambda at,r:self.call(at+f"/export/step?revision={r}")
        pdf=lambda at,r:self.call(at+f"/export/pdf?revision={r}")
        saved={(at,fmt):fn(at,1) for at in (a,b) for fmt,fn in (("step",step),("pdf",pdf))}
        signed_token=self.signed_move(a,300)
        self.signed_move(b,100)
        for at in (a,b):
            lock=self.call(at+"/rules",{"revision":2,"exterior_locked":True})
            self.assertEqual(lock["revision"],3)
        self.exact_delta(saved[(a,"step")],step(a,2),126000000)
        self.exact_delta(saved[(b,"step")],step(b,2),42000000)
        start=self.point()
        chat_state=[self.call(p+"/chat") for p in (a,b)]
        history=[self.call(p+"/history") for p in (a,b)]
        since,native=self.answer(a,3,1,3,"  wHAt changed since revision 1?  ")
        self.assertEqual(since["affected_layers"],1)
        self.assertEqual((since["totals"]["added_mm3"],since["totals"]["removed_mm3"]),(126000000,126000000))
        self.assertEqual([x["layer"] for x in native["layers"] if x["status"]!="unchanged"],["south"])
        self.assertEqual(since["recorded_changes"],{**NO_RULES,"exterior_locked":{"from":False,"to":True}})
        explicit,_=self.answer(a,3,1,2)
        self.assertEqual(explicit["totals"],since["totals"])
        self.assertEqual(explicit["recorded_changes"],NO_RULES)
        other,_=self.answer(b,3,1,3,"What changed since revision 1?")
        self.assertEqual((other["affected_layers"],other["totals"]["added_mm3"],other["totals"]["removed_mm3"]),
                         (1,42000000,42000000))
        policy,_=self.answer(a,3,2,3)
        self.assertEqual((policy["affected_layers"],policy["totals"]["added_mm3"],policy["totals"]["removed_mm3"]),(0,0,0))
        self.assertEqual(policy["recorded_changes"],{**NO_RULES,"exterior_locked":{"from":False,"to":True}})
        for command,rev,status in [
            ("What changed last time?",3,422),
            ("What changed since revision 1 and undo it?",3,422),
            ("Compare revision 1 to revision 3; then move D31 20 mm east",3,422),
            ("Compare revision 9 to revision 10",3,422),
            ("Compare revision 3 to revision 1",3,422),
            ("Compare revision 2 to revision 2",3,422),
            ("What changed since revision ３?",3,422),
            ("What changed since revision 1?",2,409),
        ]:
            with self.subTest(instruction=command):
                self.reject(a+"/chat/propose",{"revision":rev,"instruction":command},status)
        for token in ("0"*64,signed_token):
            self.reject(a+"/chat/apply",{"revision":3,"instruction":"Compare revision 1 to revision 3",
                                         "proposal_token":token},422)
        self.assertEqual(self.point(),start)
        self.assertEqual([self.call(p+"/chat") for p in (a,b)],chat_state)
        self.assertEqual([self.call(p+"/history") for p in (a,b)],history)

        newest=self.call(a+"/context",{"revision":3,"context":FRAME})
        self.assertEqual(newest["revision"],4)
        state=self.point()
        pinned=self.call(a+f"/compare?from_revision={since['from_revision']}&to_revision={since['to_revision']}")
        self.assertEqual(pinned,native)
        fixed,_=self.answer(a,4,1,3)
        self.assertEqual({**since,"revision":4},fixed)
        brief,_=self.answer(a,4,3,4)
        self.assertEqual((brief["affected_layers"],brief["totals"]["added_mm3"],brief["totals"]["removed_mm3"]),(0,0,0))
        self.assertIsNone(brief["recorded_changes"]["exterior_locked"])
        self.assertCountEqual(brief["recorded_changes"]["brief_fields"],["approach_side","approach_basis"])
        for p in (a,b):
            self.assertEqual((step(p,1),pdf(p,1)),(saved[(p,"step")],saved[(p,"pdf")]))
        self.assertEqual(self.point(),state)
        # Simulate a missing historical manifest, without changing the head.
        # The request must not fall back to latest or create a replacement.
        version=self.store/a.rsplit("/",1)[1]/"revision-2"
        held=self.folder/"temporarily-missing-version"
        version.rename(held)
        try:
            absent=self.point()
            self.reject(a+"/chat/propose",{"revision":4,"instruction":"Compare revision 1 to revision 2"},404)
            self.assertEqual(self.point(),absent)
        finally:
            held.rename(version)
        self.assertEqual(self.point(),state)

    def test_courtyard_direct_rules_are_net_endpoint_changes_and_design_schedule_is_retained(self):
        self.launch()
        body=authoring.request_for(authoring.DATA[0])
        review=self.call(authoring.PREVIEW,body)["review_token"]
        item=self.call(authoring.CREATE,{**body,"review_token":review})
        a="/api/projects/"+item["id"]
        n={"kind":"layer","id":"outside_north"}
        s={"kind":"layer","id":"outside_south"}
        for revision,target,locked in [(1,n,True),(2,n,False),(3,s,True)]:
            result=self.call(a+"/layer-locks",{"revision":revision,"target":target,"locked":locked})
            self.assertEqual(result["revision"],revision+1)
        frozen=self.point()
        net,details=self.answer(a,4,1,4)
        self.assertEqual(net["recorded_changes"],{**NO_RULES,"added_locks":[s]})
        self.assertEqual(net["affected_layers"],0)
        self.assertIn("rooms",details["schedule"])
        self.assertIn("openings",details["schedule"])
        switched,_=self.answer(a,4,2,4)
        self.assertEqual(switched["recorded_changes"],{**NO_RULES,"added_locks":[s],"removed_locks":[n]})
        self.assertEqual(switched["affected_layers"],0)
        self.assertEqual(self.point(),frozen)
