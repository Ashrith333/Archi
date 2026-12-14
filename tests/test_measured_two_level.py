"""Run isolated host/native acceptance using original synthetic evidence only."""
import json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
APP=Path(__file__).resolve().parents[1]/"archi"/"measured_two_level_app.py"
sys.path.insert(0,str(APP.parent))
from measured_two_level_geometry import MEASURED,readback,verify

class MeasuredTwoLevel(unittest.TestCase):
    def test_independent_occt_material_and_vertical_extents(self):
        _, occupied=verify(MEASURED)
        self.assertEqual(set(occupied), {("slab",-183,0),("wall",0,2917),("slab",2917,3121),("wall",3121,5894)})

    def test_optimized_http_native_roundtrip_and_invalid_records(self):
        self.http_gate(True)

    def test_standard_http_native_roundtrip_and_invalid_records(self):
        self.http_gate(False)

    def test_distinct_store(self):
        from measured_two_level_app import isolated_store
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for other in ("main","l-shell"):
                data=root/other; data.mkdir(mode=0o700)
                path=data/("measured-l-store-v1.json" if other=="l-shell" else "main-store.json")
                path.write_text("{}")
                with self.assertRaises(ValueError): isolated_store(data)
                self.assertEqual(list(data.iterdir()),[path])
            data=root/"two-level"; self.assertEqual(isolated_store(data),data)
            self.assertEqual(isolated_store(data),data)
            marker=data/"two-level-shell-store.json"; original=marker.read_bytes()
            marker.unlink()
            target=root/"target";target.write_bytes(original);target.chmod(0o600)
            marker.symlink_to(target)
            with self.assertRaises(ValueError): isolated_store(data)
    def http_gate(self, optimized):
      with tempfile.TemporaryDirectory() as tmp:
        data=Path(tmp)/"two-level"
        cmd=[sys.executable,*(['-O'] if optimized else []),str(APP),"--data",str(data)]
        def start():
            s=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            return s,s.stdout.readline().strip().rstrip("/")
        s,root=start()
        def api(path,m=None,status=200,extra=None,raw=False):
            b=json.dumps(m).encode() if m is not None else None
            url=root+path
            request=Request(url,b,headers={"Content-Type":"application/json",**(extra or {})})
            try: r=urlopen(request,timeout=15)
            except HTTPError as e: r=e
            with r:
                self.assertEqual(r.code,status,r.read().decode(errors='replace') if r.code!=status else "")
                if raw:
                    payload=r.read()
                    if isinstance(raw,str): self.assertEqual(r.headers['Content-Disposition'],raw)
                    return payload
                return json.loads(r.read())
        payload=MEASURED
        def review():return {"measurements":payload,"ticket":api("/review",payload)["ticket"]}
        try:
            api("/",raw=True)
            api("/review",{**payload,"units":"cm"},422)
            api("/review",{**payload,"ifc":True},422)
            api("/review",{**payload,"levels":[payload["levels"][0],{**payload["levels"][1],"ffl_mm":3120}]},422)
            api("/review",payload,422,extra={"Origin":"http://example.invalid"})
            api("/review",payload,403,extra={"Host":"example.invalid"})
            reviewed=review()
            self.assertEqual(list(data.glob("[a-f0-9]*.json")),[])
            api("/create",{**reviewed,"measurements":{**payload,"length_mm":12000}},422)
            cancelled=review(); api("/cancel",cancelled);api("/create",cancelled,422)
            doc=api("/create",reviewed,201)
            self.assertTrue(doc["exterior_locked"]);self.assertEqual(doc["revision"],1)
            self.assertEqual(api("/create",reviewed),doc)
            at="/p/"+doc["id"]
            if not doc["capabilities"]["ifc"]:
                api(at+"/ifc",status=404)
            api(at+"/ifc?revision=2",status=404)
            api("/edit",payload,404)
            r1=readback(api(at+"/step",raw='attachment; filename="measured-two-level-r1.step"'));self.assertEqual(len(r1),10)
            self.assertEqual(api(at+"/model"),doc)
            record=data/(doc["id"]+".json")
            original=record.read_bytes()
            unowned=Path(tmp)/"unowned.json"; unowned.write_bytes(original);unowned.chmod(0o600)
            record.unlink();record.symlink_to(unowned)
            api(at+"/model",status=422);api(at+"/step",status=422)
            api("/create",reviewed,422)
            self.assertEqual(unowned.read_bytes(),original)
            record.unlink()
            os.mkfifo(record,0o600)
            api(at+"/model",status=422);api(at+"/step",status=422)
            record.unlink()
            for corrupt in (
                b'{"revision":1,'+original[1:],
                b'['+original+b']',
                original.replace(b'"revision":1',b'"revision":true'),
                original.replace(b'11940',b'12000'),
                b'{"bad":NaN}',
                b'{"bad":1e999}',
                b"x" * 8193,
            ):
                record.write_bytes(corrupt);record.chmod(0o600)
                api(at+"/model",status=422);api(at+"/step",status=422)
            record.write_bytes(original)
            s.terminate();s.wait(timeout=10);s.stdout.close()
            s,root=start()
            api("/create",reviewed,422)
            self.assertEqual(api(at+"/model"),doc)
        finally:
            s.terminate();s.wait(timeout=10);s.stdout.close()

if __name__=="__main__": unittest.main()
