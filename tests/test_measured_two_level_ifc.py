"""Independent geometric and semantic IFC export gates for both local synthetic fixtures."""
import unittest
try:
    import ifcopenshell
except ImportError:
    ifcopenshell=None
from intake import InputError
from measured_two_level_ifc import export_ifc, verify_ifc
from measured_two_level_geometry import step, solids, readback
import test_ifc as occ

PROFILE="measured_two_level_shell_v1"
MODEL=(
    (11940,8270,187, ((0,183,2917),(3121,204,2773))),
    (6389,5371,241, ((0,395,2319),(2484,165,3283))),
)
def measured(test):
    L,D,T,levels=test
    return {"profile":PROFILE,"units":"mm","length_mm":L,"depth_mm":D,"wall_mm":T,
            "levels":[{"id":name,"ffl_mm":f,"slab_mm":s,"wall_height_mm":h}
                      for name,(f,s,h) in zip(("L00","L01"),levels)]}

def xor(a,b):return abs(occ.volume(a)+occ.volume(b)-2*occ.common_volume(a,b))
def tags(f):
    return {p.Tag:p for p in [*f.by_type("IfcWall"),*f.by_type("IfcSlab")]}

def open_file(m, project="1"*32):
    return ifcopenshell.file.from_string(export_ifc(m,project_id=project).decode("ascii"))

@unittest.skipIf(ifcopenshell is None,"Optional IFC dependency unavailable")
class Ifc4TwoLevel(unittest.TestCase):
    def test_independent_mm_elevations_native_step_and_world_placements(self):
        for fixture in MODEL:
            with self.subTest(footprint=fixture[:2]):
                L,D,t,levels=fixture
                m=measured(fixture)
                native=readback(step(solids(m)))
                f=open_file(m)
                opened=tags(f)
                self.assertEqual(len(opened),10)
                self.assertFalse(f.by_type("IfcSpace"))
                self.assertFalse(f.by_type("IfcRoof"))
                self.assertFalse(f.by_type("IfcStair"))
                self.assertFalse(f.by_type("IfcOpeningElement"))
                worst=0
                for storey,(base,thickness,height) in zip(sorted(f.by_type("IfcBuildingStorey"),key=lambda r:r.Name),levels):
                    level=storey.Name
                    self.assertEqual(storey.Elevation,base)
                    parts={k.split(":")[1]:occ.read_brep(p,occ.settings()) for k,p in opened.items() if k.startswith(level+":")}
                    slab=parts.pop("slab")
                    self.assertEqual(tuple(round(x,7) for x in occ.bounds(slab)),(0,0,base-thickness,L,D,base))
                    self.assertAlmostEqual(occ.volume(slab),L*D*thickness,places=3)
                    self.assertAlmostEqual(sum(occ.volume(x) for x in parts.values()),
                                           (L*D-(L-2*t)*(D-2*t))*height,places=3)
                    for role,p in {"slab":slab,**parts}.items():
                        self.assertTrue(occ.BRepCheck_Analyzer(p,True).IsValid())
                        if role!="slab":self.assertEqual(tuple(round(occ.bounds(p)[i],7) for i in (2,5)),(base,base+height))
                        candidates=[s.wrapped for s in native if all(abs(a-b)<.001 for a,b in zip(occ.bounds(s.wrapped),occ.bounds(p)))]
                        self.assertEqual(len(candidates),1,(level,role))
                        worst=max(worst,xor(p,candidates[0]))
                print(fixture[:2],"two elevations",tuple(x[0] for x in levels),"maximum IFC→STEP XOR mm3",worst)
                self.assertLess(worst,.002)

    def test_identity_and_semantic_tamper_refusal(self):
        m=measured(MODEL[0])
        a,b,c=(open_file(m, x*32) for x in ("1","1","2"))
        self.assertEqual([e.GlobalId for e in a.by_type("IfcRoot")],[e.GlobalId for e in b.by_type("IfcRoot")])
        self.assertFalse({e.GlobalId for e in a.by_type("IfcRoot")}&{e.GlobalId for e in c.by_type("IfcRoot")})
        for variant in ("bad-storey","world-offset","wrong-containment","phantom-roof"):
            file=open_file(m)
            up=next(s for s in file.by_type("IfcBuildingStorey") if s.Name=="L01")
            low=next(s for s in file.by_type("IfcBuildingStorey") if s.Name=="L00")
            if variant=="bad-storey":up.Elevation+=1
            if variant=="world-offset":up.ObjectPlacement.RelativePlacement.Location.Coordinates=(0.,0.,3122.)
            if variant=="wrong-containment":up.ContainsElements[0].RelatingStructure=low
            if variant=="phantom-roof":
                file.create_entity("IfcRoof",GlobalId=ifcopenshell.guid.new())
            with self.assertRaises(InputError):verify_ifc(file.to_string().encode("ascii"),m)
        with self.assertRaises(InputError):export_ifc(m,project_id="missing")
        with self.assertRaises(InputError):export_ifc({**m,"stair":True},project_id="0"*32)
        import measured_two_level_ifc as exporter
        native=exporter.ifc
        try:
            exporter.ifc=None
            self.assertFalse(exporter.available())
            with self.assertRaises(InputError):exporter.export_ifc(m,project_id="0"*32)
        finally:
            exporter.ifc=native

if __name__=="__main__":unittest.main()
