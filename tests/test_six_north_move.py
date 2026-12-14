"""Separate single North move real HTTP proof on two original synthetic fixtures."""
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

class SingleNorth(unittest.TestCase):
    for name in ("setUp","request","call","reject","snapshot"):
        locals()[name]=getattr(reference.TestDividerSave,name)
    stop=staticmethod(reference.TestDividerSave.stop)

    def request(self, path, raw=None, content_type="application/json"):
        import json
        from urllib.request import urlopen, Request
        if isinstance(raw,dict):
            raw=json.dumps(raw).encode()
        with urlopen(Request(self.origin+path,raw,{"Content-Type":content_type}),timeout=180) as response:
            payload=response.read()
            if response.headers.get_content_type()=="application/json":
                payload=json.loads(payload)
            return payload,response.headers

    def launch(self,enable):
        app=Path(__file__).resolve().parents[1]/"archi"/"app.py"
        log=(self.folder/"server.log").open("a")
        args=[sys.executable,str(app),"--port","0","--data",str(self.store)]
        if enable:args+=["--enable-measured-composite-save","--enable-six-room-north-move","--enable-six-room-plan-a3","--enable-six-room-plan-dxf"]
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

    def test_consent_move_reopen(self):
        from composite_authority import OPT,MOVED,ACKS
        from north_divider_move import DIVIDER
        proc=self.launch(True)
        def confirm(prefix,packet,ack):
            token=self.call(prefix+"/prepare",packet)["approval"]
            return self.call(prefix+"/apply",{"approval":token,"draft":packet,ack:True})
        move={"base_revision":3,"divider":DIVIDER,"delta_x_mm":100}
        _,legacy,_,draft1=self.seed()
        terminal=confirm(legacy+"/six-room-save",draft1,ACK)
        self.assertIn("split-plan-dxf",terminal["export_formats"])
        self.assertNotIn("six_room_north_move",terminal["project_features"])
        self.reject(legacy+"/six-room-north/prepare",move,422)
        pid,at,head,packet=self.seed()
        prefix=at+"/six-room-opt-in"
        prior=confirm(prefix,packet,ACKS[OPT])
        self.assertTrue(head["project_features"]["six_room_opt_in"])
        self.assertTrue(prior["project_features"]["six_room_north_move"])
        self.assertEqual(prior["export_formats"],["step","glb","split-plan"])
        route=at+"/six-room-north"
        def export(n,k):
            return self.call(at+f"/export/{k}?revision={n}")
        old={k:export(3,k) for k in ("step","split-plan")}
        frozen=self.snapshot()
        for patch in ({"base_revision":2},{"divider":"west"},{"delta_x_mm":True},{"delta_x_mm":0},{"delta_x_mm":30000}):
            self.reject(route+"/prepare",{**move,**patch},422)
        offered=self.call(route+"/prepare",move)
        receipt=offered["receipt"]
        self.assertEqual(receipt["unchanged_native_bodies"],21)
        self.assertEqual(len(receipt["door_access"]),4)
        self.assertEqual(receipt["after_mm"][0]-receipt["before_mm"][0],100)
        body={"approval":offered["approval"],"draft":move,ACKS[MOVED]:True}
        self.reject(route+"/apply",{**body,"draft":{**move,"delta_x_mm":99}},422)
        self.reject(route+"/apply",{**body,ACKS[MOVED]:False},422)
        self.assertEqual(self.snapshot(),frozen)
        result=self.call(route+"/apply",body)
        self.assertEqual(result["revision"],4)
        self.assertEqual(result["model"]["court"],head["model"]["court"])
        self.assertEqual(result["model"]["portals"],prior["model"]["portals"])
        self.reject(route+"/apply",body,422)
        self.reject(route+"/prepare",{**move,"base_revision":4},422)
        self.assertNotIn("six_room_north_move",result["project_features"])
        self.assertEqual(result["export_formats"],["step","glb","split-plan"])
        for n in (3,4):
            for k in ("split-plan-dxf","split-plan-a3"):
                self.reject(at+f"/export/{k}?revision={n}",None,422)
        self.stop(proc)
        self.launch(False)
        self.reject(route+"/prepare",move,404)
        self.assertEqual(self.call(at)["model"],result["model"])
        self.assertEqual(self.call(at+"?revision=3")["model"],prior["model"])
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[4,3,2,1])
        for k in old:
            self.assertEqual(export(3,k),old[k])
            self.assertNotEqual(export(4,k),old[k])
        solids=read_step(export(4,"step"),self.folder)
        self.assertEqual(len(solids),22)
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in solids))
        self.assertEqual(sum("data-opening" in e.attrib for e in fromstring(export(4,"split-plan")).iter()),4)
