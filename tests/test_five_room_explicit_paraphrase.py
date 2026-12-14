"""Real one-edit HTTP grammar + physical preview for explicit held-out requests."""
import unittest
import test_five_room_divider_save as d

class ExplicitParaphrases(unittest.TestCase):
    for f in ("request","setUp","launch","call","reject","snapshot","split"):
        locals()[f]=getattr(d.TestDividerSave,f)
    stop=staticmethod(d.TestDividerSave.stop)

    def test_explicit_room_and_displacement_preserved_across_language_variants(self):
        self.launch()
        at=self.split()[1]
        propose=at+"/five-room-divider/propose"
        histories=self.call(at+"/history")
        prior=self.call(at+"/export/step?revision=3")
        snapshot=self.snapshot()
        for text,mm in (
          ('Can we nudge the shared wall between "Guest Room" and "Music Room" eastwards by 0.14 metres?',140),
          ('For Music Room and Guest Room, slide their divider 12 centimeters westward',-120),
          ('Please shift the partition wall separating Guest Room and Music Room by 5 inches towards the east.',127),
          ('Shift the wall between Guest Room and Music Room west 125 millimeters',-125),
        ):
            with self.subTest(text=text):
                review=self.call(propose,{"instruction":text})
                self.assertEqual(review["operation"],{**d.MOVE,"delta_mm":mm})
                self.assertFalse(review["committed"])
                self.assertEqual(review["changed_layers"],["room_divider_north_split"])
                self.assertRegex(review["review_token"],r"^[0-9a-f]{64}$")
        for text in (
          'For Guest Room and South, shift their wall eastward by 12 centimetres.',
          'For Music Room and Guest Room, nudge the south exterior wall eastward by 12 centimetres.',
          'Nudge the shared wall between Music Room and Guest Room west and east by 120 millimetres.',
          'Nudge the shared wall between Music Room and Guest Room 120 millimetres eastward, preserving everything except the front window.',
          'Nudge the shared wall between Music Room and Guest Room eastward about 12 centimetres.',
          'Do not move the wall between Guest Room and Music Room westward by 125 millimetres.',
          'Make Music Room wider by 12 centimetres.',
        ):
            with self.subTest(text=text):
                response=self.call(propose,{"instruction":text})
                self.assertEqual(response["kind"],"unsupported")
                self.assertNotIn("review_token",response)
        self.assertEqual(self.snapshot(),snapshot)
        self.assertEqual(self.call(at+"/history"),histories)
        self.assertEqual(self.call(at+"/export/step?revision=3"),prior)
