"""Native and localhost verification of the opt-in measured L-shell workspace."""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from OCP.BRepCheck import BRepCheck_Analyzer
from measured_l_app import isolated_store
from measured_l_geometry import Refusal, shell
from test_dxf import read_step
import test_ifc as native

OUTER = [(700,-300),(11000,-300),(11000,3970),(7380,3970),(7380,8500),(700,8500)]
INNER = [(930,-70),(10770,-70),(10770,3740),(7150,3740),(7150,8270),(930,8270)]
FIELDS = {"outer_closed":True,"inner_closed":True,"thickness":230,"height":3170,"slab":195}
MEASUREMENTS = {"units":"mm","outer":OUTER,"inner":INNER,**FIELDS}
PREFIX = "/measured-l-shell"
APP = Path(__file__).resolve().parents[1] / "archi" / "measured_l_app.py"


def call(origin, path, body=None):
    data=json.dumps(body).encode() if body is not None else None
    req=Request(origin+path,data=data,headers={"Content-Type":"application/json"} if data is not None else {})
    try:
        with urlopen(req,timeout=12) as response:
            return response.status,response.read(),response.headers
    except HTTPError as error:
        return error.code,error.read(),error.headers


class MeasuredLShellExperimental(unittest.TestCase):
    def test_exact_measured_geometry_and_unmeasured_refusal(self):
        for sx,sy in ((1,1),(-1,1),(1,-1),(-1,-1)):
            outer=[(sx*x,sy*y) for x,y in OUTER]
            inner=[(sx*x,sy*y) for x,y in reversed(INNER)]
            solids,origin=shell(outer,inner,**FIELDS)
            self.assertEqual(origin,(min(x for x,_ in outer),min(y for _,y in outer)))
            self.assertEqual(set(solids),{"shell_band","slab"})
            self.assertAlmostEqual(solids["slab"].Volume(),14477073000,delta=1)
            self.assertAlmostEqual(solids["shell_band"].Volume(),27180848000,delta=1)
            self.assertAlmostEqual(native.common_volume(solids["slab"].wrapped,solids["shell_band"].wrapped),0,delta=1)
        with self.assertRaises(Refusal):
            shell(OUTER,[(x+1,y) for x,y in INNER],**FIELDS)
        with self.assertRaises(Refusal):
            shell(OUTER,INNER,**{**FIELDS,"outer_closed":False})
        with self.assertRaises(Refusal):
            shell(OUTER,INNER,**{**FIELDS,"height":None})

    def test_step_also_exports_with_python_optimization(self):
        # STEP writing cannot depend on side effects inside assert statements.
        stage=APP.parent
        code = (
            "import json,sys; from measured_l_geometry import shell,save_step; "
            "body=json.loads(sys.stdin.read()); body.pop('units'); "
            "shapes,_=shell(**body); sys.stdout.buffer.write(save_step(shapes))"
        )
        result=subprocess.run([sys.executable,"-O","-B","-c",code],cwd=stage,
                              input=json.dumps(MEASUREMENTS).encode(),capture_output=True,timeout=40)
        self.assertEqual(result.returncode,0,result.stderr.decode(errors="replace"))
        with TemporaryDirectory() as temp:
            solids=read_step(result.stdout,Path(temp))
            self.assertEqual(len(solids),2)
            for actual,expected in zip(sorted(native.volume(s) for s in solids),(14477073000,27180848000)):
                self.assertAlmostEqual(actual,expected,delta=1)

    def test_isolated_store_does_not_take_over_an_existing_folder(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            existing=root/"ordinary"
            existing.mkdir()
            prior=existing/"metadata.json"
            prior.write_text("ordinary fixture")
            with self.assertRaises(ValueError):
                isolated_store(existing)
            self.assertEqual(list(existing.iterdir()),[prior])
            self.assertEqual(prior.read_text(),"ordinary fixture")
            link=root/"alias"
            link.symlink_to(existing,target_is_directory=True)
            with self.assertRaises(ValueError):
                isolated_store(link)
            own=root/"new"
            self.assertEqual(isolated_store(own),own.resolve())
            self.assertEqual(isolated_store(own),own.resolve())
            self.assertEqual([p.name for p in own.iterdir()],["measured-l-store-v1.json"])

    def test_review_cancel_save_restart_and_actual_step(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            store=root/"measured"
            def start():
                p=subprocess.Popen([sys.executable,str(APP),"--data",str(store)],stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL,text=True)
                url=p.stdout.readline().strip()
                self.assertTrue(url.startswith("http://127.0.0.1:"),url)
                return p,url
            def stop(p):
                if p.poll() is None:
                    p.terminate()
                    p.wait(timeout=15)
                p.stdout.close()
            proc,origin=start()
            try:
                self.assertEqual(call(origin,"/api/projects")[0],404)
                code,raw,_=call(origin,PREFIX+"/review",MEASUREMENTS)
                self.assertEqual(code,200)
                reviewed=json.loads(raw)
                self.assertEqual(reviewed["review"]["source_origin_mm"],[700,-300])
                self.assertEqual(len(list(store.iterdir())),1)
                payload={"measurements":MEASUREMENTS,"ticket":reviewed["ticket"]}
                self.assertEqual(call(origin,PREFIX+"/create",{**payload,"measurements":{**MEASUREMENTS,"slab":196}})[0],422)
                self.assertEqual(call(origin,PREFIX+"/cancel",payload)[0],200)
                self.assertEqual(call(origin,PREFIX+"/create",payload)[0],422)
                self.assertEqual(len(list(store.iterdir())),1)
                raw=call(origin,PREFIX+"/review",MEASUREMENTS)[1]
                payload={"measurements":MEASUREMENTS,"ticket":json.loads(raw)["ticket"]}
                code,raw,_=call(origin,PREFIX+"/create",payload)
                self.assertEqual(code,201)
                record=json.loads(raw)
                self.assertEqual((record["revision"],record["exterior_locked"]),(1,True))
                pid=record["id"]
                path=PREFIX+"/p/"+pid
                before=(store/(pid+".json")).read_bytes()
                self.assertEqual(call(origin,PREFIX+"/create",payload)[0],200)
                stop(proc)
                proc,origin=start()
                self.assertEqual(json.loads(call(origin,path+"/model")[1]),record)
                self.assertEqual((store/(pid+".json")).read_bytes(),before)
                self.assertEqual(call(origin,path+"/history")[0],404)
                code,raw,headers=call(origin,path+"/step")
                self.assertEqual(code,200)
                self.assertIn(f"measured-l-shell-{pid}-r1.step",headers["Content-Disposition"])
                solids=read_step(raw,root)
                self.assertEqual(len(solids),2)
                self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in solids))
                for actual,expected in zip(sorted(native.volume(s) for s in solids),(14477073000,27180848000)):
                    self.assertAlmostEqual(actual,expected,delta=1)
            finally:
                stop(proc)
