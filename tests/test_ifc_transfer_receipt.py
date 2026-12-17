import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

try:
    import ifcopenshell
except ImportError:
    ifcopenshell = None

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "archi"))

from ifc_transfer_receipt import ReceiptError, transfer_receipt


def gid(n):
    return ifcopenshell.guid.compress(f"{n:032x}")


def write_fixture(path, *, storey_id=2, elevation=3000., metric_mm=True, host_class="IfcWall",
                  second_host=False, with_void=True, relation_id=5, rehost=False,
                  duplicate=False, name="Wall"):
    model = ifcopenshell.file(schema="IFC4")
    unit = model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE",
                               Prefix="MILLI" if metric_mm else None)
    model.create_entity("IfcProject", GlobalId=gid(1),
                        UnitsInContext=model.create_entity("IfcUnitAssignment", Units=[unit]))
    model.create_entity("IfcBuildingStorey", GlobalId=gid(storey_id), Name="L2",
                        Elevation=elevation)
    wall = model.create_entity(host_class, GlobalId=gid(3), Name=name)
    if second_host or rehost:
        other = model.create_entity("IfcWall", GlobalId=gid(6), Name="Other wall")
    if with_void:
        opening = model.create_entity("IfcOpeningElement", GlobalId=gid(4))
        model.create_entity("IfcRelVoidsElement", GlobalId=gid(relation_id),
                            RelatingBuildingElement=other if rehost else wall,
                            RelatedOpeningElement=opening)
    if duplicate:
        model.create_entity("IfcBeam", GlobalId=gid(3))
    model.write(str(path))


@unittest.skipIf(ifcopenshell is None, "Optional ifcopenshell dependency not installed")
class ReceiptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = Path(self.tmp.name) / "source.ifc"
        self.dst = Path(self.tmp.name) / "destination.ifc"

    def test_no_geometry_claim_and_no_mutation(self):
        write_fixture(self.src)
        write_fixture(self.dst, name="Renamed wall")
        before = {path: path.read_bytes() for path in (self.src, self.dst)}
        receipt = transfer_receipt(self.src, self.dst)
        self.assertEqual(receipt["destination"]["sha256"], hashlib.sha256(before[self.dst]).hexdigest())
        self.assertEqual(receipt["by_ifc_type"]["IfcWall"]["global_id_matches"], [
            {"global_id": gid(3), "field_changes": {"name": {"source": "Wall", "destination": "Renamed wall"}}}
        ])
        self.assertEqual(before, {path: path.read_bytes() for path in (self.src, self.dst)})
        self.assertTrue(any("no geometry" in item for item in receipt["limits"]))

    def test_equal_names_and_coordinates_are_not_identity(self):
        write_fixture(self.src)
        write_fixture(self.dst, storey_id=7)
        group = transfer_receipt(self.src, self.dst)["by_ifc_type"]["IfcBuildingStorey"]
        self.assertFalse(group["global_id_matches"])
        self.assertEqual(group["source_ids_not_found"][0]["global_id"], gid(2))
        self.assertEqual(group["destination_ids_not_found_in_source"][0]["global_id"], gid(7))
        self.assertEqual(group["net_count_change"], 0)

    def test_typed_changes_not_removal(self):
        write_fixture(self.src, with_void=False)
        write_fixture(self.dst, host_class="IfcSlab", with_void=False)
        group = transfer_receipt(self.src, self.dst)["by_ifc_type"]["IfcWall"]
        self.assertFalse(group["source_ids_not_found"])
        self.assertEqual(group["global_id_matches"][0]["field_changes"]["ifc_class"],
                         {"source": "IfcWall", "destination": "IfcSlab"})

    def test_void_relation_regenerated_but_endpoints_match(self):
        write_fixture(self.src)
        write_fixture(self.dst, relation_id=8)
        pairs = transfer_receipt(self.src, self.dst)["hosted_void_endpoint_pairs"]
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["source_relation_ids"], [gid(5)])
        self.assertEqual(pairs[0]["destination_relation_ids"], [gid(8)])

    def test_rehost_same_relation_guid_is_reported_as_topology_change(self):
        write_fixture(self.src, second_host=True)
        write_fixture(self.dst, rehost=True)
        receipt = transfer_receipt(self.src, self.dst)
        pairs = receipt["hosted_void_endpoint_pairs"]
        self.assertEqual([p["host_global_id"] for p in pairs], [gid(3), gid(6)])
        self.assertEqual(pairs[0]["destination_relation_ids"], [])
        self.assertEqual(pairs[1]["destination_relation_ids"], [gid(5)])
        self.assertEqual(receipt["by_ifc_type"]["IfcRelVoidsElement"]["global_id_matches"][0]["field_changes"],
                         {"host_id": {"source": gid(3), "destination": gid(6)}})

    def test_removed_void_with_retained_host(self):
        write_fixture(self.src)
        write_fixture(self.dst, with_void=False)
        pair = transfer_receipt(self.src, self.dst)["hosted_void_endpoint_pairs"][0]
        self.assertTrue(pair["host_global_id_present_in_destination"])
        self.assertFalse(pair["opening_global_id_present_in_destination"])
        self.assertEqual(pair["destination_relation_ids"], [])

    def test_duplicate_global_id_fails_closed(self):
        write_fixture(self.src, duplicate=True)
        write_fixture(self.dst)
        with self.assertRaisesRegex(ReceiptError, "duplicate IFC GlobalId"):
            transfer_receipt(self.src, self.dst)

    def test_elevations_normalized_to_mm(self):
        write_fixture(self.src)
        write_fixture(self.dst, elevation=3., metric_mm=False)
        group = transfer_receipt(self.src, self.dst)["by_ifc_type"]["IfcBuildingStorey"]
        self.assertEqual(group["global_id_matches"], [{"global_id": gid(2), "field_changes": {}}])

    def test_cli_rejects_truncated_input_without_json_receipt(self):
        write_fixture(self.src)
        self.dst.write_bytes(b"ISO-10303-21;")
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tools/review_ifc_transfer.py"),
             str(self.src), str(self.dst)], capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("Missing end-of-file marker", result.stderr)


if __name__ == "__main__":
    unittest.main()
