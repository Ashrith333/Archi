"""CLI tests against genuine IFC4 STEP syntax, no claimed guard geometry."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    import ifcopenshell
except ImportError:
    ifcopenshell = None

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(ifcopenshell is None, "Optional IFC dependency not installed")
class RailingEvidence(unittest.TestCase):
    def run_report(self, data, digest=None):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "one.ifc"
            p.write_bytes(data)
            call = subprocess.run(
                [sys.executable, "-B", str(ROOT / "tools/review_ifc_railings.py"),
                 str(p), "--sha256", digest or hashlib.sha256(data).hexdigest()],
                capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(p.read_bytes(), data)
            self.assertEqual(list(p.parent.iterdir()), [p])
            return call

    def model(self, schema="IFC4"):
        model = ifcopenshell.file(schema=schema)
        model.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new())
        return model

    def test_only_explicit_occurrences_and_direct_stair_links_count(self):
        model = self.model()
        def make(cls, **kwargs):
            return model.create_entity(cls, GlobalId=ifcopenshell.guid.new(), **kwargs)
        stair = make("IfcStairFlight")
        handrail = make("IfcRailing", PredefinedType="HANDRAIL")
        guardrail = make("IfcRailing", PredefinedType="NOTDEFINED")
        make("IfcBuildingElementProxy", Name="guardrail")
        make("IfcRelAggregates", RelatingObject=stair, RelatedObjects=[handrail])
        call = self.run_report(model.to_string().encode())
        self.assertEqual(call.returncode, 0, call.stderr)
        result = json.loads(call.stdout)
        self.assertEqual(result["evidence_status"], "recorded")
        self.assertEqual(result["stair_rail_coverage"], "unresolved")
        self.assertEqual(result["balcony_guard_coverage"], "unresolved")
        found = {r["railing_guid"]: r for r in result["railings"]}
        self.assertEqual(len(found), 2)
        self.assertEqual(found[handrail.GlobalId]["occurrence_predefined_type"], "HANDRAIL")
        self.assertEqual(found[handrail.GlobalId]["direct_stair_decomposition_parent_guid"], stair.GlobalId)
        self.assertIsNone(found[guardrail.GlobalId]["occurrence_predefined_type"])
        self.assertIsNone(found[guardrail.GlobalId]["direct_stair_decomposition_parent_guid"])

    def test_no_occurrences_does_not_mean_missing_real_railings(self):
        model = self.model()
        model.create_entity("IfcRailingType", GlobalId=ifcopenshell.guid.new(), PredefinedType="GUARDRAIL")
        call = self.run_report(model.to_string().encode())
        self.assertEqual(call.returncode, 0, call.stderr)
        result = json.loads(call.stdout)
        self.assertEqual(result["evidence_status"], "no_typed_occurrences")
        self.assertEqual(result["railings"], [])
        self.assertEqual(result["stair_rail_coverage"], "unresolved")
        self.assertEqual(result["balcony_guard_coverage"], "unresolved")

    def test_wrong_digest_wrong_schema_and_duplicate_identity_refused(self):
        self.assertEqual(self.run_report(self.model().to_string().encode(), "0" * 64).returncode, 2)
        self.assertEqual(self.run_report(self.model("IFC2X3").to_string().encode()).returncode, 2)
        model = self.model()
        guid = model.by_type("IfcProject")[0].GlobalId
        model.create_entity("IfcRailing", GlobalId=guid)
        call = self.run_report(model.to_string().encode())
        self.assertEqual(call.returncode, 2)
        self.assertIn("Duplicate IFC identity", call.stderr)
        self.assertEqual(call.stdout, "")
