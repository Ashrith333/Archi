"""Local end-to-end IFC4 CLI, coupled spatial roles, and native STEP cross-check."""
from hashlib import sha256
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

import cadquery as cq

import multi_level_vector_ifc as exporter
from multi_level_vector_review import review_vector_stack
from multi_level_vector_step import export_step, _layout
from multi_level_vector_fixture import readymade
from test_ifc import settings, read_brep, common_volume, volume

CLI = Path(__file__).resolve().parents[1] / "archi" / "multi_level_vector_ifc.py"
FLAG = "--confirm-reviewed-slab-export"


@unittest.skipIf(exporter.ifc is None, "Optional IfcOpenShell not installed")
class MultiLevelVectorIfc(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name)
        self.raw, self.manifest = readymade()
        self.pdf, self.review, self.output = [self.path / n for n in ("sheet.pdf", "review.json", "slabs.ifc")]
        self.pdf.write_bytes(self.raw)
        self.review.write_text(json.dumps(self.manifest))

    def invoke(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), str(self.pdf),
                               str(self.review), str(self.output), *args],
                              capture_output=True, text=True, timeout=30)

    def test_cli_native_ifc_and_step_material_agree(self):
        result = self.invoke(FLAG)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["ifc_sha256"], sha256(self.output.read_bytes()).hexdigest())
        self.assertEqual(report["units"], "mm")
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o600)
        f = exporter.ifc.open(str(self.output))
        rels = sorted(f.by_type("IfcRelContainedInSpatialStructure"),
                      key=lambda r: r.RelatingStructure.Elevation)
        self.assertEqual([r.RelatingStructure.Elevation for r in rels], [0,2845,5875,9080,12010])
        cut, = f.by_type("IfcRelVoidsElement")
        self.assertEqual(cut.RelatingBuildingElement, rels[1].RelatedElements[0])
        self.assertEqual(cut.RelatedOpeningElement.PredefinedType, "OPENING")
        self.assertEqual([x["through_void"] for x in report["slabs"]], [False, True, False, False, False])
        step = self.path / "slabs.step"
        export_step(self.raw, self.manifest, step)
        reference = sorted(cq.importers.importStep(str(step)).val().Solids(),
                           key=lambda o: o.BoundingBox().zmax)
        for r, solid in zip(rels, reference):
            with self.subTest(level=r.RelatingStructure.Name):
                native = read_brep(r.RelatedElements[0], settings())
                shared = common_volume(native, solid.wrapped)
                self.assertAlmostEqual(shared / volume(native), 1, places=8)
                self.assertAlmostEqual(shared / solid.Volume(), 1, places=8)
        uncut = read_brep(cut.RelatingBuildingElement, settings(voids=False))
        with_void = read_brep(cut.RelatingBuildingElement, settings())
        self.assertAlmostEqual(volume(uncut)-volume(with_void),1778*2209.8*197,delta=.02)

    def test_cli_requires_approval_and_never_overwrites(self):
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertFalse(self.output.exists())
        self.output.write_bytes(b"existing")
        self.assertNotEqual(self.invoke(FLAG).returncode, 0)
        self.assertEqual(self.output.read_bytes(), b"existing")
        self.output.unlink()
        self.output.symlink_to(self.path / "missing")
        self.assertNotEqual(self.invoke(FLAG).returncode, 0)
        self.assertTrue(self.output.is_symlink())
        self.assertFalse((self.path/"missing").exists())

    def test_false_evidence_leaves_no_output(self):
        self.pdf.write_bytes(self.raw + b"\n")
        self.assertNotEqual(self.invoke(FLAG).returncode, 0)
        self.assertFalse(self.output.exists())
        self.pdf.write_bytes(self.raw)
        self.review.write_text(json.dumps({"pdf_sha256": self.manifest["pdf_sha256"]}))
        self.assertNotEqual(self.invoke(FLAG).returncode, 0)
        self.assertFalse(self.output.exists())

    def test_reopened_shifted_or_unhosted_void_is_not_accepted(self):
        layout = _layout(review_vector_stack(self.raw, self.manifest))
        data = exporter._build(layout, self.manifest["pdf_sha256"], "fixture")
        for kind in ("shifted_same_volume", "wrong_host", "missing_subtraction"):
            f = exporter.ifc.file.from_string(data.decode("ascii"))
            cut, = f.by_type("IfcRelVoidsElement")
            with self.subTest(kind=kind):
                if kind == "shifted_same_volume":
                    loc = cut.RelatedOpeningElement.ObjectPlacement.RelativePlacement.Location
                    x,y,z = loc.Coordinates
                    loc.Coordinates = (x+15,y,z)
                elif kind == "wrong_host":
                    cut.RelatingBuildingElement = next(s for s in f.by_type("IfcSlab") if s.Tag == "L1-SLAB")
                else:
                    f.remove(cut)
                with self.assertRaises(ValueError):
                    exporter._verify(f.to_string().encode("ascii"), layout)
