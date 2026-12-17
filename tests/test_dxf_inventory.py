"""Run: python -m unittest discover -s tests -p test_dxf_inventory.py."""
from pathlib import Path
import io
import json
import subprocess
import sys
import unittest

try:
    import ezdxf
except ImportError:
    ezdxf = None

CLI = Path(__file__).resolve().parents[1] / "tools" / "dxf_inventory.py"


def fixture():
    doc = ezdxf.new("R2010")
    doc.units = 1
    doc.layers.new("Walls")
    doc.blocks.new("UnitBlock").add_line((0, 0), (4, 0))
    model = doc.modelspace()
    model.add_blockref("UnitBlock", (1, 2), dxfattribs={"xscale": 2, "rotation": 90})
    model.add_linear_dim(base=(0, 1), p1=(0, 0), p2=(4, 0), text="999",
                         dxfattribs={"actual_measurement": 4})
    model.add_line((0, 0), (4, 0), dxfattribs={"layer": "Walls"})
    doc.layouts.get("Layout1").add_line((0, 0), (3, 4))
    output = io.StringIO()
    doc.write(output)
    return output.getvalue().encode()


@unittest.skipIf(ezdxf is None, "Optional ezdxf dependency not installed")
class TestDXFInventory(unittest.TestCase):
    def preflight(self, data):
        return subprocess.run([sys.executable, str(CLI), "-"], input=data,
                              capture_output=True, check=False, timeout=15)

    def test_inventory_only(self):
        result = self.preflight(fixture())
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["units"]["name"], "inch")
        self.assertFalse(payload["units"]["authoritative_scale"])
        self.assertFalse(payload["geometry_authority"])
        self.assertEqual(payload["model_space"]["entity_count"], 3)
        self.assertEqual(payload["model_space"]["layer_counts"]["Walls"], 1)
        self.assertEqual(payload["paper_spaces"][0]["entity_count"], 1)
        self.assertEqual(payload["block_definitions"][0]["name"], "UnitBlock")
        self.assertEqual(payload["model_space"]["inserts"][0]["transform"], "not evaluated")
        dimension = payload["model_space"]["dimensions"][0]
        self.assertEqual(dimension["text_override"], "999")
        self.assertEqual(dimension["cached_measurement"], "4.0")
        self.assertFalse(dimension["geometry_authority"])

    def test_fail_closed(self):
        for data in (b"", b"AutoCAD Binary DXF\0", fixture()[:-5],
                     b"x" * (2 * 1024 * 1024 + 1)):
            with self.subTest(length=len(data)):
                result = self.preflight(data)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertTrue(result.stderr.startswith(b"DXF preflight refused:"))


if __name__ == "__main__":
    unittest.main()
