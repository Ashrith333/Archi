"""Actual chat transaction for one exact exterior concept door void."""
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from test_dxf import read_step
import test_dxf_shell_review as shell
import test_ifc as native
import test_project_chat as workflow

BRIEF=("Rectangular shell 9.36 m by 6.73 m; walls 193 mm thick and 3.16 m high; slab 181 mm thick; "
       "door D11 on south wall, center 2.28 m, width 920 mm, height 2050 mm, sill 0 mm; "
       "window W22 on north wall, center 6.18 m, width 1140 mm, height 1140 mm, sill 980 mm")
TEXT="Add door D62 on the north wall, center 4100 mm, width 925 mm, height 2140 mm, sill 0 mm"
APERTURE={"id":"D62","wall":"north","center":4100,"width":925,"height":2140,"base":0}
PART={"id":"P58","axis":"y","start":1150,"end":4790,"centerline":4610,"thickness":127,
      "height":2750,"doorway":{"id":"D43","center":2622,"width":901,"height":2129}}

class DoorAperture(unittest.TestCase):
    setUp=workflow.ProjectChatWorkflow.setUp
    launch=workflow.ProjectChatWorkflow.launch
    stop=staticmethod(workflow.ProjectChatWorkflow.stop)
    request=workflow.ProjectChatWorkflow.request
    call=workflow.ProjectChatWorkflow.call
    snapshot=workflow.ProjectChatWorkflow.snapshot
    reject=workflow.ProjectChatWorkflow.reject

    def project(self):
        there=self.call("/api/projects/from-brief",{"brief":BRIEF})
        self.assertTrue(there["project_features"]["door_aperture_add"])
        return "/api/projects/"+there["id"]

    def transaction(self,at,revision,text=TEXT):
        body={"revision":revision,"instruction":text}
        proposal=self.call(at+"/chat/propose",body)
        self.assertFalse(proposal["committed"])
        return proposal,{**body,"proposal_token":proposal["proposal_token"]}

    def native_delta(self,old_step,new_step,thickness,length,depth,height,center=4100):
        expected_volume={193:382043500,127:251396500}[thickness]
        self.assertEqual(925*2140*thickness,expected_volume)
        old,new=(read_step(raw,self.folder) for raw in (old_step,new_step))
        self.assertEqual(len(old),len(new))
        sizes={tuple(round(x,3) for x in native.bounds(s)):s for s in new}
        expected=(0,depth-thickness,0,length,depth,height)
        cutter=native.box(center-462.5,depth-thickness,0,center+462.5,depth,2140)
        visited=[]
        for a in old:
            key=tuple(round(x,3) for x in native.bounds(a))
            b=sizes[key]
            common=native.common_volume(a,b)
            self.assertTrue(native.BRepCheck_Analyzer(a,True).IsValid())
            self.assertTrue(native.BRepCheck_Analyzer(b,True).IsValid())
            self.assertAlmostEqual(native.volume(b)-common,0,delta=1)
            self.assertAlmostEqual(native.volume(a)-common,expected_volume if key==expected else 0,delta=1)
            if key==expected:
                self.assertAlmostEqual(native.common_volume(a,cutter),expected_volume,delta=1)
                self.assertAlmostEqual(native.common_volume(b,cutter),0,delta=1)
                visited.append(key)
        self.assertEqual(visited,[expected])

    def test_signed_shell_cancel_stale_collision_restore_and_native_delta(self):
        server=self.launch()
        at,other=self.project(),self.project()
        p=self.call(at+"/partitions",{"revision":1,"partition":PART})
        self.assertEqual(p["revision"],2)
        frame={"approach_side":"east","approach_basis":"assumed","occupants":None,"measurement_basis":"concept"}
        self.assertEqual(self.call(at+"/context",{"revision":2,"context":frame})["revision"],3)
        old=self.call(at)
        step=self.call(at+"/export/step?revision=3")
        pdf=self.call(at+"/export/pdf?revision=3")
        hold=self.snapshot()
        proposed,claim=self.transaction(at,3)
        self.assertEqual(proposed["operation"],{"type":"door_aperture_add","aperture":APERTURE,"origin":"chat"})
        host=proposed["preview"]
        self.assertEqual((host["base_revision"],host["layer_id"],host["change"]["added_mm3"]),(3,"north",0))
        self.assertAlmostEqual(host["change"]["removed_mm3"],925*2140*193,delta=.01)
        self.assertTrue(any("No door leaf" in warning for warning in proposed["warnings"]))
        self.assertEqual(self.snapshot(),hold)
        self.assertEqual(self.call(at+"/chat")["current_revision"],3)
        self.reject(other+"/chat/apply",{**claim,"revision":1},422)
        self.reject(at+"/chat/apply",{**claim,"instruction":TEXT+"."},422)
        self.reject(at+"/chat/apply",{**claim,"proposal_token":"0"*64},422)

        for bad in (
            TEXT.replace("D62","D11"),TEXT.replace("D62","D43"),TEXT.replace("D62","W62"),
            TEXT.replace("4100","350"),TEXT.replace("4100","9330"),TEXT.replace("4100","6180"),
            TEXT.replace("4100","5147.5"), # this aperture would touch W22's left jamb x=5610
            TEXT.replace("2140","3160"),TEXT.replace("925","0"),TEXT.replace("sill 0","sill 45"),
            TEXT.removesuffix(", sill 0 mm"),TEXT.replace("4100 mm","4.1 m"),
            TEXT.replace("north","northeast"),TEXT.replace("north wall","interior partition"),
            TEXT+"; "+TEXT.replace("D62","D63"),
            TEXT+" and move D11 50 mm east",TEXT+" if safe",TEXT.replace("door","doors"),
            "Don't "+TEXT.lower(),TEXT.replace("4100","0.000001"),
        ):
            with self.subTest(bad=bad):
                self.reject(at+"/chat/propose",{"revision":3,"instruction":bad},422)
        self.assertEqual(self.snapshot(),hold)

        # Lock from another client while a review is outstanding; it becomes stale.
        self.assertTrue(self.call(at+"/rules",{"revision":3,"exterior_locked":True})["policy"]["exterior_locked"])
        locked=self.snapshot()
        self.reject(at+"/chat/apply",claim,409)
        self.reject(at+"/chat/propose",{"revision":4,"instruction":TEXT},422)
        self.assertEqual(self.snapshot(),locked)
        self.assertFalse(self.call(at+"/rules",{"revision":4,"exterior_locked":False})["policy"]["exterior_locked"])
        # A fresh reviewed proposal still cannot be replayed across a service restart.
        _,confirm=self.transaction(at,5)
        frozen=self.snapshot()
        self.stop(server)
        self.launch()
        self.reject(at+"/chat/apply",confirm,422)
        self.assertEqual(self.snapshot(),frozen)
        _,confirm=self.transaction(at,5)
        created=self.call(at+"/chat/apply",confirm)
        self.assertEqual((created["id"],created["revision"]),(old["id"],6))
        self.assertEqual(created["model"]["openings"],old["model"]["openings"]+[APERTURE])
        self.assertEqual(created["model"]["partitions"],old["model"]["partitions"])
        self.assertEqual((created["design_context"],created["source"]),(old["design_context"],old["source"]))
        self.assertEqual(self.call(at+"/history")["revisions"][0]["operation"],"door_aperture_add")
        self.assertIn("D62",self.call(at+"/chat")["turns"][-1]["summary"])
        self.assertEqual(self.call(at+"/export/step?revision=3"),step)
        self.assertEqual(self.call(at+"/export/pdf?revision=3"),pdf)
        self.native_delta(step,self.call(at+"/export/step?revision=6"),193,9360,6730,3160)
        manifest=(self.store/old["id"]/"revision-6"/"revision.json").read_text()
        for forbidden in (TEXT,confirm["proposal_token"]):
            self.assertNotIn(forbidden,manifest)
        frozen=self.snapshot()
        self.reject(at+"/chat/apply",confirm,409)
        self.reject(at+"/chat/propose",{"revision":6,"instruction":TEXT},422)
        self.assertEqual(self.snapshot(),frozen)
        self.call(at+"/rules",{"revision":6,"exterior_locked":True})
        frozen=self.snapshot()
        self.reject(at+"/restore",{"revision":3},422)
        self.assertEqual(self.snapshot(),frozen)
        self.call(at+"/rules",{"revision":7,"exterior_locked":False})
        undone=self.call(at+"/restore",{"revision":3})
        self.assertEqual((undone["revision"],undone["model"]),(9,old["model"]))
        self.assertEqual(undone["exterior_door_registry"],["D62"])
        frozen=self.snapshot()
        self.reject(at+"/chat/propose",{"revision":9,"instruction":TEXT},422)
        self.reject(at+"/partitions",{"revision":9,"partition":{**PART,"id":"P59","centerline":5210,
            "doorway":{**PART["doorway"],"id":"D62"}}},422)
        self.assertEqual(self.snapshot(),frozen)
        self.assertEqual(self.call(at+"?revision=6")["model"]["openings"][-1],APERTURE)

    def test_reviewed_dxf_requires_explicit_unlock_and_keeps_source(self):
        self.launch()
        opts=shell.body()
        proposal=self.call("/api/dxf-shell/preview",opts)
        born=self.call("/api/projects/from-dxf-shell-review",{**opts,"review_token":proposal["review_token"]})
        at="/api/projects/"+born["id"]
        original=self.call(at)["source"]
        self.assertEqual(original["dxf_shell_review"]["outer"]["bounds_mm"],[-635,-381,9525,5969])
        self.assertTrue(born["policy"]["exterior_locked"])
        pristine=self.call(at+"/export/step?revision=1")
        snap=self.snapshot()
        self.reject(at+"/chat/propose",{"revision":1,"instruction":TEXT},422)
        self.assertEqual(self.snapshot(),snap)
        self.call(at+"/rules",{"revision":1,"exterior_locked":False})
        review,proof=self.transaction(at,2)
        self.assertAlmostEqual(review["preview"]["change"]["removed_mm3"],925*2140*127,delta=.01)
        cut=self.call(at+"/chat/apply",proof)
        self.assertEqual(cut["source"],original)
        self.assertEqual(self.call(at)["source"],original)
        self.assertEqual(self.call(at+"?revision=1")["model"]["openings"],[])
        self.assertEqual(self.call(at+"/export/step?revision=1"),pristine)
        self.native_delta(pristine,self.call(at+"/export/step?revision=3"),127,10160,6350,3025)


