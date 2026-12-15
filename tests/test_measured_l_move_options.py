"""Read-only measured-L alternatives across real sealed source profiles."""
from hashlib import sha256
import json
from io import StringIO

import ezdxf
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_dxf import read_step
from test_ifc import common_volume, volume
from test_measured_l_dxf_selection import choose
from test_measured_l_experimental import call
from test_measured_l_handoff_sources import source
import test_measured_l_v2_experimental as archive
from test_measured_l_v2_experimental import V2, snapshot


class MeasuredLMoveOptions(unittest.TestCase):
    process = archive.MeasuredLV2.process
    stop = staticmethod(archive.MeasuredLV2.stop)

    def test_exact_both_options_across_three_eligible_sources_and_pinned_reads(self):
        cases = (
            ((10200, 7400, 6300, 3950, 200, 4, 1), False, "x", 7600, "mm"),
            ((9800, 7750, 6100, 3820, 190, 5, 10), True, "y", 4600, "cm"),
            ((11800, 8350, 7200, 4280, 220, 6, 1000), False, "x", 6800, "m"),
        )
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            store=folder/"private"
            proc,origin=self.process(store)
            second_origin=None

            def request(route,payload=None,expected=200,at=None,as_bytes=False):
                status,data,_=call(at or origin,route,payload)
                self.assertEqual(status,expected,data[:200])
                return data if as_bytes else json.loads(data)

            for dims,reflected,wall_axis,last,length_unit in cases:
                with self.subTest(unit=length_unit):
                    raw=source(*dims,reflect=reflected)
                    dxf=choose(raw)
                    pre=request(V2+"/review-dxf",dxf)
                    r1=request(V2+"/create",{"dxf":dxf,"ticket":pre["ticket"]},201)
                    self.assertEqual(r1["dxf_source"]["source_length_unit"],length_unit)
                    self.assertEqual(r1["dxf_source"]["source_sha256"],sha256(raw).hexdigest())
                    self.assertNotIn("ticket",r1)
                    at=V2+"/p/"+r1["id"]
                    route=at+"/interior/compare-options"
                    norm="y" if wall_axis=="x" else "x"
                    compare={"revision":2,"normal_axis":norm,"centerlines_mm":[2050,2280]}
                    request(route,compare,409)
                    p={"axis":wall_axis,"start_mm":920,"end_mm":last,"centerline_mm":1900,
                       "thickness_mm":120,"height_mm":2300}
                    instructions={"revision":1,"partition":p}
                    preview=request(at+"/interior/propose",instructions)
                    r2=request(at+"/interior/apply",{**instructions,"ticket":preview["ticket"]},201)
                    self.assertEqual(r2["partition"],p)
                    prior=snapshot(store)
                    downloads=["/r/1/step","/r/1/plan-dxf","/r/2/step"]
                    baseline={rel:request(at+rel,as_bytes=True) for rel in downloads}
                    def derived_geometry():
                        # The existing derived writer adds fresh DXF metadata.
                        # Compare the full explicit model-space geometry, not timestamps.
                        doc=ezdxf.read(StringIO(request(at+"/r/2/derived-plan-dxf",as_bytes=True).decode("ascii")))
                        return doc.units, [(e.dxftype(),e.dxf.layer,e.closed,
                                            [tuple(v) for v in e.get_points("xyb")])
                                           for e in doc.modelspace().query("LWPOLYLINE")]
                    derived=derived_geometry()
                    self.assertTrue(derived[1])
                    actual=request(route,compare)
                    self.assertEqual(actual.keys(),{"kind","id","revision","revision_sha256","partition",
                                                   "normal_axis","current_centerline_mm","exterior_locked","committed","options"})
                    self.assertEqual((actual["id"],actual["revision"],actual["partition"],actual["normal_axis"]),
                                     (r1["id"],2,"P01",norm))
                    self.assertEqual(actual["revision_sha256"],sha256(prior[r1["id"]+".r2.json"]).hexdigest())
                    self.assertEqual(actual["current_centerline_mm"],1900)
                    self.assertIs(actual["exterior_locked"],True)
                    self.assertIs(actual["committed"],False)
                    for position,expected in zip(actual["options"],compare["centerlines_mm"]):
                        self.assertEqual(position["centerline_mm"],expected)
                        self.assertEqual(position["delta_mm"],expected-1900)
                        self.assertEqual(position["added_mm3"],(last-920)*2300*120)
                        self.assertEqual(position["removed_mm3"],position["added_mm3"])
                    for bad in ({**compare,"normal_axis":wall_axis},{**compare,"centerlines_mm":[2050,2050]},
                                {**compare,"centerlines_mm":[1900,2050]},{**compare,"centerlines_mm":[1900.5,2050]},
                                {**compare,"lease":"not from this endpoint"}):
                        rejected=request(route,bad,422)
                        self.assertNotIn("options",rejected)
                        self.assertNotIn("ticket",rejected)
                    if length_unit=="mm":
                        rejected=request(route,{**compare,"centerlines_mm":[2050,6000]},422)
                        self.assertIn("Option B",rejected["error"])
                        self.assertNotIn("options",rejected)
                    request(route.replace(r1["id"],"a"*32),compare,404)
                    request(at+"/interior/apply",{"revision":2,"centerline_mm":2050,"ticket":actual},422)
                    self.assertEqual(snapshot(store),prior)
                    selected={"revision":2,"centerline_mm":2280}
                    token=request(at+"/interior/propose",selected)["ticket"]
                    if second_origin is None:
                        _,second_origin=self.process(store)
                    # Another local process can commit; an earlier fresh preview cannot publish twice.
                    token2=request(at+"/interior/propose",selected,at=second_origin)["ticket"]
                    saved=request(at+"/interior/apply",{**selected,"ticket":token2},201,at=second_origin)
                    self.assertEqual(saved["revision"],3)
                    request(at+"/interior/apply",{**selected,"ticket":token},409)
                    request(route,compare,409)
                    request(at+"/interior/propose",selected,409)
                    self.assertEqual(set(snapshot(store))-set(prior),{r1["id"]+".r3.json"})
                    self.assertEqual({k:snapshot(store)[k] for k in prior},prior)
                    self.assertEqual({rel:request(at+rel,as_bytes=True) for rel in downloads},baseline)
                    self.assertEqual(derived_geometry(),derived)
                    self.assertEqual(saved["measurements"],r1["measurements"])
                    self.assertTrue(saved["exterior_locked"])
                    solids=read_step(baseline["/r/1/step"],folder)
                    later=read_step(request(at+"/r/3/step",as_bytes=True),folder)
                    self.assertEqual((len(solids),len(later)),(2,3))
                    for solid in solids:
                        self.assertEqual(sum(abs(common_volume(solid,q)-volume(solid))<1 for q in later),1)
                    self.stop(proc)
                    proc,origin=self.process(store)
                    self.assertEqual(request(at+"/history")["revisions"],[1,2,3])
                    self.assertEqual({rel:request(at+rel,as_bytes=True) for rel in downloads},baseline)
                    self.assertEqual(derived_geometry(),derived)
