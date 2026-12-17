"""CLI checks on synthetic IFC4 material evidence; no geometry/install claims."""
from hashlib import sha256
import json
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


@unittest.skipIf(ifcopenshell is None, "Optional IFC dependency not installed")
class MaterialEvidence(unittest.TestCase):
    def setUp(self):
        self.model = ifcopenshell.file(schema="IFC4")
        self.make("IfcProject")

    def make(self, cls, **kwargs):
        kwargs.setdefault("GlobalId", ifcopenshell.guid.new())
        return self.model.create_entity(cls, **kwargs)

    def material(self, obj, name="Unverified"):
        definition = self.model.create_entity("IfcMaterial", Name=name)
        return self.make("IfcRelAssociatesMaterial", RelatedObjects=[obj],
                         RelatingMaterial=definition)

    def attach_type(self, obj, typ):
        return self.make("IfcRelDefinesByType", RelatedObjects=[obj], RelatingType=typ)

    def style(self, obj):
        point = self.model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0))
        color = self.model.create_entity("IfcColourRgb", Red=1.0, Green=0.0, Blue=0.0)
        shading = self.model.create_entity("IfcSurfaceStyleShading", SurfaceColour=color)
        style = self.model.create_entity("IfcSurfaceStyle", Side="BOTH", Styles=[shading])
        self.model.create_entity("IfcStyledItem", Item=point, Styles=[style])
        context = self.model.create_entity("IfcGeometricRepresentationContext")
        rep = self.model.create_entity("IfcShapeRepresentation",
                                       ContextOfItems=context, Items=[point])
        obj.Representation = self.model.create_entity("IfcProductDefinitionShape",
                                                      Representations=[rep])

    def run_cli(self, model=None, digest=None, symlink=False):
        data = (self.model if model is None else model).to_string().encode()
        with TemporaryDirectory() as handle:
            f = Path(handle) / "model.ifc"
            f.write_bytes(data)
            target = f
            if symlink:
                target = f.with_name("link.ifc")
                target.symlink_to(f)
            call = subprocess.run(
                [sys.executable, "-B", str(ROOT / "tools/review_ifc_materials.py"),
                 str(target), "--sha256", digest or sha256(data).hexdigest()],
                capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(f.read_bytes(), data)
            self.assertEqual(set(f.parent.iterdir()), {f, target})
            return call

    def rows(self):
        call = self.run_cli()
        self.assertEqual(call.returncode, 0, call.stderr)
        rows = json.loads(call.stdout)["elements"]
        self.assertEqual([r["element_guid"] for r in rows],
                         sorted(r["element_guid"] for r in rows))
        return {r["element_guid"]: r for r in rows}

    def test_occurrence_link_precedes_type_and_preserves_both_witnesses(self):
        wall = self.make("IfcWallStandardCase")
        typ = self.make("IfcWallType")
        type_rel = self.attach_type(wall, typ)
        base = self.material(typ, "Core")
        override = self.material(wall, "Override")
        row = self.rows()[wall.GlobalId]
        self.assertEqual(row["status"], "occurrence")
        self.assertEqual(row["selected_material_relationship_guid"], override.GlobalId)
        self.assertEqual(row["type_material_links"][0]["relationship_guid"], base.GlobalId)
        self.assertEqual(row["type_link_guids"], [type_rel.GlobalId])
        self.assertEqual(row["occurrence_material_links"][0], {
            "relationship_guid": override.GlobalId,
            "definition_class": "IfcMaterial",
            "definition_step_id": override.RelatingMaterial.id(),
        })

    def test_single_type_is_inherited_legacy_window_style_supported(self):
        door = self.make("IfcDoor")
        door_type = self.make("IfcDoorType")
        self.attach_type(door, door_type)
        door_mat = self.material(door_type)
        window = self.make("IfcWindow")
        style = self.make("IfcWindowStyle")
        self.attach_type(window, style)
        window_mat = self.material(style)
        rows = self.rows()
        for obj, rel in [(door, door_mat), (window, window_mat)]:
            row = rows[obj.GlobalId]
            self.assertEqual(row["status"], "type")
            self.assertEqual(row["selected_material_relationship_guid"], rel.GlobalId)
            self.assertEqual(row["occurrence_material_links"], [])

    def test_direct_color_and_names_are_not_material_assignments(self):
        slab = self.make("IfcSlab")
        rail = self.make("IfcRailing", Name="Aluminum")
        unsupported = self.make("IfcBuildingElementProxy", Name="Wall")
        self.style(slab)
        self.material(unsupported)
        rows = self.rows()
        self.assertEqual(set(rows), {slab.GlobalId, rail.GlobalId})
        self.assertEqual(rows[slab.GlobalId]["status"], "presentation_only_observed")
        self.assertTrue(rows[slab.GlobalId]["direct_item_style_observed"])
        self.assertEqual(rows[rail.GlobalId]["status"], "no_assignment_found")
        for row in rows.values():
            self.assertIsNone(row["selected_material_relationship_guid"])

    def test_ambiguity_never_falls_back_to_type_or_style(self):
        wall = self.make("IfcWall")
        typ = self.make("IfcWallType")
        self.attach_type(wall, typ)
        self.material(typ)
        self.material(wall)
        self.material(wall)
        window = self.make("IfcWindow")
        a, b = self.make("IfcWindowType"), self.make("IfcWindowType")
        self.material(a)
        for candidate in (a, b):
            self.attach_type(window, candidate)
        wrong = self.make("IfcSlab")
        self.attach_type(wrong, a)
        for row in self.rows().values():
            self.assertEqual(row["status"], "ambiguous")
            self.assertIsNone(row["selected_material_relationship_guid"])

    def test_wrong_digest_schema_and_duplicate_identity_refused(self):
        wrong_schema = ifcopenshell.file(schema="IFC2X3")
        wrong_schema.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new())
        for call, phrase in [
            (self.run_cli(digest="0" * 64), "does not match"),
            (self.run_cli(model=wrong_schema), "Only IFC4"),
            (self.run_cli(symlink=True), "regular IFC input"),
        ]:
            self.assertEqual(call.returncode, 2)
            self.assertIn(phrase, call.stderr)
            self.assertEqual(call.stdout, "")
        self.make("IfcWall", GlobalId=self.model.by_type("IfcProject")[0].GlobalId)
        call = self.run_cli()
        self.assertEqual(call.returncode, 2)
        self.assertIn("Duplicate IFC identity", call.stderr)
        self.assertEqual(call.stdout, "")
