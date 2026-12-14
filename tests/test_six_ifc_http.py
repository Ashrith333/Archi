"""Terminal-only optional IFC4 on localhost. No real project input."""
from pathlib import Path
import os
import subprocess
import sys
import unittest
from urllib.error import HTTPError
import test_ifc
import test_six_north_move as fixture
from composite_authority import ACK,ACKS,OPT,MOVED
from north_divider_move import DIVIDER
from six_ifc_receipt import receipt

FLAG="--enable-six-room-ifc"
SAVE="--enable-measured-composite-save"

class SixIFC(unittest.TestCase):
    for member in ("setUp","request","call","reject","snapshot","seed"):
        locals()[member]=getattr(fixture.SingleNorth,member)
    stop=staticmethod(fixture.SingleNorth.stop)

    def server(self,*flags,no_engine=False):
        app=Path(__file__).resolve().parents[1]/"archi"/"app.py"
        env=os.environ.copy()
        if no_engine:
            folder=self.folder/"without-ifc"
            folder.mkdir(exist_ok=True)
            (folder/"ifcopenshell.py").write_text('raise ModuleNotFoundError("fixture",name="ifcopenshell")\n')
            env["PYTHONPATH"]=str(folder)+os.pathsep+env.get("PYTHONPATH","")
        log=self.folder/"six-ifc.log"
        with log.open("a") as stderr:
            proc=subprocess.Popen([sys.executable,str(app),"--port","0","--data",str(self.store),*flags],
                                    stdout=subprocess.PIPE,stderr=stderr,text=True,env=env)
        self.addCleanup(self.stop,proc)
        line=proc.stdout.readline().strip()
        self.assertIn("http://127.0.0.1:",line,log.read_text())
        self.origin=line.split()[-1]
        return proc

    def confirm(self,path,draft,ack):
        token=self.call(path+"/prepare",draft)["approval"]
        return self.call(path+"/apply",{"approval":token,"draft":draft,ack:True})

    @unittest.skipUnless(test_ifc.ifcopenshell is not None,"Optional IFC engine not installed")
    def test_download(self):
        server=self.server(SAVE,FLAG,"--enable-six-room-plan-a3","--enable-six-room-plan-dxf")
        pid,at,_,draft=self.seed()
        url=at+"/export/split-ifc"
        self.reject(url+"?revision=2",None,422)
        result=self.confirm(at+"/six-room-save",draft,ACK)
        self.assertEqual(result["export_formats"],["step","glb","split-plan","split-plan-dxf","split-plan-a3","split-ifc"])
        self.assertNotIn("split-ifc",self.call(at+"?revision=2")["export_formats"])
        frozen=self.snapshot()
        for q in ("","?revision=1","?revision=2","?revision=4","?revision=3&revision=3","?revision=03","?revision=3&layers=slab"):
            self.reject(url+q,None,422)
        self.reject(url+"?revision=3",{},422)
        self.reject(at+"/export/ifc?revision=3",None,422)
        step=self.call(at+"/export/step?revision=3")
        first,headers=self.request(url+"?revision=3")
        self.assertEqual(headers.get_content_type(),"application/x-step")
        self.assertEqual(headers.get_filename(),"archi-six-room-r3-concept.ifc")
        a=receipt(first,step)
        self.stop(server)
        self.server(FLAG)
        b=receipt(self.call(url+"?revision=3"),step)
        for key in ("materials","openings","spaces","source"):
            self.assertEqual(a[key],b[key])
        self.assertEqual(self.snapshot(),frozen)
        # Only mutate this test's expendable synthetic copy. A valid-looking
        # header cannot hide a stale asset seal.
        sealed=self.store/pid/"revision-3"/"model.step"
        sealed.write_bytes(step+b" ")
        corrupt=self.snapshot()
        with self.assertRaises(HTTPError) as e:self.call(url+"?revision=3")
        self.assertIn(e.exception.code,(404,422))
        e.exception.close()
        self.assertEqual(self.snapshot(),corrupt)

    def test_disabled_and_missing(self):
        server=self.server(SAVE)
        _,at,_,draft=self.seed()
        self.assertNotIn("split-ifc",self.confirm(at+"/six-room-save",draft,ACK)["export_formats"])
        url=at+"/export/split-ifc?revision=3"
        before=self.snapshot()
        self.reject(url,None,422)
        self.stop(server)
        self.server(FLAG,no_engine=True)
        self.assertNotIn("split-ifc",self.call(at)["export_formats"])
        with self.assertRaises(HTTPError) as error:self.call(url)
        self.assertEqual(error.exception.code,422)
        self.assertIn(b"IfcOpenShell",error.exception.read())
        self.assertEqual(before,self.snapshot())

    def test_refuse_opted_and_moved_profiles(self):
        self.server(FLAG,SAVE,"--enable-six-room-north-move")
        _,at,_,draft=self.seed()
        opt=self.confirm(at+"/six-room-opt-in",draft,ACKS[OPT])
        self.assertNotIn("split-ifc",opt["export_formats"])
        url=at+"/export/split-ifc?revision="
        self.reject(url+"3",None,422)
        moved=self.confirm(at+"/six-room-north",{"base_revision":3,"divider":DIVIDER,"delta_x_mm":100},ACKS[MOVED])
        self.assertNotIn("split-ifc",moved["export_formats"])
        before=self.snapshot()
        for n in ("3","4"):
            self.assertNotIn("split-ifc",self.call(at+"?revision="+n)["export_formats"])
            self.reject(url+n,None,422)
        self.assertEqual(before,self.snapshot())
