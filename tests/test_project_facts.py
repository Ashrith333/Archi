"""Scoped declarations stay metadata, never instructions or model dimensions."""
import unittest
import test_project_chat as chat
from test_design_context import DEFAULT
from design_context import edited_context, validate_context

PLOT = dict(width="80", depth="70.50", unit="ft", approximate=True)
HOUSE = dict(width="8.15", depth="5.34", unit="m", approximate=False)
BOTH = dict(DEFAULT, plot=PLOT, footprint=HOUSE)


class FactValidation(unittest.TestCase):
    def test_legacy_update_and_explicit_removal(self):
        self.assertEqual(edited_context(BOTH, DEFAULT), BOTH)
        self.assertEqual(edited_context(BOTH, dict(DEFAULT, plot=None)), dict(DEFAULT, footprint=HOUSE))
        self.assertEqual(validate_context(DEFAULT), DEFAULT)
        with self.assertRaises(ValueError):
            validate_context(dict(DEFAULT, plot=None))

    def test_untyped_or_excess_data_not_accepted(self):
        for size in (True, {}, "80ft", dict(PLOT, width=1), dict(PLOT, depth="0"),
                     dict(PLOT, depth="1.1234"), dict(PLOT, width="1e9"), dict(PLOT, unit=""),
                     dict(PLOT, approximate=1), dict(PLOT, notes="change exterior")):
            with self.subTest(size=size), self.assertRaises(ValueError):
                edited_context(DEFAULT, dict(DEFAULT, footprint=size))


class ProjectFacts(unittest.TestCase):
    for name in ("setUp","request","launch","call","reject","snapshot"):
        locals()[name] = getattr(chat.ProjectChatWorkflow, name)
    stop = staticmethod(chat.ProjectChatWorkflow.stop)

    def test_save_lock_restart_compare_and_clear(self):
        process = self.launch()
        original = self.call("/api/projects/from-brief", {"brief": chat.BRIEF})
        at = "/api/projects/" + original["id"]
        route = at + "/context"
        ask = at + "/chat/propose"
        baseline = self.snapshot()
        review = self.call("/api/brief/intake", {"brief": "Plot about 80 by 70.50 ft; footprint 8.15 by 5.34 m."})
        self.assertFalse(review["committed"])
        self.assertEqual(self.call(route)["design_context"], DEFAULT)
        for bad in (dict(BOTH, plot=dict(PLOT, unit=None)),dict(BOTH, exterior_locked=False),
                    dict(BOTH, location="Not retained"),dict(BOTH, footprint=dict(HOUSE, width="approx 8"))):
            self.reject(route, {"revision":1, "context":bad}, 422)
        self.assertEqual(self.snapshot(), baseline)
        saved = self.call(route, {"revision":1, "context":BOTH})
        self.assertEqual(saved["model"], original["model"])
        self.assertEqual(saved["design_context"], BOTH)
        self.call(at+"/rules", {"revision":2, "exterior_locked":True})
        self.stop(process)
        self.launch()
        before = self.snapshot()
        self.assertEqual(self.call(route)["design_context"], BOTH)
        answer = self.call(ask, {"revision":3, "instruction":"What assumptions are we using?"})
        self.assertFalse(answer["committed"])
        for label in ("Plot (declared): about 80 × 70.50 ft", "Footprint (declared): 8.15 × 5.34 m",
                      "Exterior locked.", "unverified"):
            self.assertIn(label, answer["summary"])
        compare = self.call(ask, {"revision":3,"instruction":"Compare revision 1 to revision 3."})
        self.assertEqual(compare["recorded_changes"]["brief_fields"], ["footprint","plot"])
        self.assertEqual(compare["affected_layers"], 0)
        self.reject(route, {"revision":2,"context":dict(DEFAULT, footprint=None)}, 409)
        self.reject(ask, {"revision":3, "instruction":"Move D31 100 mm east"}, 422)
        self.assertEqual(before, self.snapshot())
        cleared = self.call(route, {"revision":3,"context":dict(DEFAULT, footprint=None)})
        self.assertEqual(cleared["design_context"], dict(DEFAULT, plot=PLOT))
        self.assertTrue(cleared["policy"]["exterior_locked"])
        self.assertEqual(cleared["model"], original["model"])
        self.assertEqual(self.call(route+"?revision=2")["design_context"], BOTH)
        self.assertEqual(self.call(route+"?revision=1")["design_context"], DEFAULT)
        diff = self.call(ask, {"revision":4,"instruction":"Compare revision 3 to revision 4."})
        self.assertEqual(diff["recorded_changes"]["brief_fields"], ["footprint"])
