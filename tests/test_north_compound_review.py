"""Actual read-only two-step North preview with unchanged native artifacts."""
import unittest

import test_north_composer_http as harness
from test_north_split_review_http import BASE,create,draft

PHRASE="Make the Music Room 200 mm wider and center its doorway."
# Keep all outer dimensions and room/door marks, but use an independently
# modeled wider *initial* court so its verified North walk reaches the
# proposed centered aperture. The previous, narrower fixture must refuse.
REACHABLE=BASE.replace("open court 4.7 m by","open court 7.1 m by")


class TestNorthCompoundReview(unittest.TestCase):
    for name in ("setUp","request","call","reject","snapshot","split","launch"):
        locals()[name]=getattr(harness.TestNorthComposer,name)
    stop=staticmethod(harness.TestNorthComposer.stop)

    def test_two_steps_use_one_source_and_leave_existing_signed_single_edit_untouched(self):
        self.launch(True)
        initial=create(self,REACHABLE)
        pid=initial["id"]; at="/api/projects/"+pid
        locked=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        params=draft(locked)
        proposed=self.call(at+"/north-split-review",params)
        project=self.call(at+"/north-split-review/apply",{"draft":params,"review_token":proposed["review_token"],
                        "acknowledge_read_only":True})
        self.assertEqual(project["revision"],3)
        chat=at+"/north-edit-chat/propose"
        ask=lambda s,n=3:self.call(chat,{"base_revision":n,"instruction":s})
        self.assertTrue(self.call(at)["project_features"]["north_compound_review"])
        saved_plan=self.call(at+"/export/split-plan?revision=3")
        saved_step=self.call(at+"/export/step?revision=3")
        before=self.snapshot()
        pending=ask("Move the divider between Music Room and Guest Room 25 east")["result"]
        compound=ask(PHRASE)
        self.assertEqual((compound["kind"],compound["project_id"],compound["base_revision"],compound["committed"]),
                         ("north_chat_compound_review",pid,3,False),compound)
        review=compound["result"]
        self.assertEqual(set(review),{"rooms","divider","door","recorded","source_sha256"})
        self.assertRegex(review["source_sha256"],r"^[a-f0-9]{64}$")
        self.assertEqual([(r["from_mm"],r["to_mm"]) for r in review["rooms"]],[(7850,8050),(7890,7690)])
        self.assertEqual([(r["from_area_mm2"],r["to_area_mm2"]) for r in review["rooms"]],
                         [(22137000,22701000),(22249800,21685800)])
        self.assertEqual(review["divider"],{"id":"room_divider_north_split","delta_mm":200})
        self.assertEqual(review["door"],{"id":"portal_north_west","room_id":"room_north_west",
            "host":"walk_wall_north","before_station_mm":[5735,6665],"after_station_mm":[3750,4680],
            "before_center_mm":6200,"after_center_mm":4215,"delta_mm":-1985})
        self.assertTrue(all(review["recorded"].values()))
        self.assertEqual(ask('Make the "Music Room" 20 cm wider and centre its doorway'),compound)
        self.assertNotIn("review_token",str(compound));self.assertNotIn("operation",str(compound))
        self.assertEqual(self.call(at+"/export/split-plan?revision=3"),saved_plan)
        self.assertEqual(self.call(at+"/export/step?revision=3"),saved_step)
        self.assertEqual(self.snapshot(),before)
        self.reject(at+"/five-room-divider/apply",review,422)
        self.reject(at+"/five-room-door/apply",review,422)
        self.reject(at+"/north-edit-chat/apply",review,404)
        # The read-only route neither cancels nor uses any signed or clarification domain.
        single=self.call(at+"/five-room-divider/propose",{"clarification_token":pending["clarification_token"],"answer":"mm"})
        self.assertEqual(single["operation"]["delta_mm"],25)
        self.assertEqual(ask(PHRASE),compound)
        applied=self.call(at+"/five-room-divider/apply",{"operation":single["operation"],"review_token":single["review_token"]})
        self.assertEqual(applied["revision"],4)
        self.assertEqual(applied["model"]["portals"],project["model"]["portals"])
        self.reject(chat,{"base_revision":3,"instruction":PHRASE},422)
        self.assertEqual(self.call(at+"/export/step?revision=3"),saved_step)
        self.assertEqual(self.call(at+"/export/split-plan?revision=3"),saved_plan)

    def test_failed_ambiguous_extra_and_half_mm_never_return_partial(self):
        self.launch(True)
        _,at,_=self.split()
        chat=at+"/north-edit-chat/propose"
        before=self.snapshot()
        for phrase,expected in [
            (PHRASE,"fixed jamb"),
            ("Make Music Room and Guest Room 200 mm wider and center its doorway","exact"),
            ("Make the Music Room 15,000 mm wider and center its doorway","Step 1"),
            ("Make the Music Room 3000 mm wider and center its doorway","Step 1"),
            ("Make the Music Room 201 mm wider and center its doorway","half millimetre"),
            ("Make the Music Room 200 mm wider and then center its doorway","no extra clauses"),
            (PHRASE.rstrip(".")+" and remove the divider","no extra clauses"),
        ]:
            with self.subTest(phrase=phrase):
                out=self.call(chat,{"base_revision":3,"instruction":phrase})
                self.assertEqual(out["kind"],"north_chat_no_action")
                self.assertFalse(out["committed"])
                self.assertIn(expected,out["reason"])
                self.assertIn("No edits saved.",out["reason"])
                self.assertNotIn("result",out)
        self.assertEqual(self.snapshot(),before)
