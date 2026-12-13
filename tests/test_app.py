"""Browser-facing HTTP regression, with independent STEP readback."""
import json
import sys
import threading
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"archi"))
from app import Handler,Server
from sample_drawing import sample
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.BRepCheck import BRepCheck_Analyzer

class Workflow(unittest.TestCase):
    def test_local_model_edit_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp, Server(("127.0.0.1",0), Handler) as server:
            server.data=Path(tmp)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                origin="http://127.0.0.1:"+str(server.server_address[1])
                def req(path,raw=None,ctype="application/json"):
                    if isinstance(raw,dict): raw=json.dumps(raw).encode()
                    with urlopen(Request(origin+path,raw,{"Content-Type":ctype}),timeout=20) as response:
                        payload=response.read()
                        return json.loads(payload) if response.headers.get_content_type()=="application/json" else payload
                boundary="archi-original-test"
                pre=(f'--{boundary}\r\nContent-Disposition: form-data; name="pdf"; filename="workshop.pdf"\r\n'
                     'Content-Type: application/pdf\r\n\r\n').encode()
                source=pre+sample()+f"\r\n--{boundary}--\r\n".encode()
                p=req("/api/projects",source,f"multipart/form-data; boundary={boundary}")
                endpoint="/api/projects/"+p["id"]
                self.assertEqual(p["checks"]["solids"],5)
                self.assertEqual(p["model"]["length"],6400)
                self.assertEqual(p["model"]["depth"],4400)
                self.assertIn(b"Preview instruction",req("/"))
                plan=req(endpoint+"/plan",{"instruction":"Move D01 300 mm east.","revision":1})
                self.assertFalse(plan["committed"])
                self.assertEqual(plan["operation"]["to_mm"],2050)
                self.assertEqual(req(endpoint)["revision"],1)
                plan_in=req(endpoint+"/plan",{"instruction":"Shift W01 1 inch south","revision":1})
                self.assertEqual(plan_in["operation"]["delta_mm"],-25.4)
                for bad in ("Move D01 a bit left","Move D01 300 mm north","Move D01 10000 mm east",
                            "Move D01 300 mm west and W01 2 m north"):
                    with self.assertRaises(HTTPError) as e:
                        req(endpoint+"/plan",{"instruction":bad,"revision":1})
                    self.assertEqual(e.exception.code,422)
                edit=req(endpoint+"/edit",{"opening":plan["operation"]["opening"],"delta_mm":plan["operation"]["delta_mm"],"revision":1})
                self.assertEqual(edit["revision"],2)
                self.assertEqual(edit["model"]["openings"][1],p["model"]["openings"][1])
                self.assertEqual(edit["checks"]["volume_mm3"],p["checks"]["volume_mm3"])
                with self.assertRaises(HTTPError) as e:
                    req(endpoint+"/edit",{"opening":"D01","delta_mm":300,"revision":1})
                self.assertEqual(e.exception.code,409)
                step=Path(tmp)/"reopened.step"
                step.write_bytes(req(endpoint+"/export/step"))
                reader=STEPControl_Reader()
                self.assertEqual(int(reader.ReadFile(str(step))),1)
                self.assertGreater(reader.TransferRoots(),0)
                explorer=TopExp_Explorer(reader.OneShape(),TopAbs_SOLID)
                count=0
                while explorer.More():
                    self.assertTrue(BRepCheck_Analyzer(explorer.Current()).IsValid())
                    count+=1
                    explorer.Next()
                self.assertEqual(count,5)
                self.assertTrue(req(endpoint+"/export/pdf").startswith(b"%PDF-"))
                self.assertTrue(req(endpoint+"/export/glb").startswith(b"glTF"))
                restore=req(endpoint+"/restore",{"revision":1})
                self.assertEqual(restore["revision"],3)
                self.assertEqual(restore["model"],p["model"])
                self.assertEqual(req(endpoint)["revision"],3)
            finally:
                server.shutdown()
                thread.join()
