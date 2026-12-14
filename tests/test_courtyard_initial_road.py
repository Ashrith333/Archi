"""Initial road edge is evidence, not a guessed entrance or verified site access."""
import unittest

import test_courtyard_workflow as old
import test_ifc as exact
from test_dxf import read_step

BRIEF=("Design a single-storey courtyard house with four rooms and a covered walk. "
       "The plot is 15.6 m by 11.8 m. The road is along the west edge.")


class InitialRoadBrief(unittest.TestCase):
    request=old.CourtyardWorkflow.request
    setUp=old.CourtyardWorkflow.setUp
    launch=old.CourtyardWorkflow.launch
    stop=staticmethod(old.CourtyardWorkflow.stop)
    call=old.CourtyardWorkflow.call
    reject=old.CourtyardWorkflow.reject
    snapshot=old.CourtyardWorkflow.snapshot

    def test_frontage_requires_one_native_entrance_choice(self):
        self.launch()
        blank=self.snapshot()
        response=self.call("/api/brief/preview",{"brief":BRIEF})
        self.assertEqual(response["kind"],"courtyard_brief_clarification")
        self.assertFalse(response["committed"])
        self.assertEqual(response["road_side"],"west")
        self.assertEqual(set(response["choices"]),{"east","west","north","south"})
        self.assertNotIn("review_token",response)
        self.assertNotIn("model",response)
        self.reject("/api/projects/from-brief",{"brief":BRIEF,"review_token":"made-up"},422)
        self.reject("/api/brief/preview",{"brief":BRIEF+" Add a second floor."},422)
        self.reject("/api/brief/preview",{"brief":BRIEF+" The road is along the north side."},422)
        self.reject("/api/brief/preview",{"brief":BRIEF.replace("west edge","northeast edge")},422)
        self.reject("/api/brief/preview",{"brief":BRIEF+" The entrance is on the northeast side."},422)
        self.reject("/api/brief/preview",{"brief":BRIEF+" The entrance is north. The entrance is west."},422)
        self.reject("/api/brief/preview",{"brief":BRIEF,"overrides":{"road_side":"east"}},422)
        east=self.call("/api/brief/preview",{"brief":BRIEF,"overrides":{"entry_side":"east"}})
        self.assertEqual(east["model"]["input"]["entry_side"],"east")
        self.assertEqual(east["plot_bound_mm"],[15600,11800])
        road={"field":"road_side","source":"user_supplied","value":"west"}
        self.assertIn(road,east["constraints"])
        self.assertTrue(any("not verified access" in n for n in east["notes"]))
        choice=next(x for x in east["choices"] if x["field"]=="entry_side")
        self.assertEqual((choice["value"],choice["source"]),("east","review_override"))
        self.assertEqual(self.snapshot(),blank)
        body={"brief":BRIEF,"overrides":{"entry_side":"east"},"review_token":east["review_token"]}
        self.reject("/api/projects/from-brief",{**body,"overrides":{"entry_side":"west"}},422)
        self.reject("/api/projects/from-brief",{**body,"brief":BRIEF.replace("west edge","south edge")},422)
        self.assertEqual(self.snapshot(),blank)
        saved=self.call("/api/projects/from-brief",body)
        at="/api/projects/"+saved["id"]
        numeric=saved["model"]["input"]["dimensions_mm"]
        self.assertEqual([numeric["length"],numeric["depth"]],[12500,8200])
        self.assertIsNone(saved["design_context"]["approach_side"])
        self.assertEqual(next(x for x in saved["model"]["portals"] if x["id"]=="portal_entry")["host"],"outside_east")
        self.assertIn(road,self.call(at)["courtyard_review"]["constraints"])
        native=read_step(self.call(at+"/export/step?revision=1"),self.folder)
        self.assertEqual(len(native),20)
        for region,occupancy in (((12320,3650,0,12500,4550,2100),0),
                                 ((0,3650,0,180,4550,2100),340200000)):
            probe=exact.box(*region)
            self.assertAlmostEqual(sum(exact.common_volume(s,probe) for s in native),occupancy,delta=1)

    def test_named_entrance_and_road_stay_independent(self):
        self.launch()
        prose=BRIEF+" The entrance is on the north side."
        result=self.call("/api/brief/preview",{"brief":prose})
        self.assertEqual(result["kind"],"courtyard_review")
        self.assertEqual(result["model"]["input"]["entry_side"],"north")
        self.assertIn({"field":"road_side","source":"user_supplied","value":"west"},result["constraints"])
        self.assertEqual(next(x for x in result["choices"] if x["field"]=="entry_side")["source"],"user_supplied")

    def test_reversing_design_choice_preserves_room_and_context(self):
        self.launch()
        original=(BRIEF+' Rooms north "Studio", east "Dining", south "Entry", west "Reading".')
        previews=[]
        for side in ("west","east"):
            draft=self.call("/api/brief/preview",{"brief":original,"overrides":{"entry_side":side}})
            result=self.call("/api/projects/from-brief",{"brief":original,"overrides":{"entry_side":side},
                                                        "review_token":draft["review_token"]})
            self.assertEqual(result["design_context"],{"approach_side":None,"approach_basis":"unknown",
                                                       "occupants":None,"measurement_basis":"concept"})
            self.assertEqual(result["model"]["input"]["room_names"],
                             {"north":"Studio","east":"Dining","south":"Entry","west":"Reading"})
            previews.append(result)
        self.assertEqual(previews[0]["model"]["rooms"],previews[1]["model"]["rooms"])
        self.assertEqual(previews[0]["courtyard_review"]["constraints"],previews[1]["courtyard_review"]["constraints"])
