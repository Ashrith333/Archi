"""Exact current handshake and independently checked no-write suggestion path."""
import unittest
import test_north_split_review_http as control

REQUEST={"objective":"equal_clear_area","room_names":["Craft Room","Guest Studio"],"divider_thickness_mm":180,
         "clear_door_width_mm":930,"clear_door_head_mm":2130}
TIGHT=("Courtyard concept 9 m east-west by 8 m north-south; open court 950 mm by 1200 mm; "
       "covered walk 800 mm clear; walls 180 mm thick and 2920 mm high; floor slab 160 mm thick; "
       "canopy 125 mm thick, underside 2640 mm; rooms north Studio, east Library, south Reading, "
       "west Archive; entrance east; doors 700 mm wide and 2000 mm high.")

class Suggestion(unittest.TestCase):
    for name in ("request","setUp","launch","call","reject","snapshot"):
        locals()[name]=getattr(control.TestReview,name)
    stop=staticmethod(control.TestReview.stop)

    def test_no_write_token_or_authority_and_exact_source(self):
        self.launch()
        def opened(brief):
            p=control.create(self,brief)
            at="/api/projects/"+p["id"]
            review=at+"/north-split-suggestion"
            self.reject(review,{"revision":1,"fingerprint":"0"*64,"request":REQUEST},422)
            head=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
            b={"revision":2,"fingerprint":head["project_features"]["north_split_review"]["fingerprint"],"request":REQUEST}
            return at,review,b
        at,review,b=opened(control.BASE)
        frozen=self.snapshot()
        result=self.call(review,b)
        self.assertEqual(set(result),{"kind","committed","project_id","draft","rooms","area_difference_mm2"})
        self.assertFalse(result["committed"])
        self.assertEqual(result["draft"]["divider"],{"center_mm":8150,"thickness_mm":180})
        self.assertEqual(result["area_difference_mm2"],0)
        self.assertEqual([r["area_mm2"] for r in result["rooms"]],[22193400,22193400])
        self.assertEqual(self.snapshot(),frozen)
        self.reject(at+"/north-split-review/apply",{"draft":result["draft"],"acknowledge_read_only":True},422)
        for wrong in ({**b,"revision":1},{**b,"fingerprint":"0"*64},{**b,"request":{**REQUEST,"clear_door_width_mm":True}},
                      {**b,"request":{**REQUEST,"room_names":["Room","Room"]}}):
            self.reject(review,wrong,422)
        self.assertEqual(self.snapshot(),frozen)
        actual=self.call(at+"/north-split-review",result["draft"])
        self.assertTrue(actual["review_token"])
        self.assertEqual(actual["rooms"],result["rooms"])
        self.assertEqual(self.snapshot(),frozen)
        self.call(at+"/rules",{"revision":2,"exterior_locked":False})
        self.reject(review,b,422)
        _,too_small,t=opened(TIGHT)
        before=self.snapshot()
        self.reject(too_small,{**t,"request":{**REQUEST,"clear_door_width_mm":1200,"clear_door_head_mm":2050}},422)
        self.assertEqual(self.snapshot(),before)

    def test_odd_source_midpoint_rounding_is_bounded_and_no_write(self):
        self.launch()
        measured=("Courtyard concept 15001 mm east-west by 11.8 m north-south; open court 3.9 m by 3.2 m; "
             "covered walk 1.25 m clear; walls 175 mm thick and 3100 mm high; floor slab 164 mm thick; "
             "canopy 132 mm thick, underside 2670 mm; rooms north North Studio, east Dining, south Reading, "
             "west Archive; entrance west; doors 870 mm wide and 2050 mm high.")
        project=control.create(self,measured)
        at="/api/projects/"+project["id"]
        head=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        body={"revision":2,"fingerprint":head["project_features"]["north_split_review"]["fingerprint"],
          "request":{**REQUEST,"divider_thickness_mm":161,"clear_door_width_mm":815,"clear_door_head_mm":2015}}
        original=self.snapshot()
        x=self.call(at+"/north-split-suggestion",body)
        self.assertEqual(x["draft"]["divider"],{"center_mm":7500,"thickness_mm":161})
        self.assertEqual([r["area_mm2"] for r in x["rooms"]],[19560150,19562850])
        self.assertEqual(x["area_difference_mm2"],2700)
        self.assertNotIn("review_token",x)
        checked=self.call(at+"/north-split-review",x["draft"])
        self.assertEqual([r["area_mm2"] for r in checked["rooms"]],[19560150,19562850])
        self.assertEqual([door["station_mm"] for door in checked["doors"]],[[5452.5,6267.5],[8732.5,9547.5]])
        self.assertEqual(self.snapshot(),original)
