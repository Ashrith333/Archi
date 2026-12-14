"""Signed interior CAD addition using independent source and STEP truth."""
import unittest

import test_dxf_shell_review as shell
import test_ifc as native
import test_project_chat as harness
from test_dxf import read_step

TEXT="Add interior partition P67 along x, centerline 3200 mm, start 1800 mm, end 6100 mm, thickness 120 mm, height 2450 mm"
ROW={"id":"P67","axis":"x","centerline":3200,"start":1800,"end":6100,"thickness":120,"height":2450}
EXISTING={"id":"P09","axis":"y","start":2100,"end":4800,"centerline":7250,"thickness":110,"height":2380}
VOLUME=1_264_200_000


class InteriorPartitionChat(unittest.TestCase):
    setUp=harness.ProjectChatWorkflow.setUp
    launch=harness.ProjectChatWorkflow.launch
    stop=staticmethod(harness.ProjectChatWorkflow.stop)
    request=harness.ProjectChatWorkflow.request
    call=harness.ProjectChatWorkflow.call
    snapshot=harness.ProjectChatWorkflow.snapshot
    reject=harness.ProjectChatWorkflow.reject

    def dxf(self):
        opts=shell.body()
        review=self.call("/api/dxf-shell/preview",opts)
        made=self.call("/api/projects/from-dxf-shell-review",{**opts,"review_token":review["review_token"]})
        self.assertTrue(made["project_features"]["interior_partition_chat"])
        self.assertTrue(made["policy"]["exterior_locked"])
        return "/api/projects/"+made["id"]

    def step(self,at,n):
        raw=self.call(at+f"/export/step?revision={n}")
        return raw,{tuple(round(v,4) for v in native.bounds(s)):s for s in read_step(raw,self.folder)}

    def test_fixed_exterior_native_volume_and_immutable_history(self):
        server=self.launch()
        at,other=self.dxf(),self.dxf()
        self.call(other+"/partitions",{"revision":1,"partition":EXISTING})
        prepared=self.call(at+"/partitions",{"revision":1,"partition":EXISTING})
        self.assertEqual(prepared["revision"],2)
        source=self.call(at)["source"]
        old_step,old=self.step(at,2)
        self.assertEqual(len(old),6)
        old_pdf=self.call(at+"/export/pdf?revision=2")
        req={"revision":2,"instruction":TEXT}
        frozen=self.snapshot()
        first=self.call(at+"/chat/propose",req)
        self.assertEqual(first["operation"],{"type":"partition_add","partition_id":"P67","partition":ROW,"origin":"chat"})
        self.assertEqual((first["committed"],first["preview"]["layer_id"]),(False,"partition_p67"))
        change=first["preview"]["change"]
        self.assertEqual((change["added_mm3"],change["removed_mm3"]),(VOLUME,0))
        self.assertEqual(self.call(at+"/chat")["current_revision"],2)
        approved={**req,"proposal_token":first["proposal_token"]}
        self.reject(other+"/chat/apply",approved,422)
        self.reject(at+"/chat/apply",{**approved,"instruction":TEXT+"."},422)
        self.reject(at+"/chat/apply",{**approved,"proposal_token":"0"*64},422)
        for bad in (
            TEXT.replace("P67","P09"),TEXT.replace("P67","D67"),TEXT.replace("along x","along z"),
            TEXT.replace("3200 mm","3200"), TEXT.replace("3200","130"),
            TEXT.replace("1800","100"),TEXT.replace("6100","10500"),TEXT.replace("6100","7250"),
            TEXT.replace("6100","1720"),TEXT.replace("2450","3026"),TEXT.replace("120","0"),
            TEXT+"; "+TEXT.replace("P67","P68"),TEXT+" with a door",TEXT+" and move D11",
            TEXT.replace("1800 mm","1.8 m"),TEXT.replace("centerline 3200 mm, ",""),
            "Don't "+TEXT.lower(),TEXT.replace("start 1800","start 7305").replace("end 6100","end 9000"),
        ):
            with self.subTest(bad=bad):
                self.reject(at+"/chat/propose",{**req,"instruction":bad},422)
        self.assertEqual(self.snapshot(),frozen)
        # Any intervening approved revision invalidates that review; the lock is never touched.
        context={"approach_side":"east","approach_basis":"assumed","occupants":None,"measurement_basis":"user_reference"}
        updated=self.call(at+"/context",{"revision":2,"context":context})
        self.assertTrue(updated["policy"]["exterior_locked"])
        self.reject(at+"/chat/apply",approved,409)
        self.assertEqual(self.call(at)["revision"],3)
        now={**req,"revision":3}
        proof={**now,"proposal_token":self.call(at+"/chat/propose",now)["proposal_token"]}
        before=self.snapshot()
        self.stop(server)
        self.launch()
        self.reject(at+"/chat/apply",proof,422)
        self.assertEqual(self.snapshot(),before)
        proof={**now,"proposal_token":self.call(at+"/chat/propose",now)["proposal_token"]}
        saved=self.call(at+"/chat/apply",proof)
        self.assertEqual((saved["revision"],saved["policy"],saved["source"],saved["design_context"]),
                         (4,{"exterior_locked":True},source,context))
        self.assertEqual(saved["model"]["partitions"],[EXISTING,ROW])
        self.assertEqual(saved["model"]["openings"],[])
        _,new=self.step(at,4)
        self.assertEqual(len(new),7)
        key=(1800,3140,0,6100,3260,2450)
        truth=native.box(*key)
        shaped=new.pop(key)
        self.assertTrue(native.BRepCheck_Analyzer(shaped,True).IsValid())
        self.assertAlmostEqual(native.volume(shaped),VOLUME,delta=1)
        self.assertAlmostEqual(native.common_volume(shaped,truth),VOLUME,delta=1)
        self.assertEqual(new.keys(),old.keys())
        for coords,a in old.items():
            b=new[coords]
            self.assertTrue(native.BRepCheck_Analyzer(b,True).IsValid())
            self.assertAlmostEqual(native.common_volume(a,b),native.volume(a),delta=1)
            self.assertAlmostEqual(native.volume(a),native.volume(b),delta=1)
        receipt=self.call(at+"/compare?from_revision=2&to_revision=4")
        self.assertEqual([(r["layer"],r["status"]) for r in receipt["layers"] if r["status"]!="unchanged"],
                         [("partition_p67","added")])
        self.assertEqual(self.call(at+"/export/step?revision=2"),old_step)
        self.assertEqual(self.call(at+"/export/pdf?revision=2"),old_pdf)
        self.assertNotIn(TEXT,(self.store/saved["id"]/"revision-4"/"revision.json").read_text())
        self.reject(at+"/chat/apply",proof,409)
        # A locked exterior permits restoring the older compatible envelope.
        restored=self.call(at+"/restore",{"revision":2})
        self.assertEqual((restored["revision"],restored["model"]["partitions"],restored["policy"]),
                         (5,[EXISTING],{"exterior_locked":True}))
        frozen=self.snapshot()
        self.reject(at+"/chat/propose",{**req,"revision":5},422)
        self.reject(at+"/partitions",{"revision":5,"partition":ROW},422)
        self.assertEqual(self.snapshot(),frozen)
        self.assertEqual(self.call(at+"?revision=4")["model"]["partitions"][-1],ROW)
        self.assertEqual(self.call(at)["source"],source)


    def test_written_brief_y_axis_keeps_preexisting_exterior_openings(self):
        self.launch()
        item=self.call("/api/projects/from-brief",{"brief":harness.BRIEF})
        self.assertTrue(item["project_features"]["interior_partition_chat"])
        at="/api/projects/"+item["id"]
        self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        source=self.call(at)["source"]
        request={"revision":2,"instruction":"Add interior partition P45 along y, centreline 4300 mm, start 1000 mm, end 3850 mm, width 113 mm, height 2120 mm"}
        dry=self.call(at+"/chat/propose",request)
        self.assertEqual((dry["preview"]["layer_id"],dry["preview"]["change"]["removed_mm3"]),("partition_p45",0))
        volume=682_746_000
        self.assertEqual((3850-1000)*113*2120,volume)
        saved=self.call(at+"/chat/apply",{**request,"proposal_token":dry["proposal_token"]})
        self.assertEqual((saved["revision"],saved["source"],saved["policy"],saved["model"]["openings"]),
                         (3,source,{"exterior_locked":True},item["model"]["openings"]))
        _,native_parts=self.step(at,3)
        target=native_parts[(4243.5,1000,0,4356.5,3850,2120)]
        self.assertAlmostEqual(native.volume(target),volume,delta=1)
        check=self.call(at+"/compare?from_revision=1&to_revision=3")
        self.assertEqual([r["layer"] for r in check["layers"] if r["status"]!="unchanged"],["partition_p45"])
