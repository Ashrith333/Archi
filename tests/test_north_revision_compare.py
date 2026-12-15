"""Exact read-only saved North lineage comparisons through public preview."""
import unittest

import test_north_composer_http as harness


class TestNorthRevisionCompare(unittest.TestCase):
    for name in ("setUp","request","call","reject","snapshot","split","launch"):
        locals()[name]=getattr(harness.TestNorthComposer,name)
    stop=staticmethod(harness.TestNorthComposer.stop)

    def test_read_only_compare_keeps_typed_history_pins_and_pending_lease(self):
        self.launch(True)
        pid,at,_=self.split()
        chat=at+"/north-edit-chat/propose"
        ask=lambda text,n:self.call(chat,{"base_revision":n,"instruction":text})
        self.assertTrue(self.call(at)["project_features"]["north_revision_compare"])
        old_step=self.call(at+"/export/step?revision=3")
        old_plan=self.call(at+"/export/split-plan?revision=3")
        before=self.snapshot()
        w=ask("Make the Music Room 200 mm wider",3)["result"]
        self.reject(chat,{"base_revision":3,"instruction":"What changed since revision 3?"},422)
        self.assertEqual(self.snapshot(),before)
        self.call(at+"/five-room-divider/apply",{"operation":w["operation"],"review_token":w["review_token"]})
        plan4=self.call(at+"/export/split-plan?revision=4")
        before4=self.snapshot()
        since=ask("What changed since revision 3?",4)
        self.assertEqual((since["kind"],since["project_id"],since["base_revision"],since["committed"]),
                         ("north_chat_compare",pid,4,False))
        self.assertEqual(since,ask("Compare revision 3 to revision 4.",4))
        r=since["result"]
        self.assertEqual((r["from_revision"],r["to_revision"]),(3,4))
        self.assertEqual([(x["before"]["clear_width_mm"],x["after"]["clear_width_mm"]) for x in r["rooms"]],
                         [(7850,8050),(7890,7690)])
        self.assertEqual([(x["before"]["area_mm2"],x["after"]["area_mm2"]) for x in r["rooms"]],
                         [(22137000,22701000),(22249800,21685800)])
        self.assertEqual(r["divider"],{"id":"room_divider_north_split","from_center_mm":8130,"to_center_mm":8330,"delta_mm":200})
        self.assertEqual([d["delta_mm"] for d in r["doors"]],[0,0])
        self.assertEqual(r["recorded"],{"exterior_matches":True,"court_matches":True})
        self.assertNotIn("operation",r); self.assertNotIn("review_token",r)
        # Read-only comparison must not revoke any pending edit question.
        q=ask("Move the divider between Music Room and Guest Room 25 east",4)
        self.assertEqual(q["kind"],"north_chat_clarification")
        for text in ("Compare revision 3 to revision 99","Compare revision 3 to revision 3",
                     "Compare revision 2 to revision 4","Compare revision 4 to revision 3",
                     "What changed since revision 03?",f"Compare revision 3 to revision 4 from {pid}"):
            with self.subTest(text=text):
                self.reject(chat,{"base_revision":4,"instruction":text},422)
        self.assertEqual(ask("Compare revision 3 to revision 4",4),since)
        answer=self.call(at+"/five-room-divider/propose",{"clarification_token":q["result"]["clarification_token"],"answer":"mm"})
        self.assertEqual(answer["operation"]["delta_mm"],25)
        # Do not apply that proposal: comparison must continue using the saved result.
        self.assertEqual(ask("What changed since revision 3?",4),since)
        self.assertEqual(self.snapshot(),before4)
        door=ask("Move the North walk doorway for Music Room 10 cm east",4)["result"]
        self.call(at+"/five-room-door/apply",{"operation":door["operation"],"review_token":door["review_token"]})
        snap5=self.snapshot()
        later=ask("What changed since revision 3?",5)["result"]
        self.assertEqual((later["from_revision"],later["to_revision"]),(3,5))
        self.assertEqual(later["rooms"],r["rooms"])
        self.assertEqual(later["divider"],r["divider"])
        self.assertEqual([d["delta_mm"] for d in later["doors"]],[100,0])
        self.assertEqual(later["doors"][0]["before_station_mm"],[5735,6665])
        self.assertEqual(later["doors"][0]["after_station_mm"],[5835,6765])
        self.assertEqual(later["recorded"],r["recorded"])
        self.assertEqual(ask("Compare revision 3 to revision 4",5)["result"],r)
        for link,n,expected in zip(r["links"],(3,4),(old_plan,plan4)):
            self.assertEqual(link["open_url"],f"/?project={pid}&revision={n}")
            self.assertEqual(link["plan_url"],at+f"/export/split-plan?revision={n}")
            self.assertEqual(self.call(link["plan_url"]),expected)
            self.assertEqual(self.call(at+f"?revision={n}")["revision"],n)
        self.assertEqual(self.call(at+"/export/step?revision=3"),old_step)
        self.reject(chat,{"base_revision":4,"instruction":"Compare revision 3 to revision 4"},422)
        self.reject(chat,{"base_revision":5,"instruction":"Compare revision 3 to revision 4","project_id":"0"*32},422)
        self.assertEqual(self.snapshot(),snap5)

    def test_no_missing_or_foreign_project_is_inferred(self):
        self.launch(True)
        _,a,_=self.split()
        _,b,_=self.split()
        old=self.snapshot()
        q={"base_revision":3,"instruction":"Compare revision 3 to revision 4"}
        self.reject(a+"/north-edit-chat/propose",q,422)
        self.reject(b+"/north-edit-chat/propose",{**q,"base_revision":4},422)
        self.reject(a+"/north-edit-chat/propose",{"base_revision":3,"instruction":"Compare revision 2 to revision 3"},422)
        self.assertEqual(self.snapshot(),old)
