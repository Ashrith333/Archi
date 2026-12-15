"""Independent synthetic closed L sources for the explicit local handoff."""
from hashlib import sha256
from io import StringIO
import unittest

import ezdxf

from dxf_inspection import inspect
from intake import InputError
from l_dxf_picker import inspect_drawing, recover
from test_measured_l_dxf_selection import choose


def source(w, d, x, y, wall, unit, unit_scale, *, reflect=False, opened=False, unequal=False):
    outer = [(0, 0), (w, 0), (w, y), (x, y), (x, d), (0, d)]
    inner = [(wall, wall), (w-wall, wall), (w-wall, y-wall),
             (x-wall-(20 if unequal else 0), y-wall), (x-wall-(20 if unequal else 0), d-wall), (wall, d-wall)]
    doc = ezdxf.new("R2018")
    doc.units = unit
    space = doc.modelspace()
    origin = (-550, 920)
    for n, points in enumerate((outer, inner)):
        layer = ("Outer walls", "Inner face")[n]
        doc.layers.new(layer)
        if reflect:
            points = [(py, -px) for px, py in reversed(points)]
        elif n == 1:
            points = points[2:] + points[:2]
        space.add_lwpolyline([((px+origin[0])/unit_scale, (py+origin[1])/unit_scale)
                              for px, py in points], close=not opened or n == 1,
                             dxfattribs={"layer": layer})
    stream = StringIO()
    doc.write(stream)
    return stream.getvalue().encode("ascii")


class MeasuredLHandoffSources(unittest.TestCase):
    def test_independent_closed_l_profiles_share_exact_source_and_dimensions(self):
        for case, args, reflection in (
            ("mm", (10200, 7400, 6300, 3950, 200, 4, 1), False),
            ("cm", (9800, 7750, 6100, 3820, 190, 5, 10), True),
            ("m", (11800, 8350, 7200, 4280, 220, 6, 1000), False),
        ):
            with self.subTest(case=case):
                raw = source(*args, reflect=reflection)
                first, second = inspect(raw), inspect_drawing(raw)
                self.assertFalse(first["committed"])
                self.assertEqual(first["whole_mm_rectangles"], [])
                self.assertEqual(first["original_units"], case)
                self.assertEqual(second["source_length_unit"], case)
                self.assertEqual(second["source_sha256"], sha256(raw).hexdigest())
                self.assertEqual([c["index"] for c in second["contours"]], [1, 2])
                model, provenance = recover(choose(raw))
                (w, d), thickness = args[:2], args[4]
                if reflection:
                    w, d = d, w
                for polygon, widths in ((model["outer"], (w, d)),
                                        (model["inner"], (w-2*thickness, d-2*thickness))):
                    xx, yy = zip(*polygon)
                    self.assertEqual((max(xx)-min(xx), max(yy)-min(yy)), widths)
                self.assertEqual(model["thickness"], thickness)
                self.assertEqual(provenance["source_sha256"], second["source_sha256"])

    def test_rectangle_control_and_invalid_unclosed_unequal_or_unitless_sources(self):
        doc = ezdxf.new("R2018")
        doc.units = 4
        for outline in (((0, 0), (9000, 0), (9000, 7000), (0, 7000)),
                        ((200, 200), (8800, 200), (8800, 6800), (200, 6800))):
            doc.modelspace().add_lwpolyline(outline, close=True)
        stream = StringIO()
        doc.write(stream)
        rectangle = stream.getvalue().encode("ascii")
        self.assertEqual(len(inspect(rectangle)["whole_mm_rectangles"]), 2)
        self.assertEqual(inspect_drawing(rectangle)["contours"], [])
        args = (10200, 7400, 6300, 3950, 200)
        for raw in (source(*args, 4, 1, opened=True), source(*args, 4, 1, unequal=True),
                    source(*args, 0, 1)):
            with self.assertRaises(InputError):
                recover(choose(raw))
