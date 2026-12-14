"""Archived V3 clear-side and doorway measurements checked by finite native STEP slices."""
import unittest

import test_dxf_spanning_divider as fixture
import test_ifc as native
import test_project_chat as brief
from test_dxf import read_step
from spanning_space_report import _native_rect
from section_view import SectionError


class SpanningSpaceReport(unittest.TestCase):
    setUp=fixture.SpanningDividerQA.setUp
    req=fixture.SpanningDividerQA.req
    upload=fixture.SpanningDividerQA.upload
    snapshot=fixture.SpanningDividerQA.snapshot
    rejected=fixture.SpanningDividerQA.rejected

    def cut(self,at,rev,z,axis="z"):
        code,result=self.req(at+f"/section?axis={axis}&coordinate_mm={z}&revision={rev}")
        self.assertEqual(code,200)
        self.assertEqual((result["source_revision"],result["plane"]["coordinate_mm"]),(rev,z))
        return result

    def finite_area(self,solids,rect,at):
        """Independent 20 mm through-volume divided by thickness, no graph helpers."""
        x,y,a,b=rect
        slice=native.box(x,y,at-10,a,b,at+10)
        return sum(native.common_volume(shape,slice) for shape in solids)/20

    def assert_reference(self,solids,report,sides,which,station,z,threshold):
        self.assertEqual(report["status"],"verified")
        self.assertEqual([(r["side"],r["bounds_mm"],r["area_mm2"]) for r in report["zones"]],sides)
        p=report["passage"]
        self.assertEqual((p["id"],p["host"],p["between"],p["station_axis"],p["sill_mm"],p["clear_width_mm"],p["clear_height_mm"]),
                         ("D57","P17",[v[0] for v in sides],which,0,900,2100))
        self.assertEqual(p["station_mm"],station)
        self.assertEqual(p["threshold_bounds_mm"],threshold)
        self.assertEqual(report["net_zones_area_mm2"],sum(v[2] for v in sides))
        for _,rect,area in sides:
            self.assertAlmostEqual(self.finite_area(solids,rect,z),0,delta=.1)
            self.assertEqual((rect[2]-rect[0])*(rect[3]-rect[1]),area)
        self.assertAlmostEqual(self.finite_area(solids,threshold,z),0 if z<2100 else 108000,delta=.1)
        # Floor patch is independently present under the real threshold.
        self.assertAlmostEqual(self.finite_area(solids,threshold,-10),108000,delta=.1)
        self.assertEqual(p["open_at_cut"],z<2100)
        self.assertEqual(p["threshold_clear_mm2_at_cut"],108000 if z<2100 else 0)

    def test_below_above_and_signed_shift_keep_side_areas_and_native_archives(self):
        project=self.upload(fixture.original_drawing())
        self.assertTrue(project["policy"]["exterior_locked"])
        at="/api/projects/"+project["id"]
        old=self.req(at+"/export/step?revision=1")[1]
        old_model=read_step(old,self.folder)
        frozen=self.snapshot()
        old_low=self.cut(at,1,1000)["space_report"]
        old_high=self.cut(at,1,2300)["space_report"]
        sides=[("south",[200,200,7800,2540],17784000),("north",[200,2660,7800,5800],23864000)]
        for report,z in ((old_low,1000),(old_high,2300)):
            self.assert_reference(old_model,report,sides,"x",[3150,4050],z,[3150,2540,4050,2660])
            self.assertTrue(report["recorded_exterior_locked"])
            band=[200,2540,7800,2660]
            self.assertEqual(report["divider_occupied_mm2"],804000 if z==1000 else 912000)
            self.assertAlmostEqual(self.finite_area(old_model,band,z),report["divider_occupied_mm2"],delta=.1)
        self.assertEqual(self.cut(at,1,2830)["space_report"]["status"],"unavailable")
        self.assertEqual(self.cut(at,1,-70)["space_report"]["status"],"unavailable")
        self.assertNotIn("space_report",self.cut(at,1,2650,axis="x"))
        self.rejected(at+"/section?axis=z&coordinate_mm=2100&revision=1",None,422)
        self.rejected(at+"/section?axis=z&coordinate_mm=1000&revision=7",None,404)
        self.assertEqual(self.snapshot(),frozen)
        body={"revision":1,"instruction":fixture.INSTRUCTION}
        proposed=self.req(at+"/chat/propose",body)[1]
        self.assertEqual(self.snapshot(),frozen)
        edited=self.req(at+"/chat/apply",{**body,"proposal_token":proposed["proposal_token"]})[1]
        self.assertEqual((edited["revision"],edited["policy"]),(2,{"exterior_locked":True}))
        new_model=read_step(self.req(at+"/export/step?revision=2")[1],self.folder)
        self.assertTrue(self.req(at+"/rules",{"revision":2,"exterior_locked":False})[1]["revision"]==3)
        sealed=self.snapshot()
        new_low=self.cut(at,2,1000)["space_report"]
        new_high=self.cut(at,2,2300)["space_report"]
        for report,z in ((new_low,1000),(new_high,2300)):
            self.assert_reference(new_model,report,sides,"x",[3550,4450],z,[3550,2540,4450,2660])
            self.assertTrue(report["recorded_exterior_locked"])
        self.assertFalse(self.cut(at,3,1000)["space_report"]["recorded_exterior_locked"])
        self.assertEqual(old_low,self.cut(at,1,1000)["space_report"])
        self.assertEqual(old_high,self.cut(at,1,2300)["space_report"])
        self.assertEqual(old,self.req(at+"/export/step?revision=1")[1])
        comparison=self.req(at+"/compare?from_revision=1&to_revision=2")[1]
        self.assertEqual([(row["layer"],row["added_mm3"],row["removed_mm3"])
                         for row in comparison["layers"] if row["status"]!="unchanged"],
                         [("partition_p17",100800000,100800000)])
        self.assertEqual(self.snapshot(),sealed)

    def test_other_axis_has_exact_zones_and_non_v3_omits_report(self):
        project=self.upload(fixture.original_drawing(axis="y"))
        at="/api/projects/"+project["id"]
        old=self.req(at+"/export/step?revision=1")[1]
        solids=read_step(old,self.folder)
        frozen=self.snapshot()
        sides=[("west",[200,200,4440,5800],23744000),("east",[4560,200,7800,5800],18144000)]
        for z in (1000,2300):
            self.assert_reference(solids,self.cut(at,1,z)["space_report"],sides,"y",[3150,4050],z,
                                  [4440,3150,4560,4050])
        self.assertEqual(self.snapshot(),frozen)
        plain=self.req("/api/projects/from-brief",{"brief":brief.BRIEF})[1]
        other="/api/projects/"+plain["id"]
        unchanged=self.snapshot()
        self.assertNotIn("space_report",self.cut(other,1,1000))
        self.assertEqual(self.snapshot(),unchanged)


class DividerContours(unittest.TestCase):
    def test_collinear_split_points_are_allowed_but_diagonals_are_not(self):
        outline={"role":"outer","closed":True}
        self.assertEqual(_native_rect({**outline,"points_mm":[
            [0,0],[2,0],[4,0],[4,3],[4,6],[0,6],[0,0]
        ]}),(0,0,4,6))
        for corrupt in (
            [[0,0],[4,0],[0,6],[4,6],[0,0]],
            [[0,0],[4,0],[4,6],[0,6],[4,3],[0,0]],
            [[0,0],[4,0],[4,6],[0,6],[0,0],[0,0]],
        ):
            with self.subTest(corrupt=corrupt),self.assertRaises(SectionError):
                _native_rect({**outline,"points_mm":corrupt})
