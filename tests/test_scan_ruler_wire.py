from copy import deepcopy
import unittest
from scan_ruler_wire import measure_packet, review_packet

def fixture():
    return dict(source="b"*64, width=1000, height=900, rotation=0,
                first=dict(a=[50, 100], b=[650, 100], value="6", unit="m"),
                check=dict(a=[800, 200], b=[800, 600], value="4000", unit="mm"))

class Wire(unittest.TestCase):
    def test_live_same_page_only_after_confirmation(self):
        s = fixture()
        expected = deepcopy(s)
        r = review_packet(s)
        self.assertEqual((r["first_reference_mm"], r["check_reference_mm"],
                          r["primary_mm_per_pixel"], r["difference_percent"]), ("6000", "4000", "10", "0"))
        a = dict(sheet=s, review_digest=r["review_digest"], accepted=True, span=dict(a=[5, 200], b=[255, 200]))
        self.assertEqual(measure_packet(a)["approximate_length_mm"], "2500")
        self.assertTrue(review_packet(s)["requires_confirmation"])
        self.assertEqual(s, expected)
        self.assertFalse(measure_packet(a)["committed"])
        for changed in (dict(source="c"*64), dict(width=1001), dict(height=901), dict(first=dict(s["first"], unit="mm", value="6000"))):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError,"confirm"):
                measure_packet(dict(a, sheet=dict(s, **changed)))
        for flag in (1, "true", None, False):
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError,"confirm"):
                measure_packet(dict(a, accepted=flag))

    def test_does_not_guess_or_clip(self):
        s = fixture()
        for value in ("10 ft", "1:50", "1e3", "NaN", "-", "-1", "inf", 6, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                review_packet(dict(s, first=dict(s["first"], value=value)))
        for point in ([1000,0], [-1,0], [True,0], [0.25,0], [100,0,5]):
            with self.subTest(point=point), self.assertRaises(ValueError):
                review_packet(dict(s, first=dict(s["first"], a=point)))
        for override in (dict(unit=None), dict(unit="feet"), dict(unit="px"), dict(titleScale="1:50"), dict(lock=False)):
            with self.subTest(override=override), self.assertRaises(ValueError):
                review_packet(dict(s, first=dict(s["first"], **override)))
        for change in (dict(committed=True), dict(width=8200), dict(rotation=True),
                       dict(width=5000,height=1000),dict(source="attacker chosen")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                review_packet(dict(s, **change))

    def test_conflict_is_not_averaged(self):
        s = fixture()
        for value in ("4200", "399.1"):
            with self.assertRaisesRegex(ValueError, "no averaging"):
                review_packet(dict(s, check=dict(s["check"],value=value)))
        r = review_packet(dict(s, check=dict(s["check"],value="4040")))
        self.assertEqual((r["primary_mm_per_pixel"],r["check_mm_per_pixel"],r["difference_percent"]),("10","10.1","1"))

    def test_tiny_positive_scale_never_displays_zero(self):
        s = dict(fixture(), width=1980, height=1980,
                 first=dict(a=[50, 100], b=[1650, 100], value="0.000001", unit="mm"),
                 check=dict(a=[1700, 250], b=[1700, 1850], value="0.000001", unit="mm"))
        r = review_packet(s)
        self.assertEqual(r["primary_mm_per_pixel"], "6.25e-10")
        self.assertEqual(r["check_mm_per_pixel"], "6.25e-10")

    def test_axis_orientation_changes_identity(self):
        a = fixture()
        b = dict(a,rotation=90,first=dict(a["first"],a=[799,50],b=[799,650]),
                 check=dict(a["check"],a=[699,800],b=[299,800]))
        one,two=review_packet(a),review_packet(b)
        self.assertEqual(one["primary_mm_per_pixel"],two["primary_mm_per_pixel"])
        self.assertNotEqual(one["review_digest"],two["review_digest"])

if __name__ == "__main__":
    unittest.main()
