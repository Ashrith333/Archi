"""Actual signed window aperture on a reviewed shell, with independent B-rep proof."""
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from test_dxf import read_step
import test_dxf_shell_review as shell
import test_door_aperture_add as door
import test_ifc as native
import test_project_chat as workflow

WINDOW="Add window W57 to the west wall, center 3150 mm, width 1210 mm, height 1370 mm, sill 860 mm"
APERTURE={"id":"W57","wall":"west","center":3150,"width":1210,"height":1370,"base":860}
VOLUME=210527900


class RectWindowAperture(unittest.TestCase):
    setUp=workflow.ProjectChatWorkflow.setUp
    launch=workflow.ProjectChatWorkflow.launch
    stop=staticmethod(workflow.ProjectChatWorkflow.stop)
    request=workflow.ProjectChatWorkflow.request
    call=workflow.ProjectChatWorkflow.call
    snapshot=workflow.ProjectChatWorkflow.snapshot
    reject=workflow.ProjectChatWorkflow.reject

    def reviewed(self,raw=None):
        opts=shell.body(raw)
        review=self.call("/api/dxf-shell/preview",opts)
        item=self.call("/api/projects/from-dxf-shell-review",{**opts,"review_token":review["review_token"]})
        self.assertTrue(item["project_features"]["window_aperture_add"])
        self.assertTrue(item["project_features"]["door_aperture_add"])
        self.assertTrue(item["policy"]["exterior_locked"])
        return "/api/projects/"+item["id"]

    def review(self,at,n,instruction=WINDOW):
        body={"revision":n,"instruction":instruction}
        proposal=self.call(at+"/chat/propose",body)
        self.assertEqual(proposal["committed"],False)
        return proposal,{**body,"proposal_token":proposal["proposal_token"]}

    def material(self,old_step,new_step):
        old,new=(read_step(s,self.folder) for s in (old_step,new_step))
        self.assertEqual(len(old),5)
        self.assertEqual(len(new),5)
        after={tuple(round(q,4) for q in native.bounds(s)):s for s in new}
        wanted=(0.,127.,0.,127.,6223.,3025.)
        tool=native.box(0,2545,860,127,3755,2230)
        self.assertAlmostEqual(native.volume(tool),VOLUME,delta=1)
        touched=[]
        for a in old:
            key=tuple(round(q,4) for q in native.bounds(a))
            b=after[key]
            both=native.common_volume(a,b)
            self.assertAlmostEqual(native.volume(b)-both,0,delta=1)
            self.assertAlmostEqual(native.volume(a)-both,VOLUME if key==wanted else 0,delta=1)
            self.assertTrue(native.BRepCheck_Analyzer(a,True).IsValid())
            self.assertTrue(native.BRepCheck_Analyzer(b,True).IsValid())
            if key==wanted:
                self.assertAlmostEqual(native.common_volume(a,tool),VOLUME,delta=1)
                self.assertAlmostEqual(native.common_volume(b,tool),0,delta=1)
                touched.append(key)
        self.assertEqual(touched,[wanted])

    def test_positive_sill_same_shell_exact_step_evidence_and_registry_restore(self):
        self.launch()
        at=self.reviewed()
        first=self.call(at)
        source=first["source"]
        before=self.snapshot()
        self.reject(at+"/chat/propose",{"revision":1,"instruction":WINDOW},422)
        self.assertEqual(self.snapshot(),before)
        self.assertFalse(self.call(at+"/rules",{"revision":1,"exterior_locked":False})["policy"]["exterior_locked"])
        _,approve_door=self.review(at,2,door.TEXT)
        with_door=self.call(at+"/chat/apply",approve_door)
        self.assertEqual(with_door["revision"],3)
        prior_step=self.call(at+"/export/step?revision=3")
        prior_pdf=self.call(at+"/export/pdf?revision=3")
        before=self.snapshot()
        pending,reviewed=self.review(at,3)
        self.assertEqual(pending["preview"]["layer_id"],"west")
        self.assertEqual(pending["preview"]["base_revision"],3)
        self.assertEqual(pending["preview"]["change"]["added_mm3"],0)
        self.assertAlmostEqual(pending["preview"]["change"]["removed_mm3"],VOLUME,delta=.01)
        self.assertEqual(pending["operation"],{"type":"window_aperture_add","aperture":APERTURE,"origin":"chat"})
        self.assertIn("No frame, leaf, glazing",pending["warnings"][0])
        self.assertNotIn("meshes",pending["preview"])
        baseline=self.call(at+"/opening-evidence?revision=3")
        self.assertEqual([r["id"] for r in baseline["facade_apertures"]],["D62"])
        self.assertEqual(baseline["shared_slice_pairs"],[])
        self.reject(at+"/chat/apply",{**reviewed,"instruction":WINDOW+"."},422)
        self.reject(at+"/chat/apply",{**reviewed,"proposal_token":approve_door["proposal_token"]},422)
        self.assertEqual(self.snapshot(),before)
        revision=self.call(at+"/chat/apply",reviewed)
        self.assertEqual(revision["revision"],4)
        self.assertEqual(revision["model"]["openings"],[door.APERTURE,APERTURE])
        self.assertNotIn("window_assemblies",revision["model"])
        self.assertNotIn("glazing",revision["model"])
        self.assertEqual(revision["source"],source)
        self.assertEqual(revision["exterior_door_registry"],["D62"])
        self.assertEqual(revision["exterior_window_registry"],["W57"])
        self.assertEqual(self.call(at+"/history")["revisions"][0]["operation"],"window_aperture_add")
        self.assertIn("W57",self.call(at+"/chat")["turns"][-1]["summary"])
        exact_step=self.call(at+"/export/step?revision=4")
        self.material(prior_step,exact_step)
        self.assertEqual(self.call(at+"/export/step?revision=3"),prior_step)
        self.assertEqual(self.call(at+"/export/pdf?revision=3"),prior_pdf)
        latest=self.call(at+"/opening-evidence")
        item=next(o for o in latest["facade_apertures"] if o["id"]=="W57")
        self.assertEqual((item["gross_aperture_mm2"],item["sill_mm"],item["model_fill"],item["real_operability"],
                          item["unfilled_at_slice"]),(1657700,860,"unfilled_geometry","unknown",True))
        self.assertEqual(latest["shared_slice_pairs"],[{"openings":["D62","W57"]}])
        manifest=(self.store/first["id"]/"revision-4"/"revision.json").read_text()
        self.assertNotIn(WINDOW,manifest)
        self.assertNotIn(reviewed["proposal_token"],manifest)

        lock=self.call(at+"/rules",{"revision":4,"exterior_locked":True})
        self.assertTrue(lock["policy"]["exterior_locked"])
        frozen=self.snapshot()
        self.reject(at+"/restore",{"revision":1},422)
        self.reject(at+"/chat/propose",{"revision":5,"instruction":WINDOW.replace("W57","W58")},422)
        self.assertEqual(self.snapshot(),frozen)
        self.call(at+"/rules",{"revision":5,"exterior_locked":False})
        restored=self.call(at+"/restore",{"revision":1})
        self.assertEqual(restored["revision"],7)
        self.assertEqual(restored["model"],first["model"])
        self.assertEqual(restored["source"],source)
        self.assertEqual(restored["exterior_door_registry"],["D62"])
        self.assertEqual(restored["exterior_window_registry"],["W57"])
        self.assertEqual(self.call(at+"/opening-evidence")["shared_slice_pairs"],[])
        self.assertEqual(self.call(at+"/opening-evidence?revision=4"),latest)
        self.assertEqual(self.call(at+"/export/step?revision=4"),exact_step)
        frozen=self.snapshot()
        self.reject(at+"/chat/propose",{"revision":7,"instruction":WINDOW},422)
        self.reject(at+"/chat/propose",{"revision":7,"instruction":door.TEXT},422)
        self.assertEqual(self.snapshot(),frozen)
        _,approved=self.review(at,7,WINDOW.replace("W57","W58"))
        new=self.call(at+"/chat/apply",approved)
        self.assertEqual(new["exterior_window_registry"],["W57","W58"])
        self.assertEqual([w["id"] for w in new["model"]["openings"]],["W58"])

    def test_strict_single_action_bounds_collision_stale_and_restart_fail_closed(self):
        server=self.launch()
        brief=self.call("/api/projects/from-brief",{"brief":door.BRIEF})
        at="/api/projects/"+brief["id"]
        other=self.reviewed()
        self.call(other+"/rules",{"revision":1,"exterior_locked":False})
        review,approved=self.review(at,1)
        before=self.snapshot()
        self.reject(other+"/chat/apply",{**approved,"revision":2},422)
        for instruction in (
            WINDOW.replace("W57","D57"),WINDOW.replace("W57","W22"),
            WINDOW.replace("sill 860","sill 0"),WINDOW.replace("sill 860","sill -20"),
            WINDOW.replace("1370","2300"),  # aperture head touches the envelope top
            WINDOW.replace("3150","798"),   # aperture touches side's inner end
            WINDOW.replace("3150","6600"),  # off the side
            WINDOW.replace("1210","0"),WINDOW.replace("1370","0"),WINDOW.replace("west","westnorth"),
            WINDOW.replace("3150 mm","3.15 m"),WINDOW.removesuffix(", sill 860 mm"),
            WINDOW.replace("west","north").replace("3150","6100"),
            WINDOW.replace("west","north").replace("3150","5005"),  # touches existing W22
            WINDOW.replace("window","windows"),"Don't "+WINDOW.lower(),
            WINDOW+"; then glaze W57",WINDOW+" and apply a timber grid",
            WINDOW+"; "+WINDOW.replace("W57","W58"),WINDOW+" if safe",
        ):
            with self.subTest(instruction=instruction):
                self.reject(at+"/chat/propose",{"revision":1,"instruction":instruction},422)
        self.assertEqual(self.snapshot(),before)
        self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        frozen=self.snapshot()
        self.reject(at+"/chat/apply",approved,409)
        self.reject(at+"/chat/propose",{"revision":2,"instruction":WINDOW},422)
        self.assertEqual(self.snapshot(),frozen)
        self.call(at+"/rules",{"revision":2,"exterior_locked":False})
        _,new=self.review(at,3)
        frozen=self.snapshot()
        self.stop(server)
        self.launch()
        self.reject(at+"/chat/apply",new,422)
        self.assertEqual(self.snapshot(),frozen)

    def test_existing_and_added_window_marks_survive_move_and_restore_without_door_registry(self):
        self.launch()
        row=self.call("/api/projects/from-brief",{"brief":door.BRIEF})
        at="/api/projects/"+row["id"]
        _,move=self.review(at,1,"Move W22 120 mm east")
        moved=self.call(at+"/chat/apply",move)
        self.assertEqual(moved["model"]["openings"][-1]["center"],6300)
        self.assertNotIn("exterior_window_registry",moved)
        claim_original=WINDOW.replace("W57","W22")
        snapshot=self.snapshot()
        self.reject(at+"/chat/propose",{"revision":2,"instruction":claim_original},422)
        self.assertEqual(self.snapshot(),snapshot)
        undo=self.call(at+"/restore",{"revision":1})
        self.assertEqual(undo["model"]["openings"][-1]["center"],6180)
        _,add=self.review(at,3)
        fresh=self.call(at+"/chat/apply",add)
        self.assertEqual(fresh["exterior_window_registry"],["W57"])
        _,move=self.review(at,4,"Move W57 120 mm north")
        moved=self.call(at+"/chat/apply",move)
        self.assertEqual(moved["model"]["openings"][-1]["center"],3270)
        self.assertEqual(moved["exterior_window_registry"],["W57"])
        self.assertNotIn("exterior_door_registry",moved)
        restored=self.call(at+"/restore",{"revision":1})
        self.assertEqual((restored["revision"],restored["model"]),(6,row["model"]))
        self.assertEqual(restored["exterior_window_registry"],["W57"])
        self.assertNotIn("exterior_door_registry",restored)
        snapshot=self.snapshot()
        for instruction in (claim_original,WINDOW):
            self.reject(at+"/chat/propose",{"revision":6,"instruction":instruction},422)
        self.assertEqual(self.snapshot(),snapshot)


