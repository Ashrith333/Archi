from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools/review_wall_clearance.py"
SOURCE = b"%PDF-1.4\nsynthetic reference bytes; not a calibrated drawing\n"
MANIFEST = {
    "profile": "archi-wall-clearance-review-v1",
    "source_sha256": sha256(SOURCE).hexdigest(),
    "units": "mm",
    "span_axis": "x",
    "association": "reviewer_declares_opposed_parallel_walls",
    "clear_span_mm": "4340",
    "walls": [
        {"id": "W01", "side": "low", "current_mm": "229", "proposed_mm": "200"},
        {"id": "W02", "side": "high", "current_mm": "114.5", "proposed_mm": "200"},
    ],
}


class WallClearanceReviewTest(unittest.TestCase):
    def cli(self, spec, source=SOURCE):
        raw = spec if type(spec) is bytes else json.dumps(spec).encode()
        with TemporaryDirectory() as directory:
            p = Path(directory)
            src, manifest = p / "reference.pdf", p / "review.json"
            src.write_bytes(source)
            manifest.write_bytes(raw)
            result = subprocess.run([sys.executable, str(CLI), str(src), str(manifest)],
                                    capture_output=True, text=True, cwd=p, timeout=15)
            self.assertEqual(set(p.iterdir()), {src, manifest})
            self.assertEqual(src.read_bytes(), source)
            self.assertEqual(manifest.read_bytes(), raw)
        return result, sha256(raw).hexdigest()

    def test_nine_exact_scenarios_and_no_authority(self):
        result, digest = self.cli(MANIFEST)
        self.assertEqual(result.returncode, 0, result.stderr)
        j = json.loads(result.stdout)
        self.assertEqual(j["source_sha256"], sha256(SOURCE).hexdigest())
        self.assertEqual(j["manifest_sha256"], digest)
        self.assertEqual(j["authority"], "unresolved")
        self.assertIs(j["can_construct_model"], False)
        self.assertEqual(j["provenance"], "manual_transcription_not_verified")
        entries = {tuple(w["anchor"] for w in v["walls"]): v for v in j["scenarios"]}
        self.assertEqual(len(entries), 9)
        for anchor, width in (("room_face", "4340"), ("centerline", "4311.75"), ("opposite_face", "4283.5")):
            self.assertEqual(entries[anchor, anchor]["clear_span_mm"], width)
        mixed = entries["opposite_face", "room_face"]
        self.assertEqual(mixed["clear_span_mm"], "4369")
        self.assertEqual(mixed["clear_span_change_mm"], "29")
        self.assertEqual([w["room_face_inward_mm"] for w in mixed["walls"]], ["-29", "0"])
        self.assertEqual([w["opposite_face_inward_mm"] for w in mixed["walls"]], ["0", "-85.5"])

    def test_nonpositive_scenarios_remain_unresolved(self):
        spec = deepcopy(MANIFEST)
        spec["clear_span_mm"] = "10.001"
        spec["walls"][0]["current_mm"] = "199.999"
        result, _ = self.cli(spec)
        self.assertEqual(result.returncode, 0, result.stderr)
        entries = json.loads(result.stdout)["scenarios"]
        self.assertEqual(entries[0]["clear_span_mm"], "10.001")
        self.assertEqual(entries[3]["clear_span_mm"], "10.0005")
        self.assertEqual(entries[-1]["status"], "nonpositive_clear_span")
        self.assertIsNone(entries[-1]["clear_span_mm"])

    def test_changed_source_duplicate_wrong_units_and_excess_input(self):
        duplicate = json.dumps(MANIFEST).replace('"units": "mm"', '"units": "m", "units": "mm"').encode()
        cases = [(MANIFEST, SOURCE+b" changed"), (duplicate, SOURCE),
                 (dict(MANIFEST, units="ft"), SOURCE), (b" "*16385, SOURCE)]
        for spec, source in cases:
            with self.subTest(spec_type=type(spec)):
                result, _ = self.cli(spec, source)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")

    def test_invalid_association_order_ids_and_measurement(self):
        cases = [dict(MANIFEST, can_construct_model=True), dict(MANIFEST, span_axis="diagonal"),
                 dict(MANIFEST, association="infer"), dict(MANIFEST, walls=MANIFEST["walls"][::-1]),
                 dict(MANIFEST, clear_span_mm=4340), dict(MANIFEST, clear_span_mm="0")]
        duplicate = deepcopy(MANIFEST)
        duplicate["walls"][1]["id"] = duplicate["walls"][0]["id"]
        cases += [duplicate]
        for spec in cases:
            with self.subTest(spec=spec):
                result, _ = self.cli(spec)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
