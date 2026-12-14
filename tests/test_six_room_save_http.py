"""Initial terminal composite real HTTP proof on two original synthetic fixtures."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import subprocess, sys, unittest
from urllib.error import HTTPError
from xml.etree.ElementTree import fromstring

import test_five_room_divider_save as reference
from test_north_split_review_http import create,draft
from test_west_split_review import PACKET
from test_dxf import read_step
from test_ifc import BRepCheck_Analyzer
from composite_authority import ACK

class SaveSix(unittest.TestCase):
    for name in ("setUp","request","call","reject","snapshot"):
        locals()[name]=getattr(reference.TestDividerSave,name)
    stop=staticmethod(reference.TestDividerSave.stop)

    def launch(self,enable):
        app=Path(__file__).resolve().parents[1]/"archi"/"app.py"
        log=(self.folder/"server.log").open("a")
        args=[sys.executable,str(app),"--port","0","--data",str(self.store)]
        if enable:args+=["--enable-measured-composite-save"]
        p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=log,text=True)
        log.close()
        self.addCleanup(self.stop,p)
        text=p.stdout.readline().strip()
        self.assertIn("http://127.0.0.1:",text,(self.folder/"server.log").read_text())
        self.origin=text.split()[-1]
        return p

    def seed(self):
        b=create(self);pid=b["id"];at="/api/projects/"+pid
        head=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        return pid,at,head,{"north":draft(head),"west":{**PACKET,"revision":2,
                                      "fingerprint":head["project_features"]["west_split_review"]["fingerprint"]}}

    def test_terminal_signed_reopen_and_exact_exports(self):
        off=self.launch(False)
        pid,at,head,packet=self.seed()
        self.assertNotIn("six_room_save",head["project_features"])
        prefix=at+"/six-room-save"
        self.reject(prefix+"/prepare",packet,404)
        self.stop(off)
        yes=self.launch(True)
        self.assertTrue(self.call(at)["project_features"]["six_room_save"])
        who,foreign,_,foreign_packet=self.seed()
        before=self.snapshot()
        historical={(n,k):self.call(at+f"/export/{k}?revision={n}") for n in (1,2)
                     for k in ("step","glb","mesh","drawing-set")}
        c101=self.call(at+"/drawings/C101?revision=1")
        preview=self.call(at+"/six-room-preview",packet)
        self.assertEqual(len(preview["rooms"]),6)
        self.assertNotIn("approval",preview)
        north=self.call(at+"/north-split-review",packet["north"])
        proposed=self.call(prefix+"/prepare",packet)
        self.assertEqual((proposed["project_id"],proposed["base_revision"],proposed["scope"]),(pid,2,"terminal_view_export_only"))
        self.assertEqual(proposed["rooms"],preview["rooms"])
        self.assertRegex(proposed["approval"],r"^[0-9a-f]{112}$")
        def approval(result, checked=packet):
            return {"draft":checked,"approval":result["approval"],ACK:True}
        self.reject(prefix+"/apply",{**approval(proposed),"approval":north["review_token"]},422)
        self.reject(prefix+"/apply",{**approval(proposed),ACK:False},422)
        self.reject(foreign+"/six-room-save/apply",approval(proposed,foreign_packet),422)
        changed=deepcopy(packet);changed["west"]["rooms"][1]["name"]="Different room"
        self.reject(prefix+"/apply",approval(proposed,changed),422)
        self.assertFalse(self.call(prefix+"/cancel",{"approval":proposed["approval"]})["committed"])
        self.reject(prefix+"/apply",approval(proposed),422)
        offered=self.call(prefix+"/prepare",packet)
        self.assertEqual(before,self.snapshot())
        self.stop(yes); yes=self.launch(True)
        self.reject(prefix+"/apply",approval(offered),422)
        offered=self.call(prefix+"/prepare",packet)
        competing=self.call(prefix+"/prepare",packet)
        def use(z):
            try:return self.call(prefix+"/apply",approval(z))
            except HTTPError as ex:ex.close();return ex.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(use,(offered,competing)))
        self.assertIn(422,outcomes)
        saved,=[x for x in outcomes if isinstance(x,dict)]
        self.assertEqual((saved["id"],saved["revision"],saved["profile"]),(pid,3,"saved-six-room-composite"))
        self.assertTrue(saved["lineage_read_only"])
        self.assertEqual(saved["export_formats"],["step","glb","split-plan"])
        self.assertEqual(saved["model"]["rooms"],preview["rooms"])
        self.assertEqual(saved["model"]["court"],head["model"]["court"])
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[3,2,1])
        self.assertEqual([r["current_revision"] for r in self.call("/api/projects")["projects"] if r["id"]==pid],[3])
        self.assertEqual([r["current_revision"] for r in self.call("/api/projects")["projects"] if r["id"]==who],[2])
        self.reject(at+"/restore",{},422)
        self.reject(at+"/six-room-preview",packet,422)
        self.reject(at+"/export/split-plan-a3?revision=3",None,422)
        self.reject(at+"/export/split-plan-dxf?revision=3",None,422)
        self.reject(at+"/export/ifc?revision=3",None,422)
        self.reject(at+"/drawings?revision=3",None,422)
        self.reject(at+"/export/split-plan?revision=2",None,422)
        new={k:self.call(at+f"/export/{k}?revision=3") for k in ("step","glb","mesh","split-plan")}
        solids=read_step(new["step"],self.folder)
        self.assertEqual(len(solids),22)
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in solids))
        self.assertTrue(new["glb"].startswith(b"glTF"))
        self.assertEqual(len(new["mesh"]),22)
        self.assertEqual(sum("data-opening" in e.attrib for e in fromstring(new["split-plan"]).iter()),4)
        self.stop(yes);self.launch(False) # A later read-only launch can still reopen the revision.
        self.assertEqual(self.call(at)["revision"],3)
        self.assertEqual(self.call(at+"?revision=1")["revision"],1)
        self.assertTrue(self.call(at+"?revision=2")["lineage_read_only"])
        self.assertEqual(self.call(at+"/drawings/C101?revision=1"),c101)
        for (n,k),asset in historical.items():self.assertEqual(self.call(at+f"/export/{k}?revision={n}"),asset)
        for k,asset in new.items():self.assertEqual(self.call(at+f"/export/{k}?revision=3"),asset)
