"""The measured workspace exports revision 1 contours without changing the record."""
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import ezdxf
from test_measured_l_dxf_selection import INNER, MARKER, OUT, choose, source
from test_measured_l_experimental import APP, PREFIX, call


class MeasuredLPlanDxf(unittest.TestCase):
    def test_locked_revision_exports_local_millimetre_contours_without_a_write(self):
        with TemporaryDirectory() as tmp:
            store = Path(tmp) / "measured"
            with subprocess.Popen(
                [sys.executable, "-O", str(APP), "--data", str(store)],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            ) as proc:
                try:
                    origin = proc.stdout.readline().strip()
                    self.assertTrue(origin.startswith("http://127.0.0.1:"), origin)
                    selected = choose(source())
                    code, review, _ = call(origin, PREFIX + "/review-dxf", selected)
                    self.assertEqual(code, 200)
                    self.assertEqual(call(origin, PREFIX + "/p/" + "a" * 32 + "/plan-dxf")[0], 404)
                    code, saved, _ = call(origin, PREFIX + "/create", {"dxf": selected, "ticket": json.loads(review)["ticket"]})
                    self.assertEqual(code, 201)
                    base = PREFIX + "/p/" + json.loads(saved)["id"]
                    before = {item.name: item.read_bytes() for item in store.iterdir()}
                    code, data, headers = call(origin, base + "/plan-dxf")
                    self.assertEqual(code, 200)
                    self.assertEqual(headers.get_content_type(), "application/dxf")
                    self.assertEqual(headers["Content-Disposition"], 'attachment; filename="measured-l-shell-r1-plan.dxf"')
                    self.assertNotIn(MARKER, data)
                    drawing = ezdxf.read(StringIO(data.decode("ascii")))
                    self.assertEqual((drawing.dxfversion, drawing.units, drawing.header["$MEASUREMENT"]), ("AC1032", 4, 1))
                    self.assertFalse(drawing.audit().errors)
                    entities = list(drawing.modelspace())
                    self.assertEqual([e.dxf.layer for e in entities], ["ARCHI_L_OUTER", "ARCHI_L_INNER"])
                    for entity, points in zip(entities, (OUT, INNER)):
                        self.assertEqual(entity.dxftype(), "LWPOLYLINE")
                        self.assertTrue(entity.closed)
                        self.assertFalse(entity.has_arc or entity.has_width)
                        self.assertEqual(entity.dxf.elevation, 0)
                        self.assertEqual(set(entity.get_points("xy")), {(int(x * 10) + 640, int(y * 10) - 235) for x, y in points})
                    self.assertEqual(call(origin, base + "/plan-dxf?revision=2")[0], 422)
                    self.assertEqual(call(origin, base + "/plan-dxf", {})[0], 422)
                    self.assertEqual(json.loads(call(origin, base + "/model")[1]), json.loads(saved))
                    self.assertEqual(before, {item.name: item.read_bytes() for item in store.iterdir()})
                finally:
                    proc.terminate()
                    proc.wait(timeout=20)
