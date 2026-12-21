"""Exercise distinct native IFC wall/slab voids, not just IFC relationship counts."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import cadquery as cq
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT

import multi_level_vector_hosted_void_ifc as writer
from test_ifc import ifcopenshell, read_brep, settings, volume
from test_multi_level_vector_wall_cut_step import digest, inputs


def independent_read(ifc_data, vertical):
    from ifcopenshell.util.unit import calculate_unit_scale
    f = ifcopenshell.file.from_string(ifc_data.decode("ascii"))
    assert f.schema=="IFC4" and calculate_unit_scale(f)==.001
    walls={w.Tag:w for w in f.by_type("IfcWall")}
    slabs={s.Tag:s for s in f.by_type("IfcSlab")}
    assert len(walls)==len(slabs)==len(f.by_type("IfcBuildingStorey"))==5
    assert len(f.by_type("IfcOpeningElement"))==len(f.by_type("IfcRelVoidsElement"))==2
    assert {r.RelatingBuildingElement.Tag for r in f.by_type("IfcRelVoidsElement")}=={"L2-WALL","L2-SLAB"}
    assert not f.by_type("IfcRelFillsElement")
    groups={r.RelatingStructure.Name:{x.Tag for x in r.RelatedElements}
            for r in f.by_type("IfcRelContainedInSpatialStructure")}
    assert groups=={f"L{i}":{f"L{i}-SLAB",f"L{i}-WALL"} for i in range(1,6)}
    for i,n in enumerate((1931200000,1639500000,2688000000,2649600000,2592000000),1):
        wall=read_brep(walls[f"L{i}-WALL"],settings())
        slab=read_brep(slabs[f"L{i}-SLAB"],settings())
        assert abs(volume(wall)-n)<.05 and abs(volume(slab)-(7334400000 if i==2 else 7680000000))<.05
        for z in (i*3000-3155,i*3000-3080,i*3000-3005):
            state=BRepClass3d_SolidClassifier(slab,gp_Pnt(4900,3800,z),1e-5).State()
            assert state==(TopAbs_OUT if i==2 else TopAbs_IN)
        if i==2:
            shape=cq.Shape.cast(wall)
            bb=shape.BoundingBox()
            expected=(2000,2400,3000,2300,5000,5650) if vertical else (2000,2400,3000,4600,2700,5650)
            assert len(shape.Faces())==10 and shape.Shells()[0].wrapped.Closed()
            assert max(abs(a-b) for a,b in zip((bb.xmin,bb.ymin,bb.zmin,bb.xmax,bb.ymax,bb.zmax),expected))<1e-4
            points=(((2010,3600,4000),False),((2290,3600,4000),False),
                    ((2150,3100,4000),True),((2150,4300,4000),True),
                    ((2150,3600,3590),True),((2150,3600,5110),True)) if vertical else (
                    ((3200,2410,4000),False),((3200,2690,4000),False),
                    ((2700,2550,4000),True),((3800,2550,4000),True),
                    ((3200,2550,3590),True),((3200,2550,5110),True))
            for coords,want in points:
                assert BRepClass3d_SolidClassifier(wall,gp_Pnt(*coords),1e-5).State()==(TopAbs_IN if want else TopAbs_OUT)


@unittest.skipIf(ifcopenshell is None,"Optional IfcOpenShell not installed")
class HostedVoidIfc(unittest.TestCase):
    def test_native_readback_both_wall_axes_and_distinct_slab_void(self):
        for vertical in (False,True):
            with self.subTest(vertical=vertical):
                data,report=writer.build_verified_hosted_void_ifc(*inputs(vertical))
                independent_read(data,vertical)
                self.assertEqual(report["ifc_sha256"],sha256(data).hexdigest())
                self.assertEqual(report["opening"]["host"],"L2-WALL")
                self.assertEqual(report["opening"]["axis"],"Y" if vertical else "X")
                self.assertEqual(report["opening"]["section_readback"], {
                    "fixed_axis":"X" if vertical else "Y",
                    "fixed_coordinate_mm":"2150" if vertical else "2550",
                    "horizontal_axis":"Y" if vertical else "X", "vertical_axis":"Z",
                    "outer_bounds_mm": ["2400","3000","5000","5650"] if vertical else ["2000","3000","4600","5650"],
                    "opening_bounds_mm": ["3200","3600","4150","5100"] if vertical else ["2800","3600","3750","5100"],
                    "net_area_mm2": "5465000"})
                self.assertEqual([p["level"] for p in report["slabs"] if p["through_void"]],["L2"])
                self.assertEqual([p["level"] for p in report["walls"] if p["through_void"]],["L2"])

    def test_source_geometry_or_authority_refusal(self):
        raw,m,w,o=inputs()
        wrong=deepcopy(m);wrong["opening"]["offset_mm"]="801"
        taller=deepcopy(w);taller["height_mm_by_level"]["L5"]="2701"
        for args in ((raw+b"\n",m,w,o),(raw,m,w,dict(o,header_offset_mm="2651")),
                     (raw,m,w,dict(o,sill_offset_mm="0")),(raw,m,taller,o),
                     (raw,wrong,w,dict(o,opening_manifest_sha256=digest(wrong)))):
            with self.subTest(args=args[3]), self.assertRaises(ValueError):
                writer.build_verified_hosted_void_ifc(*args)

    def test_native_readback_rejects_wrong_host_or_same_volume_shifted_cut(self):
        args=inputs()
        evidence, rows, level, axis, hole = writer.wall_cut._geometry(*args)
        layout=writer._layout(evidence)
        data,_=writer.build_verified_hosted_void_ifc(*args)
        for move in ("host","shift","slab"):
            f=ifcopenshell.file.from_string(data.decode("ascii"))
            wall,= (r for r in f.by_type("IfcRelVoidsElement") if r.RelatingBuildingElement.is_a()=="IfcWall")
            slab,= (r for r in f.by_type("IfcRelVoidsElement") if r.RelatingBuildingElement.is_a()=="IfcSlab")
            if move=="host":
                wall.RelatingBuildingElement=next(x for x in f.by_type("IfcWall") if x.Tag=="L3-WALL")
            elif move=="shift":
                loc=wall.RelatedOpeningElement.ObjectPlacement.RelativePlacement.Location
                x,y,z=loc.Coordinates
                loc.Coordinates=(x,y,z+20.)
            else:
                slab.RelatingBuildingElement=next(x for x in f.by_type("IfcSlab") if x.Tag=="L3-SLAB")
            with self.subTest(move=move), self.assertRaises(ValueError):
                writer._verify(f.to_string().encode("ascii"),layout,rows,level,axis,hole)

            if move == "shift":
                native = cq.Shape.cast(read_brep(wall.RelatingBuildingElement,settings()))
                with self.assertRaisesRegex(ValueError,"contour differs"):
                    writer._wall_section(native,dict(rows)[level],axis,hole)
                outside = list(dict(rows)[level])
                outside[1],outside[4] = 2299, 2301
                with self.assertRaisesRegex(ValueError,"one valid native wall section"):
                    writer._wall_section(native,outside,axis,hole)

    def test_cli_requires_opt_in_and_never_overwrites_or_stages_refused_result(self):
        tool=Path(__file__).resolve().parents[1]/"archi"/"multi_level_vector_hosted_void_ifc.py"
        with TemporaryDirectory() as folder:
            root=Path(folder)
            raw,m,w,o=inputs()
            pdf,mp,wp,op,out=[root/n for n in ("plan.pdf","opening.json","walls.json","height.json","result.ifc")]
            pdf.write_bytes(raw)
            for p,value in ((mp,m),(wp,w),(op,o)):
                p.write_text(json.dumps(value))
            inputs_before={p.name:p.read_bytes() for p in root.iterdir()}
            cmd=[sys.executable,"-B",str(tool),str(pdf),str(mp),str(wp),str(op),str(out)]
            def call(*flags):
                return subprocess.run([*cmd,*flags],capture_output=True,text=True,timeout=50)
            flag="--confirm-reviewed-hosted-voids"
            self.assertEqual(call().returncode,2)
            op.write_text('{"profile":"duplicate",'+json.dumps(o)[1:])
            self.assertEqual(call(flag).returncode,2)
            self.assertFalse(out.exists())
            op.write_text(json.dumps(o))
            out.symlink_to(root/"nonexistent.ifc")
            self.assertEqual(call(flag).returncode,2)
            self.assertTrue(out.is_symlink())
            out.unlink()
            ok=call(flag)
            self.assertEqual(ok.returncode,0,ok.stderr)
            before=out.read_bytes()
            independent_read(before,False)
            self.assertEqual(json.loads(ok.stdout)["ifc_sha256"],sha256(before).hexdigest())
            self.assertEqual(stat.S_IMODE(out.stat().st_mode),0o600)
            self.assertEqual(call(flag).returncode,2)
            self.assertEqual(out.read_bytes(),before)
            self.assertEqual({p.name:p.read_bytes() for p in root.iterdir() if p!=out},inputs_before)
