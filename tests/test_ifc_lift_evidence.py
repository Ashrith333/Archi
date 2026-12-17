"""CLI evidence from IFC STEP records without geometry or names inference."""
from hashlib import sha256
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
class LiftEvidence(unittest.TestCase):
    def setUp(self):
        self.model = ifcopenshell.file(schema="IFC4")
        self.make("IfcProject")

    def make(self, kind, **fields):
        fields.setdefault("GlobalId", ifcopenshell.guid.new())
        return self.model.create_entity(kind, **fields)

    def run_report(self, data=None, digest=None):
        if data is None:
            data = self.model.to_string().encode()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "one.ifc"
            path.write_bytes(data)
            call = subprocess.run(
                [sys.executable, "-B", str(ROOT / "tools/review_ifc_lifts.py"), str(path),
                 "--sha256", digest or sha256(data).hexdigest()],
                capture_output=True, timeout=15, text=True,
            )
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(list(path.parent.iterdir()), [path])
            return call

    def result(self):
        call = self.run_report()
        self.assertEqual(call.returncode, 0, call.stderr)
        result = json.loads(call.stdout)
        self.assertEqual(result["landing_door_coverage"], "unresolved")
        self.assertEqual(result["served_levels"], "unresolved")
        self.assertEqual(result["sha256"], sha256(self.model.to_string().encode()).hexdigest())
        return result

    def test_explicit_elevator_aggregate_and_hosted_door_records(self):
        lift = self.make("IfcTransportElement", PredefinedType="ELEVATOR")
        door = self.make("IfcDoor")
        opening = self.make("IfcOpeningElement", PredefinedType="OPENING")
        wall = self.make("IfcWall")
        agg = self.make("IfcRelAggregates", RelatingObject=lift, RelatedObjects=[door])
        fill = self.make("IfcRelFillsElement", RelatingOpeningElement=opening,
                         RelatedBuildingElement=door)
        void = self.make("IfcRelVoidsElement", RelatingBuildingElement=wall,
                         RelatedOpeningElement=opening)
        result = self.result()
        self.assertEqual(result["evidence_status"], "recorded")
        record, = result["elevators"]
        self.assertEqual(record["lift_guid"], lift.GlobalId)
        link, = record["linked_doors"]
        self.assertEqual(link["door_guid"], door.GlobalId)
        self.assertEqual(link["relationships"], [
            {"relationship_kind": "IfcRelAggregates", "relationship_guid": agg.GlobalId,
             "direction": "lift_to_door"}])
        self.assertEqual(link["opening_records"], {
            "status": "explicit_fill_and_host_records", "opening_guid": opening.GlobalId,
            "fill_relationship_guid": fill.GlobalId, "host_guid": wall.GlobalId,
            "host_ifc_class": "IfcWall", "void_relationship_guid": void.GlobalId})

    def test_orphan_typed_lift_and_same_storey_door_stay_unresolved(self):
        lift = self.make("IfcTransportElement", PredefinedType="ELEVATOR")
        door = self.make("IfcDoor", Name="Lift landing door")
        level = self.make("IfcBuildingStorey")
        self.make("IfcRelContainedInSpatialStructure", RelatingStructure=level,
                  RelatedElements=[lift, door])
        record, = self.result()["elevators"]
        self.assertEqual(record["door_link_status"], "no_supported_direct_door_record")
        self.assertEqual(record["linked_doors"], [])

    def test_proxy_escalator_and_type_only_do_not_count(self):
        proxy = self.make("IfcBuildingElementProxy", Name="Lift")
        escalator = self.make("IfcTransportElement", Name="Lift", PredefinedType="ESCALATOR")
        typed_only = self.make("IfcTransportElement", Name="Lift")
        lift_type = self.make("IfcTransportElementType", PredefinedType="ELEVATOR")
        self.make("IfcRelDefinesByType", RelatingType=lift_type, RelatedObjects=[typed_only])
        self.make("IfcRelAggregates", RelatingObject=proxy, RelatedObjects=[self.make("IfcDoor")])
        self.make("IfcRelNests", RelatingObject=escalator, RelatedObjects=[self.make("IfcDoor")])
        r = self.result()
        self.assertEqual(r["evidence_status"], "no_explicit_elevator_occurrences")
        self.assertEqual(r["other_transport_occurrences"], 2)
        self.assertEqual(r["elevators"], [])

    def test_non_door_and_wrong_direction_dont_count(self):
        lift = self.make("IfcTransportElement", PredefinedType="ELEVATOR")
        coupled = self.make("IfcWindow", Name="Landing door")
        wrong = self.make("IfcDoor")
        self.make("IfcRelNests", RelatingObject=lift, RelatedObjects=[coupled])
        self.make("IfcRelAggregates", RelatingObject=wrong, RelatedObjects=[lift])
        record, = self.result()["elevators"]
        self.assertEqual(record["linked_doors"], [])

    def test_door_explicitly_connected_in_reverse_and_nested_by_second_lift(self):
        left = self.make("IfcTransportElement", PredefinedType="ELEVATOR")
        right = self.make("IfcTransportElement", PredefinedType="ELEVATOR")
        door = self.make("IfcDoor")
        self.make("IfcRelConnectsElements", RelatingElement=door, RelatedElement=left)
        self.make("IfcRelNests", RelatingObject=right, RelatedObjects=[door])
        rows = {r["lift_guid"]: r["linked_doors"][0] for r in self.result()["elevators"]}
        for item in rows.values():
            self.assertEqual(item["association_status"], "multiple_elevators_linked")
            self.assertEqual(item["opening_records"]["status"], "no_explicit_opening_fill")
        self.assertEqual(rows[left.GlobalId]["relationships"][0]["direction"], "door_to_lift")
        self.assertEqual(rows[right.GlobalId]["relationships"][0]["direction"], "lift_to_door")

    def test_ambiguous_wall_hosts_do_not_resolve_host(self):
        lift = self.make("IfcTransportElement", PredefinedType="ELEVATOR")
        door = self.make("IfcDoor")
        opening = self.make("IfcOpeningElement")
        self.make("IfcRelNests", RelatingObject=lift, RelatedObjects=[door])
        self.make("IfcRelFillsElement", RelatingOpeningElement=opening, RelatedBuildingElement=door)
        for _ in range(2):
            self.make("IfcRelVoidsElement", RelatingBuildingElement=self.make("IfcWall"),
                      RelatedOpeningElement=opening)
        row = self.result()["elevators"][0]["linked_doors"][0]["opening_records"]
        self.assertEqual(row["status"], "ambiguous_void_host")
        self.assertIsNone(row["host_guid"])

    def test_wrong_digest_unsupported_schema_and_bad_step_refuse(self):
        wrong = ifcopenshell.file(schema="IFC2X3")
        for call in (self.run_report(digest="0" * 64),
                     self.run_report(wrong.to_string().encode()),
                     self.run_report(b"ISO-10303-21;")):
            self.assertEqual(call.returncode, 2, call.stderr)
            self.assertEqual(call.stdout, "")

    def test_duplicate_identity_and_missing_relationship_endpoint_refuse(self):
        lift = self.make("IfcTransportElement", PredefinedType="ELEVATOR")
        door = self.make("IfcDoor")
        self.make("IfcRelConnectsElements", RelatingElement=lift, RelatedElement=door)
        raw = self.model.to_string().encode()
        ref = f",#{lift.id()},#{door.id()});".encode()
        bad = raw.replace(ref, f",$,#{door.id()});".encode())
        self.assertNotEqual(bad, raw)
        bad_call = self.run_report(bad)
        self.assertEqual(bad_call.returncode, 2, bad_call.stderr)
        self.assertEqual(bad_call.stdout, "")
        door.GlobalId = lift.GlobalId
        call = self.run_report()
        self.assertEqual(call.returncode, 2, call.stderr)
        self.assertIn("Duplicate IFC identity", call.stderr)
