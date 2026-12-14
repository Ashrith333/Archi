"""Original synthetic DXF contours through the V2 seal and existing edit history."""
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from OCP.BRepCheck import BRepCheck_Analyzer
from test_dxf import read_step
import test_ifc as native
from test_measured_l_experimental import call
from test_measured_l_dxf_selection import source, choose, OUT, INNER, MARKER
import test_measured_l_v2_experimental as archive


class MeasuredLV2DxfPicker(unittest.TestCase):
    process=archive.MeasuredLV2.process
    stop=staticmethod(archive.MeasuredLV2.stop)

    def test_signed_source_native_seal_and_same_project_edits(self):
        with TemporaryDirectory() as tmp:
            store=Path(tmp)/"vault"
            proc,root=self.process(store)
            pre=archive.snapshot(store)
            raw=source()
            selected=choose(raw)
            v=archive.V2
            def request(path,body=None):
                code,raw,_=call(root,v+path,body)
                return code,raw
            def submit(path,body=None,status=200):
                code,result=request(path,body)
                self.assertEqual(code,status,result)
                return json.loads(result)
            try:
                inspected=submit("/inspect-dxf",{"dxf_base64":selected["dxf_base64"]})
                self.assertEqual(inspected["source_length_unit"],"cm")
                self.assertEqual([c["index"] for c in inspected["contours"]],[1,2])
                for invalid in (source(hidden=True),source(unitless=True),b"not CAD"):
                    submit("/inspect-dxf",{"dxf_base64":choose(invalid)["dxf_base64"]},422)
                first=submit("/review-dxf",selected)
                ticket=first["ticket"]
                for wrong in (choose(raw.replace(MARKER,b"Different original file")),dict(selected,height=3000),
                              dict(selected,inner_index=1)):
                    submit("/create",{"dxf":wrong,"ticket":ticket},422)
                submit("/cancel",{"dxf":selected,"ticket":ticket})
                submit("/create",{"dxf":selected,"ticket":ticket},422)
                self.assertEqual(archive.snapshot(store),pre)
                ticket=submit("/review-dxf",selected)["ticket"]
                saved=submit("/create",{"dxf":selected,"ticket":ticket},201)
                model=saved["measurements"]
                self.assertEqual(set(map(tuple,model["outer"])),{(int(x*10),int(y*10)) for x,y in OUT})
                self.assertEqual(set(map(tuple,model["inner"])),{(int(x*10),int(y*10)) for x,y in INNER})
                self.assertEqual(saved["source_origin_mm"],[-640,235])
                self.assertEqual(saved["dxf_source"]["source_sha256"],sha256(raw).hexdigest())
                self.assertEqual(model["thickness"],180)
                self.assertEqual(model["height"],2810)
                self.assertEqual(model["slab"],150)
                at="/p/"+saved["id"]
                def pinned(n):
                    return request(at+f"/r/{n}/step")[1]
                r1=pinned(1)
                plan=request(at+"/r/1/plan-dxf")[1]
                for filename in store.glob("*.json"):
                    self.assertNotIn(MARKER,filename.read_bytes())
                    self.assertNotIn(b"dxf_base64",filename.read_bytes())
                    self.assertNotIn(selected["dxf_base64"].encode(),filename.read_bytes())
                for rev,payload in ((2,archive.ASK),(3,{"revision":2,"centerline_mm":5070})):
                    r=submit(at+"/interior/propose",payload)
                    s=submit(at+"/interior/apply",{**payload,"ticket":r["ticket"]},201)
                    self.assertEqual(s["id"],saved["id"])
                    self.assertTrue(s["exterior_locked"])
                    self.assertEqual(s["revision"],rev)
                r2,r3=pinned(2),pinned(3)
                self.stop(proc);proc,root=self.process(store)
                self.assertEqual([pinned(n) for n in (1,2,3)],[r1,r2,r3])
                self.assertEqual(request(at+"/r/1/plan-dxf")[1],plan)
                solidsets=[read_step(out,Path(tmp)) for out in (r1,r2,r3)]
                self.assertEqual([len(solids) for solids in solidsets],[2,3,3])
                for section in solidsets:
                    self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in section))
                    for expected in solidsets[0]:
                        matching=[q for q in section if abs(native.common_volume(expected,q)-native.volume(expected))<1]
                        self.assertEqual(len(matching),1)
                exterior_area=10190*7180-3540*3270
                interior_area=(10190-360)*(7180-360)-3540*3270
                expected=[exterior_area*150,(exterior_area-interior_area)*2810]
                self.assertEqual(sorted(round(native.volume(s)) for s in solidsets[0]),sorted(expected))
            finally:
                self.stop(proc)
