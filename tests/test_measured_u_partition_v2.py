"""Measured U one signed wall addition with an exact immutable base."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from OCP.BRepCheck import BRepCheck_Analyzer
from test_dxf import read_step
import test_ifc as occ
from test_measured_l_experimental import call
import test_measured_l_v2_experimental as lv
from test_measured_u_patio_experimental import U, MEASURED


class MeasuredUCompletePartition(unittest.TestCase):
    process=lv.MeasuredLV2.process
    stop=staticmethod(lv.MeasuredLV2.stop)

    def test_notch_crossing_refused_and_revision_archive_exact_after_restart(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            store=root/"owned"
            proc,origin=self.process(store)
            def get(path,payload=None,expected=200):
                code,raw,h=call(origin,path,payload)
                self.assertEqual(code,expected,raw[:220])
                return raw,h
            def parsed(path,payload=None,expected=200):
                return json.loads(get(path,payload,expected)[0])
            review=parsed(U+"/review",MEASURED)
            saved=parsed(U+"/create",{"measurements":MEASURED,"ticket":review["ticket"]},201)
            at=U+"/p/"+saved["id"]
            raw1,headers=get(at+"/r/1/step")
            plan1,_=get(at+"/r/1/plan-dxf")
            before=lv.snapshot(store)
            patch={"axis":"x","start_mm":9300,"end_mm":13000,"centerline_mm":7000,
                   "thickness_mm":181,"height_mm":2350}
            path=at+"/interior"
            candidate={"revision":1,"partition":patch}
            get(path+"/propose",{**candidate,"partition":{**patch,"start_mm":1000}},422)
            get(path+"/propose",{**candidate,"partition":{**patch,"start_mm":8965}},422)
            get(lv.V2+"/p/"+saved["id"]+"/interior/propose",candidate,404)
            first=parsed(path+"/propose",candidate)
            self.assertFalse(first["committed"])
            signed={**candidate,"ticket":first["ticket"]}
            get(path+"/apply",{**signed,"partition":{**patch,"centerline_mm":7001}},422)
            get(path+"/cancel",signed)
            get(path+"/apply",signed,422)
            self.assertEqual(lv.snapshot(store),before)
            first=parsed(path+"/propose",candidate)
            signed={**candidate,"ticket":first["ticket"]}
            committed=parsed(path+"/apply",signed,201)
            self.assertEqual((committed["id"],committed["revision"],committed["exterior_locked"]),(saved["id"],2,True))
            get(path+"/apply",signed,409)
            get(at+"/r/2/plan-dxf",expected=404)
            get(at+"/r/2/ifc",expected=404)
            self.assertEqual(parsed(at+"/history")["revisions"],[1,2])
            raw2,headers=get(at+"/r/2/step")
            self.assertEqual(headers["Content-Disposition"],'attachment; filename="measured-u-patio-r2.step"')
            r1=sorted(read_step(raw1,root),key=occ.volume)
            r2=sorted(read_step(raw2,root),key=occ.volume)
            self.assertEqual((len(r1),len(r2)),(2,3))
            self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in r1+r2))
            for a,b in zip(r1,r2[1:]):
                self.assertAlmostEqual(occ.volume(a),occ.common_volume(a,b),delta=.1)
                self.assertAlmostEqual(occ.volume(a),occ.volume(b),delta=.1)
            target=occ.box(9300,6909.5,0,13000,7090.5,2350)
            self.assertAlmostEqual(occ.volume(r2[0]),3700*181*2350,delta=.1)
            self.assertAlmostEqual(occ.common_volume(target,r2[0]),occ.volume(target),delta=.1)
            notch=occ.box(3411,4751,-190,8749,9459,3050)
            self.assertTrue(all(occ.common_volume(s,notch)<.01 for s in r2))
            after=lv.snapshot(store)
            self.assertEqual(set(after)-set(before),{saved["id"]+".r2.json"})
            self.assertTrue(all(after[k]==before[k] for k in before))
            self.stop(proc)
            _,origin=self.process(store)
            self.assertEqual(get(at+"/r/1/step")[0],raw1)
            self.assertEqual(get(at+"/r/1/plan-dxf")[0],plan1)
            self.assertEqual(get(at+"/r/2/step")[0],raw2)
            self.assertEqual(lv.snapshot(store),after)
