"""Editable DWG-independent plan linework for two explicit committed L revisions."""
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import ezdxf
from test_measured_l_experimental import call
import test_measured_l_v2_experimental as lv
from test_dxf import read_step
import test_ifc as solid


class DerivedLPlan(unittest.TestCase):
    process=lv.MeasuredLV2.process
    stop=staticmethod(lv.MeasuredLV2.stop)
    create=lv.MeasuredLV2.create

    def test_explicit_r2_r3_partition_contours_match_archived_step_without_writes(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            store=folder/"archive"
            p,origin=self.process(store)
            at,_=self.create(origin,store)
            def get(path,payload=None,status=200):
                code,data,headers=call(origin,at+path,payload)
                self.assertEqual(code,status,data[:200])
                return data,headers
            archived_r1=get("/r/1/plan-dxf")[0]
            for revision,key,value in ((1,"partition",lv.PART),(2,"centerline_mm",5070)):
                edit={"revision":revision,key:value}
                ticket=json.loads(get("/interior/propose",edit)[0])["ticket"]
                self.assertEqual(json.loads(get("/interior/apply",{**edit,"ticket":ticket},201)[0])["revision"],revision+1)
            saved=lv.snapshot(store)
            for route in ("/derived-plan-dxf","/r/1/derived-plan-dxf","/r/4/derived-plan-dxf",
                          "/r/2/plan-dxf","/r/3/derived-plan-dxf?unsafe=1"):
                get(route,status=404)
            snapshot=ezdxf.read(StringIO(archived_r1.decode("ascii")))
            old={e.dxf.layer:set(e.get_points("xy")) for e in snapshot.modelspace()}
            self.assertEqual(set(old),{"ARCHI_L_OUTER","ARCHI_L_INNER"})
            for rev,center in ((2,4990),(3,5070)):
                route=f"/r/{rev}"
                raw,headers=get(route+"/derived-plan-dxf")
                self.assertEqual(headers["Content-Disposition"],f'attachment; filename="measured-l-v2-r{rev}-derived-plan.dxf"')
                dxf=ezdxf.read(StringIO(raw.decode("ascii")))
                self.assertEqual((dxf.units,dxf.header["$MEASUREMENT"],len(dxf.modelspace())),(4,1,3))
                self.assertFalse(dxf.audit().errors)
                rows={e.dxf.layer:e for e in dxf.modelspace()}
                for k,pts in old.items(): self.assertEqual(set(rows[k].get_points("xy")),pts)
                p01=rows["ARCHI_PARTITION_P01"]
                self.assertTrue(p01.closed)
                pts=set(p01.get_points("xy"))
                self.assertEqual(pts,{(x,y) for x in (820,4470) for y in (center-60.5,center+60.5)})
                part=min(read_step(get(route+"/step")[0],folder),key=solid.volume)
                x,y,z,X,Y,Z=solid.bounds(part)
                self.assertEqual(tuple(round(v,5) for v in (x,y,z,X,Y,Z)),(820,center-60.5,0,4470,center+60.5,2485))
            self.assertEqual(get("/r/1/plan-dxf")[0],archived_r1)
            self.assertEqual(lv.snapshot(store),saved)
