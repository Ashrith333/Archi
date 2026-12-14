"""Fresh local stores, optional dependency gate, and real exact IFC4 attachments."""
import json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from test_measured_two_level_ifc import MODEL,measured,verify_ifc,ifcopenshell

@unittest.skipIf(ifcopenshell is None,"Optional IFC dependency unavailable")
class TestIntegration(unittest.TestCase):
    def test_gate_on_same_archived_file_with_and_without_ifc(self):
      with tempfile.TemporaryDirectory() as temp:
        store=Path(temp)/"isolated"
        app=Path(__file__).resolve().parents[1]/"archi"/"measured_two_level_app.py"
        gate=Path(temp)/"missing-ifc"
        gate.mkdir()
        (gate/"sitecustomize.py").write_text(
            'import importlib.abc, sys\n'
            'class NoIfc(importlib.abc.MetaPathFinder):\n'
            '    def find_spec(self, fullname, path=None, target=None):\n'
            '        if fullname.split(".")[0]=="ifcopenshell":\n'
            '            raise ModuleNotFoundError("No module named ifcopenshell",name=fullname)\n'
            'sys.meta_path.insert(0,NoIfc())\n')
        def start(native):
            env=os.environ.copy()
            if not native:
                env["PYTHONPATH"]=str(gate)+os.pathsep+env.get("PYTHONPATH","")
            proc=subprocess.Popen([sys.executable,"-O",str(app),"--data",str(store)],env=env,
                                  stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            root=proc.stdout.readline().strip().rstrip("/")
            self.assertTrue(root.startswith("http://127.0.0.1:"),root)
            return proc,root
        def stop(p):
            p.terminate();p.wait(timeout=10);p.stdout.close()
        p,root=start(True)
        def call(path,values=None,code=200):
            report=None if values is None else json.dumps(values).encode()
            request=Request(root+path,report,{"Content-Type":"application/json"})
            try:r=urlopen(request,timeout=15)
            except HTTPError as err:r=err
            with r:
                data=r.read()
                self.assertEqual(r.code,code,data[:500])
                return data,r.headers
        try:
            for fixture in MODEL:
                m=measured(fixture)
                raw,_=call("/review",m)
                preview=json.loads(raw);self.assertFalse(preview["preview"]["capabilities"]["ifc"])
                saved=json.loads(call("/create",{"measurements":m,"ticket":preview["ticket"]},201)[0])
                self.assertTrue(saved["capabilities"]["ifc"])
                at="/p/"+saved["id"]
                path=store/(saved["id"]+".json")
                original=path.read_bytes()
                self.assertFalse(json.loads(original)["capabilities"]["ifc"])
                data,headers=call(at+"/ifc")
                self.assertEqual(headers["Content-Disposition"],'attachment; filename="measured-two-level-r1.ifc"')
                self.assertEqual(len(verify_ifc(data,m).by_type("IfcWall")),8)
                self.assertEqual(path.read_bytes(),original)
                self.assertEqual(json.loads(call(at+"/model")[0]),saved)
                call(at+"/ifc",{"unsupported":True},404)
                call(at+"/ifc?revision=2",code=404)
            stop(p);p,root=start(False)
            self.assertFalse(json.loads(call(at+"/model")[0])["capabilities"]["ifc"])
            call(at+"/ifc",code=404)
            self.assertTrue(call(at+"/step")[0].startswith(b"ISO-10303-21;"))
            self.assertEqual(path.read_bytes(),original)
        finally: stop(p)
if __name__=="__main__":unittest.main()
