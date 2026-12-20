"""Reopen synthetic IFC4 through the exact read-only CLI."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    import ifcopenshell as ifc
except ImportError:
    ifc = None

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(ifc is None, "Optional IFC dependency not installed")
class SpaceDoorEvidence(unittest.TestCase):
    def setUp(self):
        self.f = ifc.file(schema="IFC4")
        self.make("IfcProject")
        self.space = self.make("IfcSpace", Name="R01")
        self.door = self.make("IfcDoor")

    def make(self, cls, **fields):
        fields.setdefault("GlobalId", ifc.guid.new())
        return self.f.create_entity(cls, **fields)

    def boundary(self, space=None, door=None, physical="PHYSICAL", cls="IfcRelSpaceBoundary", **kw):
        return self.make(cls, RelatingSpace=space if space is not None else self.space,
                         RelatedBuildingElement=door if door is not None else self.door,
                         PhysicalOrVirtualBoundary=physical, InternalOrExternalBoundary="EXTERNAL", **kw)

    def report(self, *selection, digest=None, fails=False):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "one.ifc"
            self.f.write(str(p))
            data = p.read_bytes()
            actual = sha256(data).hexdigest()
            args = [sys.executable, "-B", str(ROOT / "tools/review_ifc_space_doors.py"),
                    str(p), "--sha256", digest if digest is not None else actual]
            for guid in selection:
                args.extend(("--space-guid", guid))
            call = subprocess.run(args, capture_output=True, text=True, timeout=15)
            self.assertEqual(p.read_bytes(), data)
            self.assertEqual(list(p.parent.iterdir()), [p])
            if fails:
                self.assertEqual(call.returncode, 2, call.stderr)
                self.assertEqual(call.stdout, "")
                return call.stderr
            self.assertEqual(call.returncode, 0, call.stderr)
            result = json.loads(call.stdout)
            self.assertEqual(result["sha256"], actual)
            self.assertEqual(result["schema"], "IFC4")
            self.assertTrue(all(r["traversal"] == "unresolved" for r in result["spaces"]))
            return result["spaces"]

    def test_only_selected_space_and_direct_physical_door(self):
        selected = self.boundary()
        other = self.make("IfcSpace", Name="Balcony", PredefinedType="EXTERNAL")
        self.boundary(space=other)
        self.boundary(physical="NOTDEFINED")
        self.boundary(door=self.make("IfcOpeningElement"), physical="VIRTUAL")
        self.boundary(door=self.make("IfcWall"))
        row, = self.report(self.space.GlobalId)
        self.assertEqual(row, {"space_guid": self.space.GlobalId, "space_designation": "reviewer_selected",
                               "direct_physical_door_boundaries": [{
                                   "boundary_guid": selected.GlobalId, "boundary_ifc_class": "IfcRelSpaceBoundary",
                                   "door_guid": self.door.GlobalId, "door_ifc_class": "IfcDoor"}],
                               "evidence_status": "records_present", "traversal": "unresolved"})

    def test_missing_records_not_missing_access_and_sorted_selection(self):
        self.space.Name = "Balcony"
        other = self.make("IfcSpace")
        self.make("IfcRelFillsElement", RelatingOpeningElement=self.make("IfcOpeningElement"),
                  RelatedBuildingElement=self.door)
        ids = sorted([self.space.GlobalId, other.GlobalId])
        rows = self.report(*reversed(ids))
        self.assertEqual([r["space_guid"] for r in rows], ids)
        self.assertTrue(all(r["evidence_status"] == "no_supported_records" and not
                            r["direct_physical_door_boundaries"] for r in rows))

    def test_crossed_correspondence_does_not_produce_access_claim(self):
        cls = "IfcRelSpaceBoundary2ndLevel"
        a = self.boundary(cls=cls)
        b = self.boundary(space=self.make("IfcSpace"), cls=cls, CorrespondingBoundary=a)
        self.boundary(space=self.make("IfcSpace"), cls=cls, CorrespondingBoundary=b)
        row, = self.report(self.space.GlobalId)
        self.assertEqual(len(row["direct_physical_door_boundaries"]), 1)
        self.assertNotIn("peer_space_guid", row["direct_physical_door_boundaries"][0])
        self.assertEqual(row["traversal"], "unresolved")

    def test_missing_malformed_wrong_type_or_repeated_selection_refused(self):
        for args in [(), ("bad",), (ifc.guid.new(),), (self.door.GlobalId,), (self.space.GlobalId,)*2]:
            with self.subTest(args=args):
                self.report(*args, fails=True)

    def test_duplicate_and_mutated_root_ids_refused(self):
        duplicate = self.make("IfcWall", GlobalId=self.door.GlobalId)
        self.assertIn("duplicate", self.report(self.space.GlobalId, fails=True))
        duplicate.GlobalId = "broken"
        self.assertIn("Invalid", self.report(self.space.GlobalId, fails=True))

    def test_changed_bytes_refused_even_if_reviewer_selection_exists(self):
        digest = sha256(self.f.to_string().encode()).hexdigest()
        self.space.Name = "changed"
        self.assertIn("does not match", self.report(self.space.GlobalId, digest=digest, fails=True))
