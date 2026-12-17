"""Native STEP acceptance against a separately authored synthetic sheet."""

from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import multi_level_vector_step as native
from multi_level_vector_fixture import readymade
from multi_level_vector_review import review_vector_stack


class ReviewedSlabStep(unittest.TestCase):
    def test_actual_cli_writes_only_private_native_step_for_matching_source(self):
        body, review = readymade()
        with TemporaryDirectory() as root:
            p = Path(root)
            source, manifest, destination = (p / path for path in ("sheet.pdf", "review.json", "example.step"))
            source.write_bytes(body)
            manifest.write_text(json.dumps(review))
            args = [sys.executable, "-B", native.__file__, str(source), str(manifest), str(destination)]
            without_confirmation = subprocess.run(args, capture_output=True, text=True, timeout=30)
            self.assertEqual(without_confirmation.returncode, 2, without_confirmation.stderr)
            self.assertFalse(destination.exists())
            result = subprocess.run([*args, "--confirm-reviewed-slab-export"],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual({f.name for f in p.iterdir()}, {"sheet.pdf", "review.json", "example.step"})
            data = destination.read_bytes()
            receipt = json.loads(result.stdout)
            self.assertEqual((receipt["units"], receipt["step_sha256"], receipt["pdf_sha256"]),
                             ("mm", sha256(data).hexdigest(), sha256(body).hexdigest()))
            self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o600)
            a, b = Fraction("8839.2"), Fraction("7924.8")
            cut_w, cut_d = Fraction("1778"), Fraction("2209.8")
            for row, z, t, idx in zip(receipt["slabs"], (0, 2845, 5875, 9080, 12010),
                                      map(Fraction, ("172.5", "197", "205.5", "212", "187")),
                                      range(1, 6), strict=True):
                hole = idx == 2
                self.assertEqual(row, {"level": f"L{idx}", "top_mm": str(z), "base_mm": str(z - t),
                                       "through_void": hole,
                                       "volume_mm3": str((a*b-(cut_w*cut_d if hole else 0))*t)})
            self.assertTrue(data.startswith(b"ISO-10303-21;"))
            self.assertEqual(source.read_bytes(), body)

    def test_existing_destination_and_altered_source_do_not_write(self):
        body, review = readymade()
        with TemporaryDirectory() as root:
            p = Path(root)
            destination = p / "present.step"
            destination.write_bytes(b"keep")
            with self.assertRaisesRegex(ValueError, "already exists"):
                native.export_step(body, review, destination)
            self.assertEqual(destination.read_bytes(), b"keep")
            dangling = p / "dangling.step"
            dangling.symlink_to(p / "absent-target")
            with self.assertRaisesRegex(ValueError, "already exists"):
                native.export_step(body, review, dangling)
            self.assertTrue(dangling.is_symlink())
            self.assertFalse(dangling.exists())
            new_step = p / "new.step"
            with self.assertRaisesRegex(ValueError, "[Dd]igest"):
                native.export_step(body + b"\n", review, new_step)
            self.assertFalse(new_step.exists())

    def test_grid_only_cannot_author_slab_footprint_and_units_cannot_change(self):
        body, manifest = readymade()
        result = review_vector_stack(body, manifest)
        with self.assertRaisesRegex(ValueError, "grid lines alone"):
            native._layout({key: value for key, value in result.items() if key != "footprint_mm"})
        layout = native._layout(result)
        with TemporaryDirectory() as root:
            p = Path(root) / "wrong-unit.step"
            self.assertEqual(native._shape(*layout).exportStep(str(p)), native.IFSelect_RetDone)
            data = p.read_bytes()
            prior = b"SI_UNIT(.MILLI.,.METRE.)"
            self.assertIn(prior, data)
            p.write_bytes(data.replace(prior, b"SI_UNIT($,.METRE.)"))
            with self.assertRaisesRegex(ValueError, "millimetres only"):
                native._read_step(p, layout)

    def test_readback_rejects_shifted_void_even_at_identical_volume(self):
        body, manifest = readymade()
        layout = native._layout(review_vector_stack(body, manifest))
        xs, ys, levels = layout
        wrong_x = (xs[0], xs[1] + 25, xs[2] + 25, xs[-1])
        with TemporaryDirectory() as root:
            p = Path(root) / "shifted.step"
            wrong = native._shape(wrong_x, ys, levels)
            self.assertEqual(wrong.exportStep(str(p)), native.IFSelect_RetDone)
            with self.assertRaisesRegex(ValueError, "station"):
                native._read_step(p, layout)


if __name__ == "__main__":
    unittest.main()
