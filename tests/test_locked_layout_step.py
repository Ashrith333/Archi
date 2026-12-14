"""Pure request and readback binding; actual STEP evidence requires the native lane."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from layout_alternatives import InvalidBrief
from locked_layout_preview import capability
from locked_layout_step import _bound_export, _divider_boxes, _select
from test_locked_layout_preview import fixture


class LayoutStep(unittest.TestCase):
    def setUp(self):
        self.h, self.p, b = fixture()
        self.request = dict(b, entry_order=["Studio", "Living"])
        self.state = (self.h, self.p, b"prior", b"locked")

    def test_only_selected_order(self):
        snapshot = deepcopy((self.state, self.request))
        body, selected = _select(self.h, self.p, self.request)
        self.assertNotIn("entry_order", body)
        self.assertEqual(selected["entry_order"], ["Studio", "Living"])
        self.assertEqual(_divider_boxes(self.h["model"], body, selected["entry_order"]), (
            (200, 3850, 0, 8000, 150, 3000), (3720, 3850, 0, 960, 150, 2150),
            (3750, 0, 0, 900, 7200, 2100)))
        self.assertEqual(snapshot, (self.state, self.request))

    def test_no_client_geometry_or_unavailable_order(self):
        for bad in (None, [], ["Studio"], ["Living","Studio"], ["Studio","Studio"],
                    ["studio","Living"], ["Studio",1], "Studio,Living", ["Studio","Living","X"]):
            with self.subTest(bad=bad), self.assertRaises(InvalidBrief):
                _select(self.h, self.p, dict(self.request, entry_order=bad))
        for patch_data in (dict(candidate_model={}), dict(revision=True), dict(revision=1),
                           dict(fingerprint="0"*64), dict(first_depth=3199), dict(entry="W07")):
            with self.assertRaises(InvalidBrief):
                _select(self.h, self.p, dict(self.request, **patch_data))
        self.request.pop("entry_order")
        with self.assertRaises(InvalidBrief):
            _select(self.h, self.p, self.request)

    def test_two_feasible_orders(self):
        self.request.update(first_depth=2600, second_depth=4250)
        a = _select(self.h, self.p, self.request)[1]
        self.request["entry_order"].reverse()
        b = _select(self.h, self.p, self.request)[1]
        self.assertNotEqual(a["candidate_model"], b["candidate_model"])
        self.assertEqual(b["entry_order"], ["Living", "Studio"])

    def test_quarter_turn(self):
        for row in (self.h, self.p):
            model = row["model"]
            model["length"], model["depth"] = model["depth"], model["length"]
            model["openings"][0]["wall"] = "west"
            model["openings"][1]["wall"] = "south"
        self.request["fingerprint"] = capability(self.h)["fingerprint"]
        option = _select(self.h, self.p, self.request)[1]
        self.assertEqual(_divider_boxes(self.h["model"], self.request, option["entry_order"]), (
            (3850, 200, 0, 150, 8000, 3000), (3850, 3720, 0, 150, 960, 2150),
            (0, 3750, 0, 7200, 900, 2100)))

    def test_no_drift_after_export(self):
        with patch("locked_layout_step._native_step", return_value=b"synthetic") as make:
            self.assertEqual(_bound_export(lambda:self.state, self.request), b"synthetic")
            make.assert_called_once()
            for i in range(4):
                other = list(self.state)
                other[i] = {} if i < 2 else b"drift"
                states = iter([self.state, tuple(other)])
                with self.assertRaises(InvalidBrief):
                    _bound_export(lambda:next(states), self.request)

    def test_north_entry_independent_oracle(self):
        for row in (self.h, self.p):
            row["model"]["openings"][0]["wall"] = "north"
        self.request["fingerprint"] = capability(self.h)["fingerprint"]
        self.request["entry_order"].reverse()
        body, option = _select(self.h, self.p, self.request)
        expected = _divider_boxes(self.h["model"], body, option["entry_order"])
        self.assertEqual(expected[0], (200,3850,0,8000,150,3000))
        self.assertEqual(expected[2], (3750,200,0,900,7200,2100))
