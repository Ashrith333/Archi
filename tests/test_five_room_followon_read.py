"""Real signed R3, private sealed R4 fixture, and cold normal HTTP reader."""
import json
import math
from urllib.error import HTTPError
import unittest

from courtyard_lineage import Registry,ref
from courtyard_local_authority import HEAD,activate,atomic_record,writer
from five_room_followon_store import FORMAT, OP, project
from model import export_step,mesh_data,glb
from north_divider_move import shift
from north_split_adapter import DIVIDER,json_bytes,render_checked
from north_split_review import eligible
from north_split_save import plan_svg,verify_step
from north_split_store import ASSETS,digest
from section_view import cut_section
from test_dxf import read_step
from test_ifc import bounds,box,common_volume,volume
from test_north_split_review_http import create,draft
import test_project_chat as harness

class TestFollowonRead(unittest.TestCase):
    for method in ("request","setUp","launch","call","snapshot","reject"):
        locals()[method]=getattr(harness.ProjectChatWorkflow,method)
    stop=staticmethod(harness.ProjectChatWorkflow.stop)

    def construct(self,pid):
        """Private fixture only; there is no app-route marshaler to call this."""
        baseline=Registry(self.store,pid)
        at=self.store/pid
        old=baseline.read(2)
        before=baseline.read(3)
        _,native=render_checked(eligible(old)[0],before["request"],before["model"])
        after=shift(before["model"],side="east",mm=420)
        native={**native,DIVIDER:native[DIVIDER].translate((420,0,0))}
        from intake import InputError
        with self.assertRaises(InputError):
            verify_step(native,at/"revision-3"/"model.step")
        target=at/"revision-4"
        # Prepare bytes privately before the old/current view is changed.
        stage=self.folder/"ready-four";stage.mkdir()
        export_step(native,stage/"model.step")
        verify_step(native,stage/"model.step")
        mesh=mesh_data(native)
        (stage/"mesh.json").write_bytes(json.dumps(mesh,separators=(",",":"),allow_nan=False).encode())
        (stage/"model.glb").write_bytes(glb(mesh))
        (stage/"plan-z1000.svg").write_bytes(plan_svg({"graph":after,
            "section":cut_section(native,axis="z",coordinate_mm=1000,revision=4)},4))
        envelope={"format":FORMAT,"id":pid,"revision":4,"previous":baseline.head_ref,"split":baseline.head_ref,
                  "source":before["source"],"policy":before["policy"],"model":after,
                  "operation":{"type":OP,"base_revision":3,"delta_mm":420},
                  "assets":{k:digest((stage/k).read_bytes()) for k in ASSETS}}
        payload=json_bytes(envelope)
        (stage/"revision.json").write_bytes(payload)
        activate(self.store,pid,baseline.head_ref)
        self.assertEqual(project(self.store,pid).latest,3)
        with writer(self.store,pid) as fd:
            self.assertFalse(target.exists())
            stage.rename(target)
            atomic_record(at,fd,"current",{"format":HEAD,"id":pid,"committed":ref(4,payload)})
        return envelope

    def test_cold_history_real_revision_geometry_and_guarded_formats(self):
        server=self.launch()
        born=create(self);pid=born["id"];at="/api/projects/"+pid
        self.assertRaises(HTTPError,self.call,at+"/export/split-plan?revision=1")
        p=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        payload=draft(p)
        offer=self.call(at+"/north-split-review",payload)
        three=self.call(at+"/north-split-review/apply",{"draft":payload,
            "review_token":offer["review_token"],"acknowledge_read_only":True})
        self.assertEqual(three["revision"],3)
        original={(n,kind):self.call(at+"/export/"+kind+"?revision="+str(n)) for n in (1,2,3)
                  for kind in (("step","drawing-set","mesh") if n<3 else ("step","glb","mesh","split-plan"))}
        old_plan=self.call(at+"/drawings?revision=1")
        archives={k:v for k,v in self.snapshot().items() if "/revision-" in k}
        self.stop(server)
        envelope=self.construct(pid)
        self.launch()
        current=self.call(at)
        self.assertEqual((current["revision"],current["latest_revision"],current["checks"]["solids"]),(4,4,21))
        self.assertEqual(current["operation"],{"type":OP,"base_revision":3,"delta_mm":420})
        self.assertEqual(current["model"]["portals"],three["model"]["portals"])
        self.assertEqual(current["model"]["court"],three["model"]["court"])
        self.assertEqual([r["area_mm2"] for r in current["model"]["rooms"][-2:]],[23321400,21065400])
        self.assertEqual(self.call(at+"?revision=3")["model"],three["model"])
        self.assertEqual(self.call(at+"?revision=3")["latest_revision"],4)
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[4,3,2,1])
        self.assertIn("420 mm east",self.call(at+"/chat")["turns"][-1]["summary"])
        self.assertEqual(self.call(at+"/drawings?revision=1"),old_plan)
        self.assertIn((pid,4),[(r["id"],r["current_revision"]) for r in self.call("/api/projects")["projects"]])
        for (n,kind),body in original.items():
            self.assertEqual(self.call(at+"/export/"+kind+"?revision="+str(n)),body)
        for n in (3,4):
            for route in ("/drawings","/export/drawing-set","/export/dxf","/export/archi-snapshot"):
                self.reject(at+route+"?revision="+str(n),None,422)
        for route in ("/restore","/rules","/edit","/chat/propose","/chat/apply","/north-split-review/apply"):
            self.reject(at+route,{},422)
        self.assertTrue(self.call(at+"/export/glb").startswith(b"glTF"))
        self.assertEqual(len(self.call(at+"/export/mesh")),21)
        svg=self.call(at+"/export/split-plan")
        self.assertIn(b"Revision 4",svg)
        bounds4=lambda s:tuple(round(v,3) for v in bounds(s))
        prior=read_step(original[3,"step"],self.folder)
        repaired=read_step(self.call(at+"/export/step?revision=4"),self.folder)
        self.assertEqual((len(prior),len(repaired)),(21,21))
        newer={bounds4(s):s for s in repaired}
        self.assertIn((8460,9290,0,8640,12110,3200),newer)
        for solid in prior:
            if bounds4(solid)==(8040,9290,0,8220,12110,3200):continue
            self.assertAlmostEqual(common_volume(solid,newer[bounds4(solid)]),volume(solid),delta=1)
        for dimensions in ((5735,8900,15,6665,9470,2115),(9635,8900,15,10565,9470,2115),(5800,4500,-185,10500,7800,3300)):
            self.assertLess(math.fsum(common_volume(s,box(*dimensions)) for s in repaired),1)
        pristine=self.snapshot()
        self.assertEqual({k:pristine[k] for k in archives},archives)
        path=self.store/pid
        manifest=path/"revision-4"/"revision.json"
        step=path/"revision-4"/"model.step"
        prior_bytes=step.read_bytes()
        def replace_manifest(record):
            data=json_bytes(record);manifest.write_bytes(data)
            with writer(self.store,pid) as fd:
                atomic_record(path,fd,"current",{"format":HEAD,"id":pid,"committed":ref(4,data)})
        # A regenerated local head digest cannot authorize a graph whose typed
        # operation differs. A replaced asset fails its pinned hash. Rewriting
        # every digest and state file is a local authority compromise, not a
        # threat this reader can authenticate; prepublish verifies native STEP.
        forged={**envelope,"operation":{**envelope["operation"],"delta_mm":419}}
        replace_manifest(forged)
        self.reject(at,None,404)
        replace_manifest(envelope)
        step.write_bytes(original[3,"step"])
        self.reject(at+"/export/step?revision=4",None,404)
        self.assertEqual(self.call(at+"/export/step?revision=3"),original[3,"step"])
        step.write_bytes(prior_bytes);replace_manifest(envelope)
        self.assertEqual(self.snapshot(),pristine)

if __name__=="__main__":unittest.main()
