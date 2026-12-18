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
    def run_report(self, data, digest=None, review=None):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "one.ifc"
            p.write_bytes(data)
            opts, expected_files = [], [p]
            if review is not None:
                schedule = p.with_suffix(".json")
                schedule.write_bytes(review)
                opts.extend(("--stair-side-review", str(schedule)))
                expected_files.append(schedule)
            call = subprocess.run(
                [sys.executable, "-B", str(ROOT / "tools/review_ifc_railings.py"),
                 str(p), "--sha256", digest or hashlib.sha256(data).hexdigest(), *opts],
                capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(p.read_bytes(), data)
            self.assertEqual(set(p.parent.iterdir()), set(expected_files))
            if review is not None:
                self.assertEqual(schedule.read_bytes(), review)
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

    def test_reviewed_flight_sides_distinguish_records_missing_and_unresolved(self):
        model = self.model()
        def make(cls, **kwargs):
            return model.create_entity(cls, GlobalId=ifcopenshell.guid.new(), **kwargs)
        documented = make("IfcStairFlight")
        unresolved = make("IfcStairFlight")
        missing = make("IfcStairFlight", Name="stairs with rails")
        only_left = make("IfcRailing", PredefinedType="HANDRAIL")
        unassigned = make("IfcRailing", PredefinedType="HANDRAIL")
        stair_only = make("IfcRailing", PredefinedType="HANDRAIL")
        stair = make("IfcStair")
        make("IfcRelAggregates", RelatingObject=stair, RelatedObjects=[stair_only, missing])
        make("IfcRelAggregates", RelatingObject=documented, RelatedObjects=[only_left])
        make("IfcRelAggregates", RelatingObject=unresolved, RelatedObjects=[unassigned])
        data = model.to_string().encode()
        digest = hashlib.sha256(data).hexdigest()
        def item(flight, sides, entries):
            return {"flight_guid": flight.GlobalId, "expected_sides": sides, "handrail_side_assignments": entries}
        schedule = {"ifc_sha256": digest, "flights": [
            item(documented, ["left", "right"], {"left": only_left.GlobalId}),
            item(unresolved, ["right"], {}),
            item(missing, ["left"], {}),
        ]}
        raw = json.dumps(schedule).encode()
        call = self.run_report(data, review=raw)
        self.assertEqual(call.returncode, 0, call.stderr)
        report = json.loads(call.stdout)
        self.assertEqual(report["stair_rail_coverage"], "unresolved")
        evidence = report["stair_side_review"]
        self.assertEqual(evidence["review_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(evidence["side_source"], "reviewer_declaration")
        self.assertEqual(
            [[side["status"] for side in f["expected_side_evidence"]] for f in evidence["flight_reviews"]],
            [["observed_typed_record_with_reviewed_side", "missing_direct_side_evidence"],
             ["unresolved_unassigned_direct_railing_records"], ["missing_direct_side_evidence"]])
        self.assertEqual(evidence["flight_reviews"][1]["unassigned_direct_railing_guids"], [unassigned.GlobalId])
        for wrong in [
            {**schedule, "ifc_sha256": "f" * 64},
            {**schedule, "flights": [item(stair, ["left"], {})]},
            {**schedule, "flights": [item(missing, ["left"], {"left": stair_only.GlobalId})]},
            {**schedule, "flights": [item(missing, ["left"], {"left": only_left.GlobalId})]},
            {**schedule, "flights": [item(documented, ["left", "left"], {})]},
            {**schedule, "flights": [item(documented, ["left", "right"], {"left": only_left.GlobalId, "right": only_left.GlobalId})]},
            {**schedule, "flights": schedule["flights"][:1] * 2},
            {**schedule, "flights": [item(documented, ["left"], {"left": []})]},
        ]:
            with self.subTest(wrong=wrong):
                call = self.run_report(data, review=json.dumps(wrong).encode())
                self.assertEqual(call.returncode, 2, call.stderr)
                self.assertEqual(call.stdout, "")
        for wrong in [b'{"flights":[],"flights":[]}', b" " * (16 * 1024 + 1), b"1" * 5000]:
            call = self.run_report(data, review=wrong)
            self.assertEqual(call.returncode, 2, call.stderr)
            self.assertEqual(call.stdout, "")
