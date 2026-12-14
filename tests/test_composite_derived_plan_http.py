"""Synthetic loopback test for the optional sealed six-room DXF."""
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from pathlib import Path
import subprocess,sys,unittest

import ezdxf
from composite_authority import ACK
import test_six_room_save_http as base

class TestDerivedCompositeDXF(unittest.TestCase):
    for member in ("setUp","request","call","reject","snapshot","seed"):
        locals()[member]=getattr(base.SaveSix,member)
    stop=staticmethod(base.SaveSix.stop)
    def launch(self,*flags):
        entry=Path(__file__).resolve().parents[1]/"archi"/"app.py"
        args=[sys.executable,str(entry),"--port","0","--data",str(self.store),*flags]
        proc=subprocess.Popen(args,text=True,stdout=subprocess.PIPE)
        self.addCleanup(self.stop,proc)
        line=proc.stdout.readline().strip()
        self.assertIn("http://127.0.0.1:",line)
        self.origin=line.split()[-1]
        return proc

    def test_opt_in_edited_native_outlines_with_original_unchanged(self):
        off=self.launch("--enable-measured-composite-save")
        pid,at,_,packet=self.seed()
        old_step=self.call(at+"/export/step?revision=2")
        old_sheet=self.call(at+"/drawings/C101?revision=2")
        review=self.call(at+"/six-room-save/prepare",packet)
        saved=self.call(at+"/six-room-save/apply",{"draft":packet,"approval":review["approval"],ACK:True})
        path=at+"/export/split-plan-dxf"
        self.assertNotIn("split-plan-dxf",saved["export_formats"])
        self.reject(path+"?revision=3",None,422)
        native=self.call(at+"/export/step?revision=3")
        self.stop(off)
        self.launch("--enable-six-room-plan-dxf")
        self.assertIn("split-plan-dxf",self.call(at)["export_formats"])
        self.assertNotIn("split-plan-dxf",self.call(at+"?revision=2").get("export_formats",[]))
        for suffix in ("","?revision=2","?revision=3&z=1200","?revision=3&revision=3"):
            self.reject(path+suffix,None,422)
        self.reject(at+"/export/split-plan-a3?revision=3",None,422)
        self.reject(at+"/export/ifc?revision=3",None,422)
        before=self.snapshot()
        def download(_):
            raw,headers=self.request(path+"?revision=3")
            self.assertEqual(headers.get_content_type(),"application/dxf")
            self.assertIn("archi-six-room-r3-derived-z1000-plan.dxf",headers["Content-Disposition"])
            doc=ezdxf.read(StringIO(raw.decode("ascii")))
            self.assertEqual((doc.units,doc.header["$MEASUREMENT"]),(4,1))
            layer={}
            for ent in doc.modelspace():
                self.assertEqual(ent.dxftype(),"LWPOLYLINE")
                self.assertTrue(ent.closed)
                coords=[tuple(float(v) for v in point) for point in ent.get_points("xy")]
                bounds=(min(p[0] for p in coords),min(p[1] for p in coords),
                        max(p[0] for p in coords),max(p[1] for p in coords))
                layer.setdefault(ent.dxf.layer,[]).append(bounds)
            self.assertEqual((sum(map(len,layer.values())),len(layer)),(21,14))
            return {key:sorted(rows) for key,rows in layer.items()}
        with ThreadPoolExecutor(max_workers=2) as pool:
            cut,other=list(pool.map(download,range(2)))
        self.assertEqual(cut,other)
        self.assertEqual(cut["ARCHI_CUT_WALK_WALL_NORTH"],[(4310,9100,5735,9290),
            (6665,9100,9635,9290),(10565,9100,11990,9290)])
        self.assertEqual(cut["ARCHI_CUT_WALK_WALL_WEST"],[(4310,3200,4500,4850),
            (4310,5750,4500,6550),(4310,7450,4500,9100)])
        self.assertEqual(self.call(at+"/export/step?revision=3"),native)
        self.assertEqual(self.call(at+"/export/step?revision=2"),old_step)
        self.assertEqual(self.call(at+"/drawings/C101?revision=2"),old_sheet)
        self.assertEqual([row["revision"] for row in self.call(at+"/history")["revisions"]],[3,2,1])
        self.assertEqual(self.snapshot(),before)
