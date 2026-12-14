"""Source-backed lineage spanning real signed split, distinct return wrapper and V1 R5/R6."""
from contextlib import contextmanager
import json
import unittest

from courtyard_interior import parse_interior,prepare
from courtyard_lineage import Registry,FORMAT,PROFILE,ref,LineageError
from model import export_all
from north_split_adapter import json_bytes
from north_split_store import digest
from project_library import read_project_asset,read_project_revision,project_history
from test_dxf import read_step
from test_ifc import bounds,common_volume,volume
from test_north_split_review_http import create,draft
import test_project_chat as harness

class TestLineage(unittest.TestCase):
    for name in ("request","setUp","launch","call","snapshot"):
        locals()[name]=getattr(harness.ProjectChatWorkflow,name)
    stop=staticmethod(harness.ProjectChatWorkflow.stop)
    def build(self):
        server=self.launch()
        p=create(self); pid=p["id"];at="/api/projects/"+pid
        p=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        archived={(n,k):self.call(at+"/export/"+k+"?revision="+str(n))
                  for n in (1,2) for k in ("step","drawing-set")}
        exact=draft(p)
        hold=self.call(at+"/north-split-review",exact)
        self.call(at+"/north-split-review/apply",{"draft":exact,"review_token":hold["review_token"],"acknowledge_read_only":True})
        archived[3,"step"]=self.call(at+"/export/step?revision=3")
        archived[3,"split-plan"]=self.call(at+"/export/split-plan?revision=3")
        self.stop(server)
        return pid,archived

    def append_fixture(self,pid,n,stage,model,operation,prior_pin):
        """Private test constructor only; no meaningful permission boundary or product write."""
        previous=Registry(self.store,pid,trusted_head=prior_pin)
        base=previous.read(2)
        project=self.store/pid
        raw=lambda i:(project/f"revision-{i}"/"revision.json").read_bytes()
        target=project/f"revision-{n}"
        target.mkdir()
        checks=export_all(model,target,n,design_context=base["design_context"])
        sealed={path.name:digest(path.read_bytes()) for path in target.iterdir()}
        inner={k:base[k] for k in ("id","source","policy","design_context")}
        inner.update(model=model,operation=operation,revision=n,checks=checks)
        envelope={"id":pid,"format":FORMAT,"model":{"schema":PROFILE},"revision":n,"stage":stage,
                  "previous":ref(n-1,raw(n-1)),"split":ref(3,raw(3)),"return_to":ref(2,raw(2)),
                  "v1":inner,"assets":sealed}
        envelope_bytes=json_bytes(envelope)
        (target/"revision.json").write_bytes(envelope_bytes)
        (project/"current").write_text(str(n))
        self.assertRaises(FileNotFoundError,read_project_revision,self.store,pid)
        return Registry(self.store,pid,trusted_head=ref(n,envelope_bytes))

    def test_wrapped_return_and_two_scoped_v1_edits(self):
        pid,old=self.build()
        root=self.store/pid
        trusted=Registry(self.store,pid).head_ref
        frozen={k:v for k,v in self.snapshot().items() if "revision-" in k}
        first=Registry(self.store,pid,trusted_head=trusted)
        base=first.read(2)
        self.assertEqual([r["stage"] for r in first.history()],["legacy","legacy","split"])
        r4=self.append_fixture(pid,4,"return",base["model"],{"type":"courtyard_restore","restored_from":2},first.head_ref)
        self.assertEqual(r4.read()["operation"],{"type":"courtyard_return_to_editable","from_split":3,"returned_to":2})
        add=parse_interior("Add an interior screen in the north room, axis x, from 1800 mm to 4350 mm, centerline 10700 mm, thickness 110 mm, height 2470 mm, with passage at 3060 mm, width 850 mm, height 2040 mm")
        model,op=prepare(r4.read()["model"],add)
        r5=self.append_fixture(pid,5,"editable",model,{**op,"origin":"chat"},r4.head_ref)
        model,op=prepare(r5.read()["model"],parse_interior("Move passage D01 to station 3305 mm"))
        r6=self.append_fixture(pid,6,"editable",model,{**op,"origin":"chat"},r5.head_ref)
        self.assertRaises(LineageError,Registry,self.store,pid)
        pin=r6.head_ref
        self.assertEqual([r["stage"] for r in r6.history()],["legacy","legacy","split","return","editable","editable"])
        self.assertEqual([r["operation"] for r in r6.history()][3:],
                         ["courtyard_return_to_editable","courtyard_interior_screen_add","courtyard_interior_passage_move"])
        self.assertEqual(r6.read()["model"]["interior_screen"]["passage"]["station_mm"],3305)
        self.assertEqual(r6.read()["policy"],{"exterior_locked":True})
        self.assertEqual(r6.read()["model"]["court"],base["model"]["court"])
        self.assertEqual({k:self.snapshot()[k] for k in frozen},frozen)
        for n in (1,2,3):self.assertEqual(r6.asset(n,"model.step"),old[n,"step"])
        self.assertEqual(r6.asset(3,"plan-z1000.svg"),old[3,"split-plan"])
        for n in (1,2):
            from app import drawing_set_bytes
            self.assertEqual(drawing_set_bytes(r6.read(n)),old[n,"drawing-set"])
        self.assertRaises(LineageError,r6.asset,6,"plan-z1000.svg")
        self.assertRaises(LineageError,r6.asset,3,"drawing-set.pdf")
        for legacy in (read_project_revision,project_history):
            self.assertRaises(FileNotFoundError,legacy,self.store,pid)
        self.assertRaises(FileNotFoundError,read_project_asset,self.store,pid,3,"model.step")
        old4=read_step(r6.asset(4,"model.step"),self.folder)
        new6=read_step(r6.asset(6,"model.step"),self.folder)
        self.assertEqual((len(old4),len(new6)),(20,21))
        key=lambda s:tuple(round(v,3) for v in bounds(s))
        found={key(s):s for s in new6}
        for shape in old4:self.assertAlmostEqual(common_volume(shape,found[key(shape)]),volume(shape),delta=1)
        at6=root/"revision-6"/"revision.json"
        source=at6.read_bytes()
        for case in ("format","prior","split","source","lock","context","layer","protected-room","operation","legacy"):
            doc=json.loads(source)
            if case=="format":doc["format"]="unknown-future-profile"
            elif case=="prior":doc["previous"]["sha256"]="0"*64
            elif case=="split":doc["split"]["sha256"]="0"*64
            elif case=="source":doc["v1"]["source"]["sha256"]="0"*64
            elif case=="lock":doc["v1"]["policy"]["exterior_locked"]=False
            elif case=="context":doc["v1"]["design_context"]["occupants"]=3
            elif case=="layer":doc["v1"]["policy"]["layer_locks"]=[{"kind":"layer","id":"outside_south"}]
            elif case=="protected-room":doc["v1"]["model"]["rooms"][0]["name"]="Unauthorized rename"
            elif case=="operation":doc["v1"]["operation"]["from_station_mm"]=2000
            elif case=="legacy":doc=doc["v1"]
            altered=json_bytes(doc)
            with overwrite(at6,altered):
                with self.subTest(case=case):
                    self.assertRaises(LineageError,Registry,self.store,pid,trusted_head=ref(6,altered))
        at2=root/"revision-2"/"revision.json"
        doc=json.loads(at2.read_bytes());doc["source"]["sha256"]="1"*64
        with overwrite(at2,json_bytes(doc)):
            self.assertRaises(LineageError,Registry,self.store,pid,trusted_head=pin)
        with overwrite(root/"current",b"5"):
            self.assertRaises(LineageError,Registry,self.store,pid)
        sixth=root/"revision-6"; hidden=root/"disabled-sixth"
        sixth.rename(hidden)
        try:
            self.assertRaises(LineageError,Registry,self.store,pid)
            with overwrite(root/"current",b"5"):
                # A complete malicious tail deletion cannot be caught by hash
                # links alone, but must fail with the trusted current floor.
                self.assertRaises(LineageError,Registry,self.store,pid,trusted_head=pin)
        finally:hidden.rename(sixth)
        with overwrite(root/"revision-3"/"model.step",old[2,"step"]):
            self.assertRaises(LineageError,r6.asset,3,"model.step")
        self.assertEqual(Registry(self.store,pid,trusted_head=pin).history(),r6.history())

@contextmanager
def overwrite(path,payload):
    original=path.read_bytes()
    path.write_bytes(payload)
    try:yield
    finally:path.write_bytes(original)

if __name__=="__main__": unittest.main()
