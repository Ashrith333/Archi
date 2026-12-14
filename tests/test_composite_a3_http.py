"""Only the explicit committed six-room revision can opt in to this one sheet."""
from pathlib import Path
import subprocess
import sys
import unittest
import test_six_room_save_http as scenario
from test_composite_a3 import verify
from composite_authority import ACK

class SixRoomA3(unittest.TestCase):
    for fn in ("setUp","request","call","reject","snapshot","seed"):
        locals()[fn]=getattr(scenario.SaveSix,fn)
    stop=staticmethod(scenario.SaveSix.stop)

    def launch(self,*flags):
        app=Path(__file__).resolve().parents[1]/"archi"/"app.py"
        logfile=self.folder/"server.log"
        with logfile.open("a") as stderr:
            server=subprocess.Popen([sys.executable,str(app),"--port","0","--data",str(self.store),*flags],
                                    stdout=subprocess.PIPE,stderr=stderr,text=True)
        self.addCleanup(self.stop,server)
        startup=server.stdout.readline().strip()
        self.assertIn("http://127.0.0.1:",startup,logfile.read_text())
        self.origin=startup.split()[-1]
        return server

    def test_explicit_saved_only(self):
        server=self.launch("--enable-measured-composite-save","--enable-six-room-plan-a3")
        _,at,_,draft=self.seed()
        prefix=at+"/six-room-save"
        token=self.call(prefix+"/prepare",draft)["approval"]
        saved=self.call(prefix+"/apply",dict(draft=draft,approval=token,**{ACK:True}))
        self.assertIn("split-plan-a3",saved["export_formats"])
        self.assertNotIn("split-plan-dxf",saved["export_formats"])
        before=self.snapshot()
        route=at+"/export/split-plan-a3"
        url=route+"?revision=3"
        raw,headers=self.request(url)
        self.assertEqual(headers.get_content_type(),"application/pdf")
        self.assertIn("archi-six-room-r3-a3-1-50-measured-plan.pdf",headers["Content-Disposition"])
        verify(self,raw)
        for query in ("","?revision=2","?revision=3&scale=100","?revision=3&revision=3"):
            self.reject(route+query,None,422)
        self.stop(server)
        server=self.launch("--enable-six-room-plan-a3","--enable-six-room-plan-dxf")
        self.assertEqual(self.call(at)["export_formats"],["step","glb","split-plan","split-plan-dxf","split-plan-a3"])
        self.assertEqual(self.call(url),raw)
        self.assertIn(b"ARCHI_CUT_ROOM_DIVIDER_WEST_SPLIT",self.call(at+"/export/split-plan-dxf?revision=3"))
        self.stop(server)
        self.launch()
        self.assertNotIn("split-plan-a3",self.call(at)["export_formats"])
        self.reject(url,None,422)
        self.assertEqual(before,self.snapshot())