class UnsupportedWindowSource(unittest.TestCase):
    setUp=native.IfcWorkflow.setUp
    request=native.IfcWorkflow.request
    call=workflow.ProjectChatWorkflow.call
    reject=workflow.ProjectChatWorkflow.reject
    snapshot=workflow.ProjectChatWorkflow.snapshot
    upload=native.IfcWorkflow.upload

    def test_neighbor_pdf_source_cannot_guess_a_window(self):
        _,at=self.upload()
        self.assertEqual(self.call(at)["source"]["kind"],"pdf")
        before=self.snapshot()
        with self.assertRaises(HTTPError) as error:
            self.call(at+"/chat/propose",{"revision":1,"instruction":WINDOW})
        self.assertEqual(error.exception.code,422)
        self.assertIn(b"only in written-brief or explicitly reviewed DXF",error.exception.read())
        self.assertEqual(self.snapshot(),before)

    def test_failed_window_export_leaves_no_revision_or_reserved_mark(self):
        project=self.call("/api/projects/from-brief",{"brief":door.BRIEF})
        at="/api/projects/"+project["id"]
        req={"revision":1,"instruction":WINDOW}
        probe=self.call(at+"/chat/propose",req)
        approved={**req,"proposal_token":probe["proposal_token"]}
        before=self.snapshot()
        paths=lambda:sorted(str(p.relative_to(self.store)) for p in self.store.rglob("*"))
        original=paths()

        def fail(model,path,revision,**kw):
            from model import InputError
            (path/"half-written-window-synthetic.step").write_bytes(b"synthetic failed output")
            raise InputError("Synthetic window artifact export failure")

        with patch("app.export_all",side_effect=fail):
            self.reject(at+"/chat/apply",approved,422)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(paths(),original)
        self.assertNotIn("exterior_window_registry",self.call(at))
        recovered=self.call(at+"/chat/apply",approved)
        self.assertEqual((recovered["revision"],recovered["exterior_window_registry"]),(2,["W57"]))
        self.assertEqual(recovered["model"]["openings"][-1],APERTURE)
