"""CLI checks for the isolated reviewed-beam profile."""
from copy import deepcopy
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


TOOL = Path(__file__).resolve().parents[1] / "archi" / "reviewed_linear_beam.py"
FLAG = "--confirm-reviewed-beam-benchmark"


def _input(cantilever=False):
    return {"profile": "reviewed-linear-beam-v1", "units": {"force": "N", "length": "mm"},
            "review": "confirmed_synthetic_linear_elastic", "span_mm": 3000 if cantilever else 6000,
            "elastic_modulus_N_per_mm2": 200000,
            "support": "fixed_free" if cantilever else "pin_roller",
            "section": {"area_mm2": 9000, "iy_mm4": 1e8, "iz_mm4": 1e8, "j_mm4": 2e8},
            "load": ({"type": "free_end_point", "downward_N": 10000} if cantilever else
                     {"type": "full_span_udl", "downward_N_per_mm": 10})}


def _run(data, *, confirmed=True, cwd=None):
    if isinstance(data, dict):
        data = json.dumps(data)
    return subprocess.run([sys.executable, "-B", str(TOOL), *([FLAG] if confirmed else [])],
                          input=data, text=True, capture_output=True, timeout=30, cwd=cwd)


def _pinned_available():
    try:
        return version("PyNiteFEA") == "3.1.0"
    except PackageNotFoundError:
        return False


class ReviewedLinearBeam(unittest.TestCase):
    def test_unconfirmed_and_bad_json_never_print_results(self):
        for data, flag in ((_input(), False), ("", True), ("{}"*2049, True),
                           ('{"a":1,"a":2}', True), ('{"a":NaN}', True)):
            with self.subTest(input_kind=type(data).__name__, confirmed=flag):
                r = _run(data, confirmed=flag)
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertTrue(r.stderr)

    def test_invalid_support_units_load_and_missing_properties(self):
        x = _input()
        cases = (dict(x, units={"force":"kN","length":"m"}), dict(x, support="free_free"),
                 dict(x, support="fixed_free"), dict(x, span_mm=True),
                 dict(x, elastic_modulus_N_per_mm2=0), dict(x, load={"type":"full_span_udl","downward_N_per_mm":-5}),
                 dict(x, unreviewed_parameter=True))
        missing = deepcopy(x)
        missing["section"].pop("iz_mm4")
        too_flexible = deepcopy(x)
        too_flexible["section"]["iz_mm4"] = 10
        for data in (*cases, missing, too_flexible):
            with self.subTest(data=data):
                r = _run(data)
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertIn("Beam benchmark refused:", r.stderr)

    def test_real_solver_or_explicit_optional_dependency_refusal(self):
        if not _pinned_available():
            r = _run(_input())
            self.assertEqual((r.returncode, r.stdout), (2, ""))
            self.assertIn("PyNiteFEA 3.1.0", r.stderr)
            return
        expected = ((30000., 30000., 45000000., 8.4375), (10000., 0., 30000000., 4.5))
        fields = ("left_reaction_up_N", "right_reaction_up_N", "moment_magnitude_Nmm",
                  "downward_deflection_mm")
        for i, case in enumerate((False, True)):
            with TemporaryDirectory() as cwd:
                r = _run(_input(case), cwd=cwd)
                self.assertEqual(list(Path(cwd).iterdir()), [])
            self.assertEqual(r.returncode, 0, r.stderr)
            z = json.loads(r.stdout)
            self.assertEqual(z["status"], "benchmark_only")
            self.assertEqual(z["span_mm"], 3000 if case else 6000)
            self.assertEqual(z["moment_station_mm"], 0 if case else 3000)
            for field, value in zip(fields, expected[i]):
                self.assertAlmostEqual(z["solver_results"][field], value, places=6)
                self.assertAlmostEqual(z["independent_reference"][field], value, places=6)
            self.assertNotEqual(z["input_sha256"], "0"*64)
            self.assertIn("construction_use", z["excluded"])
