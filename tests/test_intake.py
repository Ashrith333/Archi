"""Standalone source-evidence tests; no provider calls or competitor files."""
import unittest
from decimal import Decimal

from intake import InputError, amount, parse_drawing


PLAN = """P-14 | Ground-floor plan
Drawing units: cm
Local origin: exterior southwest corner
FFL: 0.00
External envelope: 625 x 455 cm
Perimeter wall thickness: 19
D-17 centerline 440 cm from east end
W-9 centerline 210 cm from north end
"""
SCHEDULE = """S-20 | Opening schedule and elevation
Top of walls: 3.05 m
Slab underside: -160 mm
ID | Wall | Width (cm) | Height (mm) | Sill (cm)
D-17 | S | 90 | 2100 | 0
W-9 | E | 116 | 1070 | 88
"""


class IntakeTests(unittest.TestCase):
    def test_fractional_units_exact(self):
        self.assertEqual(amount('3\'-6 1/2"',None),Decimal("1079.5"))
        self.assertEqual(amount('3 ft 0 in',None),Decimal("914.4"))
        self.assertEqual(amount('-6½″'.replace('½',' 1/2').replace('″','"'),None),Decimal("-165.1"))
        self.assertEqual(amount('8.55 m',None),Decimal("8550"))
        self.assertEqual(amount('1,025 mm',None),Decimal("1025"))
        with self.assertRaisesRegex(InputError,"inch remainder"):
            amount("3 ft 14 in",None)

    def test_generalized_pipe_table_and_far_edges(self):
        graph,_=parse_drawing([PLAN,SCHEDULE])
        self.assertEqual((graph["length"],graph["depth"],graph["thickness"],graph["height"],graph["slab"]),(6250,4550,190,3050,160))
        d,w=graph["openings"]
        self.assertEqual(d,dict(id="D17",wall="south",width=900,height=2100,base=0,center=1850))
        self.assertEqual(w,dict(id="W9",wall="east",width=1160,height=1070,base=880,center=2450))

    def test_conflict_and_wrong_axes_refuse(self):
        with self.assertRaisesRegex(InputError,"Dimension conflict.*east.west"):
            parse_drawing([PLAN+"\nExterior E-W: 6240 mm",SCHEDULE])
        with self.assertRaisesRegex(InputError,"wrong axis"):
            parse_drawing([PLAN.replace("from east end","from north end"),SCHEDULE])
        with self.assertRaisesRegex(InputError,"Dimension conflict.*D17 clear width"):
            parse_drawing([PLAN+"\nD17 width: 875 mm",SCHEDULE])

    def test_incomplete_rejects_not_guess(self):
        with self.assertRaisesRegex(InputError,"D17 centerline"):
            parse_drawing([PLAN.replace("D-17 centerline 440 cm from east end",""),SCHEDULE])
        with self.assertRaisesRegex(InputError,"No declared unit"):
            parse_drawing([PLAN.replace("Drawing units: cm",""),SCHEDULE])
        with self.assertRaisesRegex(InputError,"threshold"):
            parse_drawing([PLAN,SCHEDULE.replace("| 90 | 2100 | 0","| 90 | 2100 | ?")])

    def test_explicit_out_of_scope_never_commits(self):
        for note in ["L-shaped 2-story plan.", "Interior partitions shown.", "Second floor level or upper-floor plan.", "Exterior is not rectangular."]:
            with self.subTest(note=note),self.assertRaisesRegex(InputError,"Unsupported drawing scope"):
                parse_drawing([PLAN,SCHEDULE,note])
        parse_drawing([PLAN+"\nNo interior partitions.",SCHEDULE])

    def test_combined_datum_and_terminal_punctuation(self):
        parse_drawing([PLAN.replace("FFL: 0.00","FFL = 0."),SCHEDULE])
        parse_drawing([PLAN.replace("FFL: 0.00","Floor and slab top at 0."),SCHEDULE])

    def test_slab_and_datum_conflicts(self):
        with self.assertRaisesRegex(InputError,"slab underside"):
            parse_drawing([PLAN,SCHEDULE+"\nSlab thickness: 155 mm"])
        with self.assertRaisesRegex(InputError,"nonzero finished-floor"):
            parse_drawing([PLAN.replace("FFL: 0.00","FFL: +30 mm"),SCHEDULE])
        with self.assertRaisesRegex(InputError,"slab offset"):
            parse_drawing([PLAN,SCHEDULE+"\nSlab top: -100 mm"])


if __name__ == "__main__":
    unittest.main()
