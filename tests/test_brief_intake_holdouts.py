"""Synthetic literal brief holdouts; review abstains rather than guessing."""
import unittest

from brief_intake import review


class TestBriefIntakeHoldouts(unittest.TestCase):
    def test_conflicting_or_ambiguous_location_and_style_never_suggest_values(self):
        for brief,kind in (
            ("Site location: undecided; plot 80 by 80 ft.","location"),
            ("Site location: Lake Grove or Pine Ridge; plot 80 by 80 ft.","location"),
            ("Site location: Lake Grove; site location: Pine Ridge.","location"),
            ("Style: Not modern tropical; plot 80 by 80 ft.","style"),
            ("Kerala-style is not intended for this house.","style"),
            ("Style: Modern tropical; style: Minimalist.","style"),
            ("All spaces around the central courtyard is not desired.","courtyard"),
        ):
            with self.subTest(brief=brief):
                result=review(brief)
                self.assertFalse(result["committed"])
                self.assertNotIn(kind,{r["kind"] for r in result["facts"]})
                self.assertIn(kind,set(result["ambiguities"])|{r["kind"] for r in result["conflicts"]})
                self.assertNotIn("Lake Grove",result["next_question"])
                self.assertNotIn("Kerala",result["next_question"])
                self.assertNotIn("Hesaraghatta",result["next_question"])

    def test_stated_site_style_and_separate_dimensions_have_literal_source_spans(self):
        text=("Site location: Pine Ridge; style: Modern tropical; plot about 80 by 82 ft; "
              "house footprint is 16.2 m by 12.4 m; rooms around a central courtyard; 8 to 10 people.")
        review_data=review(text)
        facts={r["kind"]:r for r in review_data["facts"]}
        self.assertEqual(set(facts),{"location","style","plot","footprint","courtyard","occupancy"})
        self.assertIsNone(review_data["next_question"])
        self.assertTrue(facts["plot"]["value"]["approximate"])
        self.assertFalse(facts["footprint"]["value"]["approximate"])
        self.assertEqual([d["unit"] for d in facts["plot"]["value"]["dimensions"]],["ft","ft"])
        self.assertEqual([d["unit"] for d in facts["footprint"]["value"]["dimensions"]],["m","m"])
        for row in facts.values():
            with self.subTest(row=row["kind"]):
                p=row["provenance"]
                self.assertEqual(p["text"],text[p["start"]:p["end"]])
