"""Actual loopback checks before any CAD preview or project creation."""
import unittest
import test_project_chat as harness

class TestBriefDetails(unittest.TestCase):
    for n in ("setUp","request","launch","call","reject","snapshot"):
        locals()[n]=getattr(harness.ProjectChatWorkflow,n)
    stop=staticmethod(harness.ProjectChatWorkflow.stop)

    def test_plot_and_house_remain_distinct_and_review_writes_nothing(self):
        self.launch()
        start=self.snapshot()
        route="/api/brief/intake"
        text=("Site location: Lake Grove; architectural style: Modern tropical; all spaces around a central "
              "courtyard; plot about 80 by 80 ft for about 8-10 people.")
        result=self.call(route,{"brief":text})
        self.assertEqual(result["kind"],"literal_courtyard_brief_review")
        self.assertFalse(result["committed"])
        facts={row["kind"]:row["value"] for row in result["facts"]}
        self.assertEqual(facts["location"],{"name":"Lake Grove","relation":"stated"})
        self.assertTrue(facts["plot"]["approximate"])
        self.assertEqual([r["unit"] for r in facts["plot"]["dimensions"]],["ft","ft"])
        self.assertNotIn("footprint",facts)
        self.assertIn("the plot, not the house",result["next_question"])
        self.assertFalse({"project","model","token","review_token","artifact"}&set(result))
        self.reject(route,{"brief":text,"save":True},422)
        self.reject(route+"?build=true",{"brief":text},422)
        self.assertEqual(self.call("/api/projects"),{"projects":[]})
        self.assertEqual(start,self.snapshot())
