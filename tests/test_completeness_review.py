"""Drive the local review entry point using an actual Archi HTTP export."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import rhino3dm as rhino
import test_courtyard_workflow as fixture


ROOT = Path(__file__).resolve().parents[1]


def review(path, revision=1, digest=None):
    h = digest or sha256(path.read_bytes()).hexdigest()
    return subprocess.run([sys.executable, "-B", str(ROOT / "tools/completeness_review.py"),
                           str(path), "--sha256", h, "--revision", str(revision)],
                          text=True, capture_output=True, timeout=15)


class CompletenessReview(unittest.TestCase):
    request = fixture.CourtyardWorkflow.request
    setUp = fixture.CourtyardWorkflow.setUp
    launch = fixture.CourtyardWorkflow.launch
    stop = staticmethod(fixture.CourtyardWorkflow.stop)
    call = fixture.CourtyardWorkflow.call
    snapshot = fixture.CourtyardWorkflow.snapshot

    def test_archi_export_read_only_scoped_material_evidence(self):
        self.launch()
        brief = fixture.CASES[0][1]
        preview = self.call("/api/brief/preview", {"brief": brief})
        project = self.call("/api/projects/from-brief", {"brief": brief, "review_token": preview["review_token"]})
        before = self.snapshot()
        scope = self.call("/api/projects/" + project["id"] + "/export/3dm?revision=1&layers=outside_west")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scoped.3dm"
            path.write_bytes(scope)
            stamp = path.stat().st_mtime_ns
            result = review(path)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["revision"], 1)
            self.assertEqual(report["sha256"], sha256(scope).hexdigest())
            self.assertEqual(report["scope"], "supplied_export_populated_layers_only")
            self.assertEqual(report["layers"], [{"layer": "outside_west", "objects": 1,
                                                "bound_objects": 1, "material": "Archi Preview - Wall"}])
            self.assertEqual({x["kind"]: x["status"] for x in report["checks"]},
                             {"stair_rail": "unresolved", "balcony_guard": "unresolved",
                              "balcony_access": "unresolved", "lift_door": "unresolved",
                              "presentation_material": "verified_for_export"})
            for flag in ("all_declared_model_checks_verified", "finish_spec_verified", "code_compliance_verified"):
                self.assertIs(report[flag], False)
            self.assertEqual(path.read_bytes(), scope)
            self.assertEqual(path.stat().st_mtime_ns, stamp)
            self.assertEqual(review(path, revision=2).returncode, 2)
            self.assertEqual(review(path, digest="0" * 64).returncode, 2)
            link = Path(tmp) / "link.3dm"
            link.symlink_to(path)
            self.assertEqual(review(link).returncode, 2)
            fifo = Path(tmp) / "fifo.3dm"
            os.mkfifo(fifo)
            self.assertEqual(review(fifo, digest=report["sha256"]).returncode, 2)
            broken = rhino.File3dm.FromByteArray(scope)
            layer = broken.Layers[0]
            self.assertNotEqual(layer.RenderMaterialIndex, -1)
            layer.RenderMaterialIndex = -1
            impostor = Path(tmp) / "display-color-only.3dm"
            self.assertTrue(broken.Write(str(impostor), 8))
            rejected = review(impostor)
            self.assertEqual(rejected.returncode, 0, rejected.stderr)
            self.assertEqual(json.loads(rejected.stdout)["checks"][-1]["status"], "unresolved")
            invalid = Path(tmp) / "invalid.3dm"
            invalid.write_bytes(b"not a Rhino export")
            self.assertEqual(review(invalid).returncode, 2)
        self.assertEqual(self.snapshot(), before)
