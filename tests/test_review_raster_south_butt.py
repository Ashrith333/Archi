"""Actual CLI, typed DXF and STEP readbacks for the bounded T workflow."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cadquery as cq
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import review_raster_south_butt as review
from dxf_import import parse_dxf
from intake import InputError


def fixture(kind="exact"):
    a = Image.new("1", (260 if kind == "large" else 192, 152), 1)
    d = ImageDraw.Draw(a)

    def rect(x, y, X, Y, color=0):
        d.rectangle((x, y, X-1, Y-1), fill=color)

    rect(8, 8, 188, 144)
    rect(12, 12, 184, 140, 1)
    rect(12, 56, 54, 60)
    rect(72, 56, 184, 60)
    lo = {"near": 61, "overshoot": 55, "hidden": 58}.get(kind, 60)
    x = 63 if kind == "hostdoor" else 109
    rect(x, lo, x+4, 91)
    off = int(kind == "misaligned")
    rect(x+off, 109, x+4+off, 140)
    if kind == "extra":
        rect(24, 104, 28, 109)
    if kind == "second_branch":
        rect(28, 60, 32, 90)
        rect(28, 105, 32, 140)
    if kind == "cropped":
        a = a.crop((8, 0, 192, 152))
    o = BytesIO()
    a.save(o, format="PNG")
    return o.getvalue()


SIZES = [9000, 6800, 2750, 155, 2070]
PICKS = {"topology": review.INTENT, "gaps": [[54, 56, 72, 60], [109, 91, 113, 109]]}


class RasterSouthButtTest(unittest.TestCase):
    def setUp(self):
        self.dir = TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.base = Path(self.dir.name)
        self.source = self.base / "input.png"
        self.source.write_bytes(fixture())
        self.output = self.base / "output"

    def cli(self, mode, *extra):
        return subprocess.run(
            [sys.executable, str(ROOT / "tools/review_raster_south_butt.py"), mode,
             str(self.source), "--dimensions-mm", *map(str, SIZES), "--intent", review.INTENT,
             "--d01", *map(str, PICKS["gaps"][0]), "--d02", *map(str, PICKS["gaps"][1]), *map(str, extra)],
            capture_output=True, text=True, timeout=120, cwd=self.base,
        )

    def test_exact_source_review_and_export_reopen(self):
        before = self.source.read_bytes()
        result = self.cli("review")
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)
        self.assertEqual(list(self.base.iterdir()), [self.source])
        self.assertEqual(receipt["source_sha256"], sha256(before).hexdigest())
        self.assertIn("concealed overlap", receipt["limitation"])
        result = self.cli("export", "--review-sha256", receipt["review_sha256"], "--output-dir", self.output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(json.loads((self.output / "review.json").read_text()), receipt)
        self.assertEqual({p.name for p in self.output.iterdir()}, {"model.dxf", "model.step", "review.json"})
        graph, _, _ = parse_dxf((self.output / "model.dxf").read_bytes())
        self.assertEqual(graph, receipt["model"])
        horizontal, branch = graph["partitions"]
        self.assertEqual((branch["host"], branch["end"]), (horizontal["id"], 4200))
        self.assertEqual([p["doorway"]["id"] for p in (horizontal, branch)], ["D01", "D02"])
        solids = cq.importers.importStep(str(self.output / "model.step")).solids().vals()
        self.assertEqual(len(solids), 7)
        self.assertTrue(all(s.isValid() for s in solids))
        # Subtract the two source-proven 900 × 200 × 2070 openings.
        expect = (9000*6800*155 + (9000*6800 - 8600*6400)*2750
                  + (8600 + 4000)*200*2750 - 2*900*200*2070)
        self.assertAlmostEqual(sum(s.Volume() for s in solids), expect, delta=1)

    def test_visible_geometry_refusals(self):
        for kind in ("near", "overshoot", "hostdoor", "misaligned", "extra", "second_branch", "cropped", "large"):
            with self.subTest(kind=kind), self.assertRaises(InputError):
                review.build_graph(fixture(kind), SIZES, PICKS)

    def test_expert_declaration_and_two_independent_lengths(self):
        self.assertEqual(fixture(), fixture("hidden"))
        for sizes, picks in (([9001, *SIZES[1:]], PICKS), (SIZES, dict(PICKS, gaps=PICKS["gaps"][::-1]))):
            with self.assertRaises(InputError):
                review.make_receipt(fixture(), sizes, picks)

    def test_stale_and_existing_directory_do_not_write(self):
        result = self.cli("export", "--review-sha256", "0"*64, "--output-dir", self.output)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())
        self.output.mkdir()
        sentinel = self.output / "model.step"
        sentinel.write_bytes(b"preserve")
        receipt = review.make_receipt(fixture(), SIZES, PICKS)
        result = self.cli("export", "--review-sha256", receipt["review_sha256"], "--output-dir", self.output)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(sentinel.read_bytes(), b"preserve")
        self.assertEqual(list(self.output.iterdir()), [sentinel])

    def test_failure_cleans_only_owned_outputs(self):
        receipt = review.make_receipt(fixture(), SIZES, PICKS)

        def fail_after_write(graph, path):
            path.write_bytes(b"partial")
            raise OSError("forced failure")

        with patch("dxf_export.write_dxf_exchange", side_effect=fail_after_write):
            with self.assertRaisesRegex(OSError, "forced failure"):
                review.write_outputs(self.output, receipt)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.source.read_bytes(), fixture())
