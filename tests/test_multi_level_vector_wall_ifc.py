"""Read actual IFC4 geometry independently against the reviewed wall fixture dimensions."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT
from OCP.gp import gp_Pnt
import cadquery as cq

import multi_level_vector_wall_ifc as writer
from test_ifc import ifcopenshell, read_brep, settings, volume
from test_multi_level_vector_wall_step import BOXES, inputs


def reopen(path):
    from ifcopenshell.util.unit import calculate_unit_scale

    f = ifcopenshell.open(str(path))
    assert f.schema=="IFC4" and calculate_unit_scale(f)==.001
    rels = sorted(f.by_type("IfcRelContainedInSpatialStructure"),key=lambda r:r.RelatingStructure.Elevation)
    assert len(rels)==len(f.by_type("IfcBuildingStorey"))==len(f.by_type("IfcSlab"))==len(f.by_type("IfcWall"))==5
    cut, = f.by_type("IfcRelVoidsElement")
    assert len(f.by_type("IfcOpeningElement"))==1 and not f.by_type("IfcRelFillsElement")
    for n, (rel, expected) in enumerate(zip(rels,BOXES)):
        top=n*3000
        assert rel.RelatingStructure.Elevation==top and len(rel.RelatedElements)==2
        wall, = (x for x in rel.RelatedElements if x.is_a()=="IfcWall")
        slab, = (x for x in rel.RelatedElements if x.is_a()=="IfcSlab")
        assert wall.PredefinedType=="SOLIDWALL" and slab.PredefinedType=="FLOOR"
        assert not wall.HasOpenings and (cut.RelatingBuildingElement==slab)==(n==1)
        for node, target in ((wall,expected), (slab,(0,0,top-160,8000,6000,top))):
            brep=read_brep(node, settings()); shape=cq.Shape.cast(brep); b=shape.BoundingBox()
            got=(b.xmin,b.ymin,b.zmin,b.xmax,b.ymax,b.zmax)
            assert max(abs(x-y) for x,y in zip(got,target))<.0001
            x,y,z,X,Y,Z=target
            want=(X-x)*(Y-y)*(Z-z)
            if node==slab:
                if n==1: want-=1800*1200*160
                for zz in (top-155, top-80, top-5):
                    assert BRepClass3d_SolidClassifier(brep,gp_Pnt(4900,3800,zz),1e-5).State()==(
                        TopAbs_OUT if n==1 else TopAbs_IN)
                    assert BRepClass3d_SolidClassifier(brep,gp_Pnt(1250,1000,zz),1e-5).State()==TopAbs_IN
            else:
                assert shape.Shells()[0].wrapped.Closed() and len(shape.Faces())==6
            assert abs(volume(brep)-want)<.05


@unittest.skipIf(writer.slabs.ifc is None, "Optional IfcOpenShell not installed")
class TypedFiveStoreyWalls(unittest.TestCase):
    def test_explicit_cli_emits_real_ifc_and_independent_reopen(self):
        pdf,m,a=inputs()
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            source,manifest,auth,out=(folder/x for x in ("plan.pdf","manifest.json","height.json","model.ifc"))
            source.write_bytes(pdf);manifest.write_text(json.dumps(m));auth.write_text(json.dumps(a))
            app=Path(writer.__file__)
            command=[sys.executable,"-B",str(app),str(source),str(manifest),str(auth),str(out)]
            before={x.name:x.read_bytes() for x in folder.iterdir()}
            no_flag=subprocess.run(command,text=True,capture_output=True,timeout=30)
            self.assertNotEqual(no_flag.returncode,0); self.assertFalse(out.exists())
            result=subprocess.run([*command,"--confirm-reviewed-walls-and-slabs"],text=True,capture_output=True,check=True,timeout=30)
            report=json.loads(result.stdout)
            self.assertEqual(report["ifc_sha256"],sha256(out.read_bytes()).hexdigest())
            self.assertEqual(report["units"],"mm")
            self.assertEqual(report["bytes"],out.stat().st_size)
            self.assertEqual(stat.S_IMODE(out.stat().st_mode),0o600)
            self.assertEqual(before,{x.name:x.read_bytes() for x in folder.iterdir() if x!=out})
            reopen(out)

    def test_out_of_range_and_stale_authority_never_write(self):
        pdf,m,a=inputs()
        with TemporaryDirectory() as tmp:
            out=Path(tmp)/"out.ifc"
            for level,height in (("L1","2840.000001"),("L5","2720.000001"),("L3","0")):
                am=deepcopy(a);am["height_mm_by_level"][level]=height
                with self.subTest(level=level),self.assertRaises(ValueError):
                    writer.export_wall_ifc(pdf,m,am,out)
            m2=deepcopy(m);m2["stack"]["levels"][3]["slab_thickness_mm"]="155"
            with self.assertRaisesRegex(ValueError,"canonical wall manifest digest"):
                writer.export_wall_ifc(pdf,m2,a,out)
            with self.assertRaisesRegex(ValueError,"digest"):
                writer.export_wall_ifc(pdf+b"\n",m,a,out)
            self.assertEqual(list(Path(tmp).iterdir()),[])

    def test_existing_or_symlink_destination_never_replaced(self):
        pdf,m,a=inputs()
        with TemporaryDirectory() as tmp:
            target=Path(tmp)/"old.ifc";target.write_bytes(b"keep")
            sym=Path(tmp)/"new.ifc";sym.symlink_to(target)
            for path in target,sym:
                with self.assertRaisesRegex(ValueError,"never replaced"):
                    writer.export_wall_ifc(pdf,m,a,path)
            self.assertEqual(target.read_bytes(),b"keep"); self.assertTrue(sym.is_symlink())

    def test_serialized_shifted_wall_and_wrong_slab_void_fail_verification(self):
        pdf,m,a=inputs()
        e=writer.review_vector_stack_wall_evidence(pdf,m)
        plan=writer._layout(e)
        walls=writer._wall_layout(e,m,a)
        data=writer._augment(plan,walls,e["pdf_sha256"],writer._digest(m),writer._digest(a))
        for alteration in ("wall","void"):
            f=ifcopenshell.file.from_string(data.decode("ascii"))
            if alteration=="wall":
                wall=next(x for x in f.by_type("IfcWall") if x.Name=="L1-WALL")
                wall.ObjectPlacement.RelativePlacement.Location.Coordinates=(1001.0,1200.0,0.0)
            else:
                cut,=f.by_type("IfcRelVoidsElement")
                cut.RelatingBuildingElement=next(x for x in f.by_type("IfcSlab") if x.Name=="L3-SLAB")
            with self.subTest(alteration=alteration),self.assertRaises(ValueError):
                writer._verify_full(f.to_string().encode("ascii"),plan,walls)
