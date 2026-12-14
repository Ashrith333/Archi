"""Cold local committed-reference proof. Product routes do not call this prototype."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
import subprocess,sys
from urllib.error import HTTPError
import json
import shutil

from courtyard_interior import prepare,parse_interior
from courtyard_lineage import Registry,LineageError,ref,FORMAT,PROFILE
from courtyard_local_authority import Interrupted,activate,publish,recover,registry,PENDING_PATH
from model import export_all
from north_split_adapter import json_bytes
from north_split_store import digest
from project_library import read_project_revision,read_project_asset
from test_north_split_review_http import create,draft
import test_project_chat as harness

class TestLocalAuthority(unittest.TestCase):
    for method in ("request","setUp","launch","call","snapshot"):
        locals()[method]=getattr(harness.ProjectChatWorkflow,method)
    stop=staticmethod(harness.ProjectChatWorkflow.stop)

    def test_failure_visibility_recovery_and_writer_fencing(self):
        server=self.launch()
        born=create(self);pid=born["id"];at="/api/projects/"+pid
        p=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        raw=draft(p)
        offer=self.call(at+"/north-split-review",raw)
        original=self.call(at+"/north-split-review/apply",{"draft":raw,"review_token":offer["review_token"],
                                                           "acknowledge_read_only":True})
        self.assertEqual(original["revision"],3)
        self.stop(server)
        root=self.store/pid
        prior=self.snapshot()
        archives={k:v for k,v in prior.items() if "/revision-" in k}
        exact_head=Registry(self.store,pid).head_ref
        # No existing process is allowed to write while the pointer dialect changes.
        activate(self.store,pid,exact_head)
        base=registry(self.store,pid)
        self.assertEqual(base.head_ref,exact_head)
        self.assertEqual(base.latest,3)
        archived_step=base.asset(3,"model.step")
        replay_store=self.folder/"full-old-store-copy"
        shutil.copytree(self.store,replay_store)

        def cold_history():
            output=subprocess.check_output([sys.executable,"-c",
                "from pathlib import Path; import sys,json; from courtyard_local_authority import registry; r=registry(Path(sys.argv[1]),sys.argv[2]); print(json.dumps(r.history()))",
                str(self.store),pid],cwd=Path(__file__).resolve().parents[1]/"archi",text=True)
            return json.loads(output)
        self.assertRaises(FileNotFoundError,read_project_revision,self.store,pid)
        self.assertRaises(FileNotFoundError,read_project_asset,self.store,pid,2,"model.step")

        def make(n,stage,model,operation):
            directory=Path(tempfile.mkdtemp(dir=self.folder,prefix="prepared-"))
            raw=lambda v:(root/f"revision-{v}"/"revision.json").read_bytes()
            source=base.read(2)
            checks=export_all(model,directory,n,design_context=source["design_context"])
            hashes={p.name:digest(p.read_bytes()) for p in directory.iterdir()}
            inner={k:source[k] for k in ("id","source","policy","design_context")}
            inner.update(model=model,operation=operation,revision=n,checks=checks)
            record={"format":FORMAT,"model":{"schema":PROFILE},"id":pid,"revision":n,"stage":stage,
                    "v1":inner,"previous":ref(n-1,raw(n-1)),"split":ref(3,raw(3)),
                    "return_to":ref(2,raw(2)),"assets":hashes}
            (directory/"revision.json").write_bytes(json_bytes(record))
            return directory

        op={"type":"courtyard_restore","restored_from":2}
        # A pending marker before moving the target exposes only the old head.
        pending=make(4,"return",base.read(2)["model"],op)
        with self.assertRaisesRegex(Interrupted,"after-pending"):
            publish(self.store,pid,exact_head,pending,interrupt="after-pending")
        self.assertTrue(pending.exists())
        self.assertEqual(registry(self.store,pid).latest,3)
        self.assertEqual(recover(self.store,pid),"old-kept")
        self.assertFalse((root/PENDING_PATH).exists())
        # Complete prepared directory moved, then crash before pointer replacement.
        with self.assertRaisesRegex(Interrupted,"before-pointer"):
            publish(self.store,pid,exact_head,pending,interrupt="before-pointer")
        self.assertTrue((root/"revision-4").exists())
        self.assertFalse(pending.exists())
        cold=registry(self.store,pid)
        self.assertEqual((cold.latest,[r["revision"] for r in cold.history()]),(3,[1,2,3]))
        self.assertRaises(LineageError,cold.read,4)
        self.assertEqual(cold.asset(3,"model.step"),base.asset(3,"model.step"))
        self.assertEqual(cold_history(),cold.history())
        pending_manifest=root/"revision-4"/"revision.json"
        packed=pending_manifest.read_bytes()
        pending_manifest.write_bytes(packed+b" ")
        self.assertRaises(LineageError,registry,self.store,pid)
        self.assertRaises(LineageError,recover,self.store,pid)
        self.assertTrue(pending_manifest.exists())
        pending_manifest.write_bytes(packed)
        self.assertEqual(recover(self.store,pid),"old-kept")
        self.assertFalse((root/"revision-4").exists())
        self.assertEqual(len(list(root.glob(".lineage-aborted-4-*"))),1)
        self.assertEqual(registry(self.store,pid).latest,3)
        # Pointer replaced, then interruption before cleanup. R4 is already current;
        # recovery must not delete or roll it back. Both types of failure are coherent.
        p4=make(4,"return",base.read(2)["model"],op)
        with self.assertRaisesRegex(Interrupted,"after-pointer"):
            publish(self.store,pid,exact_head,p4,interrupt="after-pointer")
        four=registry(self.store,pid)
        self.assertEqual(four.latest,4)
        self.assertEqual(four.read(4)["operation"]["type"],"courtyard_return_to_editable")
        self.assertEqual(cold_history(),four.history())
        files_before=self.snapshot()
        self.assertEqual(recover(self.store,pid),"new-kept")
        self.assertEqual(registry(self.store,pid).head_ref,four.head_ref)
        self.assertEqual({k:v for k,v in self.snapshot().items() if "/revision-4/" in k},
                         {k:v for k,v in files_before.items() if "/revision-4/" in k})
        for key,snapshot in archives.items():self.assertEqual(self.snapshot()[key],snapshot)

        # End-to-end unchanged product server cannot write an editable head after cutover.
        old=self.launch()
        try:
            with self.assertRaises(HTTPError) as error:
                self.call(at+"/rules",{"revision":4,"exterior_locked":False})
            self.assertIn(error.exception.code,(404,422))
        finally:self.stop(old)
        self.assertEqual(registry(self.store,pid).head_ref,four.head_ref)

        model,operation=prepare(four.read()["model"],parse_interior(
            "Add an interior screen in the north room, axis x, from 1800 mm to 4350 mm, centerline 10700 mm, thickness 110 mm, height 2470 mm, with passage at 3060 mm, width 850 mm, height 2040 mm"))
        prepared=[make(5,"editable",model,{**operation,"origin":"chat"}) for _ in range(2)]
        def attempt(staged):
            try:return publish(self.store,pid,four.head_ref,staged)["revision"]
            except LineageError:return None
        # Each opens its own file description: one exclusive file lock winner.
        with ThreadPoolExecutor(max_workers=2) as threads:
            self.assertCountEqual(threads.map(attempt,prepared),[5,None])
        five=registry(self.store,pid)
        self.assertEqual([r["revision"] for r in five.history()],[1,2,3,4,5])
        self.assertRaises(LineageError,four.asset,3,"model.step")
        self.assertEqual(five.asset(3,"model.step"),archived_step)
        self.assertEqual(cold_history(),five.history())
        # Local committed state is crash-consistent, not intrinsically anti-rollback.
        # A complete historical store and matching pointer are coherent in isolation.
        self.assertEqual(registry(replay_store,pid).head_ref,exact_head)
        self.assertFalse((root/PENDING_PATH).exists())
        self.assertTrue(all(self.snapshot()[key]==snapshot for key,snapshot in archives.items()))

if __name__=="__main__":unittest.main()