class AtomicFailure(unittest.TestCase):
    setUp=native.IfcWorkflow.setUp
    request=native.IfcWorkflow.request
    call=workflow.ProjectChatWorkflow.call
    snapshot=workflow.ProjectChatWorkflow.snapshot
    reject=workflow.ProjectChatWorkflow.reject
    upload=native.IfcWorkflow.upload

    def test_unsupported_untagged_source_cannot_infer_a_door(self):
        # A valid neighboring source profile must not be accepted by the new action.
        _,at=self.upload()
        self.assertEqual(self.call(at)["source"]["kind"],"pdf")
        snap=self.snapshot()
        with self.assertRaises(HTTPError) as exc:
            self.call(at+"/chat/propose",{"revision":1,"instruction":TEXT})
        self.assertEqual(exc.exception.code,422)
        self.assertIn(b"only in written-brief or explicitly reviewed DXF",exc.exception.read())
        self.assertEqual(self.snapshot(),snap)

    def test_failed_artifact_export_does_not_leave_half_revision(self):
        there=self.call("/api/projects/from-brief",{"brief":BRIEF})
        at="/api/projects/"+there["id"]
        body={"revision":1,"instruction":TEXT}
        drafted=self.call(at+"/chat/propose",body)
        claim={**body,"proposal_token":drafted["proposal_token"]}
        immutable=self.snapshot()
        paths=lambda: sorted(str(p.relative_to(self.store)) for p in self.store.rglob("*"))
        original=paths()
        baseline=self.call(at+"/export/step")
        def fail(model,path,revision,**kwargs):
            from model import InputError
            (path/"half-written-test.step").write_bytes(b"synthetic failed artifact")
            raise InputError("Synthetic export fault")
        with patch("app.export_all",side_effect=fail):
            self.reject(at+"/chat/apply",claim,422)
        self.assertEqual(self.snapshot(),immutable)
        self.assertEqual(paths(),original)
        self.assertEqual(self.call(at)["revision"],1)
        self.assertEqual(self.call(at+"/export/step"),baseline)
        recovered=self.call(at+"/chat/apply",claim)
        self.assertEqual(recovered["revision"],2)
        self.assertEqual(recovered["model"]["openings"][-1],APERTURE)
