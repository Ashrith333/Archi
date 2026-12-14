"""Validate exact source-binding and persistence in optimized localhost server."""
import base64,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from test_two_level_ifc_review import FIXTURES,load,encoded,ifcopenshell
from measured_two_level_geometry import readback

@unittest.skipIf(ifcopenshell is None,"Optional IFC dependency unavailable")
class RecoveryHttp(unittest.TestCase):
    def test_review_source_binding_and_existing_store(self):
      with tempfile.TemporaryDirectory() as tmp:
        data=Path(tmp)/"projects"
        gate=Path(tmp)/"missing-ifc"
        gate.mkdir()
        (gate/"sitecustomize.py").write_text(
            'import importlib.abc, sys\n'
            'class NoIfc(importlib.abc.MetaPathFinder):\n'
            '    def find_spec(self, fullname, path=None, target=None):\n'
            '        if fullname.split(".")[0]=="ifcopenshell":\n'
            '            raise ModuleNotFoundError("No module named ifcopenshell",name=fullname)\n'
            'sys.meta_path.insert(0,NoIfc())\n')
        def start(dep=True):
            env=os.environ.copy()
            if not dep: env["PYTHONPATH"]=str(gate)+os.pathsep+env.get("PYTHONPATH","")
            app=Path(__file__).resolve().parents[1]/"archi"/"measured_two_level_app.py"
            proc=subprocess.Popen([sys.executable,"-O",str(app),"--data",str(data)],env=env,
                                  stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            root=proc.stdout.readline().strip().rstrip("/")
            self.assertTrue(root.startswith("http://127.0.0.1:"),root)
            return proc,root
        def stop(p):
            p.terminate();p.wait(timeout=10);p.stdout.close()
        p,root=start()
        def call(path,body=None,status=200,raw=False):
            pkt=None if body is None else json.dumps(body).encode()
            req=Request(root+path,pkt,{"Content-Type":"application/json"})
            try:r=urlopen(req,timeout=15)
            except HTTPError as e:r=e
            with r:
                content=r.read();self.assertEqual(r.status,status,content[:300])
                return content if raw else json.loads(content)
        m=FIXTURES[0]
        def packet(s):return {"ifc_base64":base64.b64encode(s).decode()}
        try:
            self.assertTrue(call("/features")["ifc_recover"])
            reg=call("/review",m)
            normal=call("/create",{"measurements":m,"ticket":reg["ticket"]},201)
            at="/p/"+normal["id"]; old=data/(normal["id"]+".json")
            frozen=old.read_bytes()
            original=encoded(load(m)); source=packet(original)
            stable={f.name:f.read_bytes() for f in data.iterdir()}
            offer=call("/review-ifc",source)
            self.assertEqual(stable,{f.name:f.read_bytes() for f in data.iterdir()})
            self.assertEqual(offer["preview"]["measurements"],m)
            signed={**source,"measurements":m,"ticket":offer["ticket"]}
            changed=packet(original.replace(b"DATA;",b"/* early comment */ DATA;",1))
            self.assertNotEqual(source,changed)
            self.assertEqual(call("/review-ifc",changed)["preview"]["measurements"],m)
            call("/create-ifc",{**signed,**changed},422)
            call("/create-ifc",{**signed,"measurements":{**m,"length_mm":13000}},422)
            call("/create",{"measurements":m,"ticket":offer["ticket"]},422)
            self.assertEqual(stable,{f.name:f.read_bytes() for f in data.iterdir()})
            retired={**signed,"ticket":call("/review-ifc",source)["ticket"]}
            call("/cancel-ifc",retired);call("/create-ifc",retired,422)
            result=call("/create-ifc",signed,201)
            self.assertNotEqual(result["id"],normal["id"])
            self.assertEqual(call("/create-ifc",signed),result)
            file=data/(result["id"]+".json"); content=file.read_bytes()
            self.assertNotIn(source["ifc_base64"].encode(),content)
            self.assertNotIn(original,content)
            self.assertEqual(set(json.loads(content)),set(json.loads(frozen)))
            self.assertEqual(old.read_bytes(),frozen)
            self.assertEqual(call(at+"/model"),normal)
            self.assertEqual(len(readback(call("/p/"+result["id"]+"/step",raw=True))),10)
            stop(p);p,root=start(False)
            self.assertFalse(call("/features")["ifc_recover"])
            call("/review-ifc",source,404);call("/create-ifc",signed,404)
            self.assertEqual(call(at+"/model")["measurements"],m)
            self.assertEqual(old.read_bytes(),frozen)
            stop(p);p,root=start()
            call("/create-ifc",signed,422)
        finally:stop(p)
if __name__=="__main__":unittest.main()
