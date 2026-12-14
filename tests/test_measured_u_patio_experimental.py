"""One explicit patio profile, archive isolation, and independently reopened native geometry."""
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import ezdxf
from OCP.BRepCheck import BRepCheck_Analyzer
from test_dxf import read_step
import test_ifc as occ
from test_measured_l_experimental import call
import test_measured_l_v2_experimental as lv

V2, snapshot = lv.V2, lv.snapshot

U = V2 + "/patio"
OUTER = [(365,-780),(14425,-780),(14425,8680),(9115,8680),
         (9115,3970),(3775,3970),(3775,8680),(365,8680)]
INNER = [(580,-565),(14210,-565),(14210,8465),(9330,8465),
         (9330,3755),(3560,3755),(3560,8465),(580,8465)]
MEASURED = {"outer":OUTER,"inner":INNER,"outer_closed":True,"inner_closed":True,
            "units":"mm","thickness":215,"height":3050,"slab":190}

import unittest
class MeasuredUPatio(unittest.TestCase):
    process = lv.MeasuredLV2.process
    stop = staticmethod(lv.MeasuredLV2.stop)
    create_l = lv.MeasuredLV2.create

    def test_native_patio_notch_and_sealed_restart_preserve_l_archive(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            store = root / "v2"
            proc, url = self.process(store)
            l, lid = self.create_l(url,store)
            def get(route, payload=None, code=200):
                status, raw, headers = call(url,route,payload)
                self.assertEqual(status,code,raw[:200])
                return raw,headers
            previous = snapshot(store)
            lstep = get(l+"/r/1/step")[0]
            lplan = get(l+"/r/1/plan-dxf")[0]
            get(U+"/p/"+lid+"/r/1/step",code=404)
            get(V2+"/review",MEASURED,422)
            offer = json.loads(get(U+"/review",MEASURED)[0])
            self.assertFalse(offer["committed"])
            signed = {"measurements":MEASURED,"ticket":offer["ticket"]}
            get(U+"/create",{**signed,"measurements":{**MEASURED,"wall_height_mm":3051}},422)
            get(U+"/cancel",signed)
            get(U+"/create",signed,422)
            for changes in ({"outer_closed":False},{"height":None},{"units":"ft"},
                            {"inner":[*INNER[:4],(9331,3755),*INNER[5:]]}):
                get(U+"/review",{**MEASURED,**changes},422)
            self.assertEqual(snapshot(store),previous)
            offer = json.loads(get(U+"/review",MEASURED)[0])
            signed = {"measurements":MEASURED,"ticket":offer["ticket"]}
            saved = json.loads(get(U+"/create",signed,201)[0])
            path = U+"/p/"+saved["id"]+"/r/1"
            self.assertFalse(saved["capabilities"]["write_geometry"])
            actual, headers = get(path+"/step")
            dxf, dxf_headers = get(path+"/plan-dxf")
            self.assertEqual(headers["Content-Disposition"],'attachment; filename="measured-u-patio-r1.step"')
            self.assertEqual(dxf_headers["Content-Disposition"],'attachment; filename="measured-u-patio-r1.plan.dxf"')
            self.assertEqual(get(V2+"/p/"+saved["id"]+"/r/1/step",code=404)[0][:1],b"{")
            get(V2+"/p/"+saved["id"]+"/interior/propose",{"revision":1,"partition":{}},404)
            get(path+"/ifc",code=404)
            shapes = read_step(actual,root)
            self.assertEqual(len(shapes),2)
            self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in shapes))
            slab,wall=sorted(shapes,key=occ.volume)
            self.assertAlmostEqual(occ.volume(slab),20492678000,delta=.03)
            self.assertAlmostEqual(occ.volume(wall),36459700000,delta=.03)
            void=occ.box(3411,4751,-190,8749,9459,3050)
            self.assertLess(occ.common_volume(void,slab),1)
            self.assertLess(occ.common_volume(void,wall),1)
            self.assertLess(occ.common_volume(slab,wall),1)
            inside=occ.box(1000,1000,-190,3000,2500,0)
            self.assertAlmostEqual(occ.common_volume(inside,slab),occ.volume(inside),delta=.03)
            planar=ezdxf.read(StringIO(dxf.decode("ascii")))
            self.assertEqual((planar.units,len(planar.modelspace())),(4,2))
            for line, supplied, layer in zip(planar.modelspace(),(OUTER,INNER),("ARCHI_U_OUTER","ARCHI_U_INNER")):
                self.assertTrue(line.closed)
                self.assertEqual(line.dxf.layer,layer)
                self.assertEqual(set(line.get_points("xy")),{(x-365,y+780) for x,y in supplied})
            after=snapshot(store)
            self.assertEqual(len(after),len(previous)+1)
            self.assertTrue(all(after[k]==v for k,v in previous.items()))
            self.stop(proc)
            _,url=self.process(store)
            get(U+"/create",signed,422)
            self.assertEqual(get(path+"/step")[0],actual)
            self.assertEqual(get(path+"/plan-dxf")[0],dxf)
            self.assertEqual(get(l+"/r/1/step")[0],lstep)
            self.assertEqual(get(l+"/r/1/plan-dxf")[0],lplan)
            self.assertEqual(snapshot(store),after)
