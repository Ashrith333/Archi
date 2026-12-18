"""Portable, independent synthetic checks through the dimension witness CLI."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

CLI = Path(__file__).resolve().parents[1] / "tools/review_dimension_witnesses.py"


def manifest(**panels):
    return {"profile": "archi-witness-v1", "plot_unit": "pt", "written_unit": "mm", "panels": panels}


def panel(site_x="200", site_y="180", building_x="160", building_y="120"):
    return dict(site_x=[site_x, "10000"], site_y=[site_y, "9000"],
                building_x=[building_x, "8000"], building_y=[building_y, "6000"])


class DimensionWitnessComparisonTests(unittest.TestCase):
    def invoke(self, value, digest=None):
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        with TemporaryDirectory() as space:
            root = Path(space)
            path = root / "review.json"
            path.write_bytes(raw)
            result = subprocess.run([sys.executable, "-B", str(CLI), str(path), "--sha256",
                                     digest or sha256(raw).hexdigest()], cwd=root,
                                    capture_output=True, check=False, timeout=10)
            self.assertEqual(list(root.iterdir()), [path])
            self.assertEqual(path.read_bytes(), raw)
        return result

    def output(self, value):
        r = self.invoke(value)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(r.stderr)
        return json.loads(r.stdout)

    def test_per_axis_signed_rational_differences(self):
        r = self.output(manifest(A101=panel("202"), A201=panel("198")))
        self.assertEqual(r["status"], "nominal_witness_conflict")
        self.assertFalse(r["exact_shared_scale_exists"])
        for sheet, delta in (("A101", "100"), ("A201", "-100")):
            p = r["panels"][sheet]
            self.assertFalse(p["exact_single_panel_scale_exists"])
            a = p["anchors"]["building_x"]
            self.assertEqual(a["mm_per_pt_exact"], "50")
            self.assertEqual(a["plot_minus_written_mm_exact"], dict(site_x=delta, site_y="0", building_x="0", building_y="0"))
        self.assertEqual(r["panels"]["A101"]["anchors"]["site_x"]["plot_minus_written_mm_exact"]["building_y"], "-6000/101")

    def test_panel_agreement_does_not_establish_shared_scale(self):
        r = self.output(manifest(ground=panel(), upper=panel("250", "225", "200", "150")))
        self.assertTrue(all(p["exact_single_panel_scale_exists"] for p in r["panels"].values()))
        self.assertFalse(r["exact_shared_scale_exists"])

    def test_exact_shared_match_not_pdf_verification_or_approval(self):
        value = manifest(ground=panel(), upper=panel())
        r = self.output(value)
        self.assertTrue(r["exact_shared_scale_exists"])
        self.assertEqual(r["status"], "nominal_consistency_only")
        self.assertEqual(r["measurement_provenance"], "manual_transcription_not_verified")
        self.assertNotIn("pdf_sha256", r)
        self.assertEqual(r["manifest_sha256"], sha256(json.dumps(value).encode()).hexdigest())
        self.assertEqual(r["authority"], dict(site="unresolved", building_footprint="unresolved", structural_grid="unresolved"))
        self.assertFalse(r["can_construct_model"])

    def test_malformed_or_stale_manifests_refuse_without_output(self):
        good = manifest(ground=panel())
        for case in (dict(good, plot_unit="pixels"), dict(good, written_unit="ft"),
                     manifest(ground=panel("0")), manifest(ground=panel(200)),
                     manifest(**{"":panel()}), manifest(ground={"site_x":["1","2"]}),
                     b'{"profile":1,"profile":2}', b"[" * 1000 + b"]" * 1000, b" " * 32769):
            with self.subTest(case=str(case)[:80]):
                self.assert_refusal(self.invoke(case))
        self.assert_refusal(self.invoke(good, "0" * 64))

    def assert_refusal(self, r):
        self.assertEqual(r.returncode, 2)
        self.assertFalse(r.stdout)
        self.assertIn(b"Witness comparison refused", r.stderr)
