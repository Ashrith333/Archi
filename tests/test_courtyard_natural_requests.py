"""Natural requests use the same precise review, never a silent edit."""
import unittest

import test_courtyard_authoring_intake as drawing
import test_courtyard_atomic_edit as batch
import test_courtyard_two_windows as native

ENTRY = "Could you put the front door on the north instead?"
NAMED = "Could you open a doorway from the North Studio into the Dining Workshop?"
BATCH = ("Move the entrance to the north side first; after that, put W62 on the east wall, "
         "centered 4.34 m along the wall, 970 mm wide and 1.15 m high, sill at 880 mm.")


class CourtyardNaturalRequests(unittest.TestCase):
    helpers = native.CourtyardTwoWindows
    setUp = helpers.setUp
    launch = helpers.launch
    stop = staticmethod(helpers.stop)
    request = helpers.request
    call = helpers.call
    reject = helpers.reject
    snapshot = helpers.snapshot

    def setup_case(self):
        self.launch()
        body = drawing.request_for(drawing.DATA[0])
        token = self.call(drawing.PREVIEW, body)["review_token"]
        saved = self.call(drawing.CREATE, {**body, "review_token": token})
        at = "/api/projects/" + saved["id"]
        return at, at + "/chat"

    def test_front_door_paraphrase_respects_exact_review_and_unchanged_site(self):
        at, chat = self.setup_case()
        frozen = self.snapshot()
        self.reject(chat + "/propose", {"revision": 1, "instruction": ENTRY}, 422)
        self.assertEqual(self.snapshot(), frozen)
        self.call(at + "/rules", {"revision": 1, "exterior_locked": False})
        base = self.call(at)
        frozen = self.snapshot()
        req = {"revision": 2, "instruction": ENTRY}
        canonical = "Move the entrance to the north side"
        plain = self.call(chat + "/propose", req)
        exact = self.call(chat + "/propose", {**req, "instruction": canonical})
        self.assertEqual(plain["operation"], exact["operation"])
        self.assertEqual(plain["operation"]["from_side"], "east")
        self.assertEqual(plain["operation"]["to_side"], "north")
        for bad in ("Put the front door on the north, but keep the outside exactly as it is.",
                    "Do not move the front door to the north.",
                    "Move the front door north.",
                    "Put the front door on the north or west.",
                    "Put the front door on the north and move the site approach.",
                    "Make that opening 850 wide."):
            self.reject(chat + "/propose", {**req, "instruction": bad}, 422)
        self.reject(chat + "/propose", {**req, "revision": 1}, 409)
        self.reject(chat + "/apply", {**req, "instruction": canonical,
                                     "proposal_token": plain["proposal_token"]}, 422)
        self.assertEqual(self.snapshot(), frozen)
        saved = self.call(chat + "/apply", {**req, "proposal_token": plain["proposal_token"]})
        self.assertEqual((saved["id"], saved["revision"], saved["model"]["input"]["entry_side"]),
                         (base["id"], 3, "north"))
        self.assertEqual(saved["model"]["portals"][:-1], base["model"]["portals"][:-1])
        self.assertEqual(saved["authoring_provenance"], base["authoring_provenance"])
        self.assertEqual(self.call(at + "?revision=1")["model"]["input"]["entry_side"], "east")

    def test_natural_named_doorway_reports_measurements_only(self):
        at, chat = self.setup_case()
        req = {"revision": 1, "instruction": NAMED}
        frozen = self.snapshot()
        report = self.call(chat + "/propose", req)
        self.assertEqual(report["kind"], "courtyard_room_link_clarification")
        self.assertEqual(report["host"]["id"], "room_divider_northeast")
        self.assertEqual({r["id"] for r in report["rooms"]}, {"room_north", "room_east"})
        self.assertEqual(set(report["required"]), {"station_mm", "width_mm", "height_mm"})
        self.assertFalse(report["committed"])
        for key in ("preview", "proposal_token"):
            self.assertNotIn(key, report)
        for wanted in ("Quiet Salon", "Dining", "Dining Workshop and relocate a wall"):
            self.reject(chat + "/propose", {**req, "instruction": NAMED.replace("Dining Workshop", wanted)}, 422)
        self.reject(chat + "/apply", {**req, "proposal_token": "0" * 64}, 422)
        self.assertEqual(self.snapshot(), frozen)
        self.assertTrue(self.call(at)["policy"]["exterior_locked"])

    def test_natural_ordered_pair_captures_all_dimensions_and_saves_once(self):
        at, chat = self.setup_case()
        self.call(at + "/rules", {"revision": 1, "exterior_locked": False})
        req = {"revision": 2, "instruction": BATCH}
        frozen = self.snapshot()
        plain = self.call(chat + "/propose", req)
        exact = self.call(chat + "/propose", {**req, "instruction": batch.CMD})
        self.assertEqual(plain["operation"], exact["operation"])
        self.assertEqual(plain["preview"]["changes"], exact["preview"]["changes"])
        self.assertEqual(plain["preview"]["window"], exact["preview"]["window"])
        for bad in (BATCH.replace("W62", "W48"), BATCH.replace("970 mm", "970"),
                    BATCH.replace("970 mm", "299 mm"), BATCH + " Then remove another wall.",
                    BATCH.replace("after that", "before that"),
                    BATCH.replace("along the wall", "from the far end")):
            self.reject(chat + "/propose", {**req, "instruction": bad}, 422)
        self.reject(chat + "/apply", {**req, "instruction": batch.CMD,
                                     "proposal_token": plain["proposal_token"]}, 422)
        self.assertEqual(self.snapshot(), frozen)
        signed = {**req, "proposal_token": plain["proposal_token"]}
        saved = self.call(chat + "/apply", signed)
        self.assertEqual((saved["revision"], saved["model"]["input"]["entry_side"]), (3, "north"))
        self.assertEqual([r["revision"] for r in self.call(at + "/history")["revisions"] if r["revision"] > 2], [3])
        self.reject(chat + "/apply", signed, 409)
