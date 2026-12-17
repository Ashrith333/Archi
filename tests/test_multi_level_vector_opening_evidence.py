"""Source-native marker proof; no elevation, door or wall geometry generated."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from multi_level_vector_review import (OPENING_PROFILE, ReviewDiscrepancy,
                                       review_vector_stack_wall_evidence,
                                       review_vector_stack_opening_evidence)
from test_multi_level_vector_wall_evidence import wall_fixture


def example(defect=None, *, vertical=False):
    def mark(sheet):
        # Independent PDF points for panel B, plotted 100 mm/pt. Long-wall
        # starts at x=258 (horizontal) or y=56 (vertical), thickness=3 pt.
        jambs = ([(258, 64, 261, 64), (258, 73.5, 261, 73.5)] if vertical else
                 [(266, 56, 266, 59), (275.5, 56, 275.5, 59)])
        if defect == "short":
            a,b,c,d = jambs[-1]
            jambs[-1] = (a,b,c,d-.25)
        elif defect == "skew":
            a,b,c,d = jambs[-1]
            jambs[-1] = (a,b,c+.25,d)
        elif defect == "moved":
            a,b,c,d = jambs[-1]
            jambs[-1] = (a+.5,b,c+.5,d)
        elif defect == "omit_jamb":
            jambs.pop()
        elif defect == "duplicate":
            jambs.append(jambs[0])
        elif defect == "extra":
            jambs.append((250, 56, 250, 59))
        elif defect == "omit_jambs":
            jambs.clear()
        for jamb in jambs:
            sheet.line(*jamb)
        sheet.setFont("Helvetica", 6)
        if defect != "omit_caption":
            x = 22 if defect == "wrong_caption_crop" else 233
            caption = "OPEN B L2 MM 800 900" if defect == "wrong_print" else "OPEN B L2 MM 800 950"
            sheet.drawString(x, 150, caption)
            if defect == "duplicate_caption":
                sheet.drawString(x, 138, caption)
    raw, wall = wall_fixture(mark_opening=mark, vertical_b=vertical)
    return raw, {"profile":OPENING_PROFILE, "wall_review":wall,
                 "opening":{"panel":"B","level":"L2","offset_mm":"800","width_mm":"950"}}


class HostedOpeningEvidence(unittest.TestCase):
    def test_exact_horizontal_and_vertical_jambs_remain_plan_evidence(self):
        for vertical, axis in ((False, "X"), (True, "Y")):
            with self.subTest(axis=axis):
                result = review_vector_stack_opening_evidence(*example(vertical=vertical))
                self.assertEqual(result["opening"], {"panel":"B","level":"L2","axis":axis,
                                 "offset_mm":"800","width_mm":"950","end_offset_mm":"1750"})
                self.assertIs(result["can_generate_geometry"], False)
                self.assertEqual(result["status"], "evidence_only")
                self.assertFalse({"door", "geometry", "height_mm"} & result.keys())

    def test_original_wall_review_cannot_silently_ignore_opening_marks(self):
        raw, opening = example()
        with self.assertRaises(ReviewDiscrepancy):
            review_vector_stack_wall_evidence(raw, opening["wall_review"])
        self.assertEqual(review_vector_stack_wall_evidence(*wall_fixture())["status"], "evidence_only")

    def test_incomplete_conflicting_and_unaccounted_source_marks_refused(self):
        for defect in ("short", "skew", "moved", "omit_jamb", "duplicate", "extra", "omit_jambs",
                       "omit_caption", "wrong_caption_crop", "wrong_print", "duplicate_caption"):
            with self.subTest(defect=defect), self.assertRaises(ReviewDiscrepancy):
                review_vector_stack_opening_evidence(*example(defect))

    def test_refuses_wrong_panel_level_touching_ends_and_invalid_scope(self):
        raw, opening = example()
        for change in ({"offset_mm":"0"},{"offset_mm":"1650"},{"offset_mm":"-10"},
                       {"width_mm":"0"},{"width_mm":True},{"offset_mm":"0.999999"},
                       {"width_mm":"1800"},{"panel":"C","level":"L3"},{"panel":"Z"},
                       {"panel":[]},{"panel":"A"},{"level":"L1"},{"type":"door"}):
            data = deepcopy(opening)
            data["opening"].update(change)
            with self.subTest(change=change), self.assertRaises(ReviewDiscrepancy):
                review_vector_stack_opening_evidence(raw, data)

    def test_manifest_only_claim_or_stale_matching_scope_refused(self):
        raw, opening = example()
        for mutation, changed in (
                ({"width_mm":"951"}, raw), ({"offset_mm":"801"}, raw),
                ({}, raw+b"\n"), ({}, wall_fixture()[0])):
            data = deepcopy(opening)
            data["opening"].update(mutation)
            with self.subTest(mutation=mutation), self.assertRaises(ReviewDiscrepancy):
                review_vector_stack_opening_evidence(changed, data)

    def test_read_only_cli_success_and_refusals_without_writes(self):
        cli = Path(__file__).resolve().parents[1] / "tools" / "review_vector_stack.py"
        with TemporaryDirectory() as directory:
            root = Path(directory)
            pdf, manifest = root / "drawing.pdf", root / "evidence.json"
            raw, envelope = example()
            pdf.write_bytes(raw)
            manifest.write_text(json.dumps(envelope))
            def snapshot():
                return {p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in root.iterdir()}
            def call(*flags):
                before = snapshot()
                out = subprocess.run((sys.executable, "-B", str(cli), str(pdf), str(manifest),
                                      *flags), cwd=root, capture_output=True, text=True, timeout=10)
                self.assertEqual(before, snapshot())
                return out
            result = call("--opening-evidence")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")
            self.assertEqual(json.loads(result.stdout)["opening"]["width_mm"], "950")
            for flags in ((), ("--wall-evidence",), ("--wall-evidence","--opening-evidence")):
                with self.subTest(flags=flags):
                    refused = call(*flags)
                    self.assertEqual(refused.returncode, 2)
                    self.assertEqual(refused.stdout, "")
                    self.assertTrue(refused.stderr)
            pdf.write_bytes(raw + b"\n")
            rejected = call("--opening-evidence")
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(rejected.stdout, "")
            self.assertIn("digest does not match", rejected.stderr)
