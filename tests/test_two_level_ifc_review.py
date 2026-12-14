"""Exact review regression on both pre-existing independently measured synthetic IFC4 exports."""
import unittest
try:
    import ifcopenshell
    import ifcopenshell.guid
except ImportError:
    ifcopenshell=None
from intake import InputError
from measured_two_level_geometry import readback,solids,step
from measured_two_level_ifc import export_ifc
from measured_two_level_ifc_review import read_for_review
import test_ifc as occ

FIXTURES=(
 {"profile":"measured_two_level_shell_v1","units":"mm","length_mm":11940,"depth_mm":8270,"wall_mm":187,
  "levels":[{"id":"L00","ffl_mm":0,"slab_mm":183,"wall_height_mm":2917},
            {"id":"L01","ffl_mm":3121,"slab_mm":204,"wall_height_mm":2773}]},
 {"profile":"measured_two_level_shell_v1","units":"mm","length_mm":6389,"depth_mm":5371,"wall_mm":241,
  "levels":[{"id":"L00","ffl_mm":0,"slab_mm":395,"wall_height_mm":2319},
            {"id":"L01","ffl_mm":2484,"slab_mm":165,"wall_height_mm":3283}]},
)
def load(m): return ifcopenshell.file.from_string(export_ifc(m,project_id="d"*32).decode())
def wall(f):return f.by_type("IfcWall")[0]
def upper(f):return max(f.by_type("IfcBuildingStorey"),key=lambda o:o.Elevation)
def rect(o):return o.Representation.Representations[0].Items[0]
def encoded(f):return f.to_string().encode()

@unittest.skipIf(ifcopenshell is None,"Optional IFC dependency unavailable")
class IsolatedIfcMeasuredReview(unittest.TestCase):
    def test_scope_without_any_vendor_or_label_dependency(self):
        for m in FIXTURES:
            with self.subTest(size=(m["length_mm"],m["depth_mm"])):
                f=load(m)
                self.assertEqual(read_for_review(encoded(f))["profile"],m)
                # Deliberately use contradictory author-supplied names/tags/Descriptions and new IDs.
                for entity in f.by_type("IfcRoot"):
                    entity.Name="Third Floor / 9999 mm"
                    entity.Description="NOT THE SOURCE OF GEOMETRY"
                    entity.GlobalId=ifcopenshell.guid.new()
                    if hasattr(entity,"Tag"):entity.Tag="misleading"
                f.header.file_description.description=("Unrelated author header",)
                f.header.file_name.originating_system="Independent"
                review=read_for_review(encoded(f))
                self.assertFalse(review["committed"])
                self.assertEqual(review["profile"],m)
                data=readback(step(solids(review["profile"])))
                self.assertEqual(len(data),10)
                actual=[occ.read_brep(p,occ.settings()) for p in [*f.by_type("IfcSlab"),*f.by_type("IfcWall")]]
                errors=[]
                for s in actual:
                    b=occ.bounds(s)
                    other,=[got.wrapped for got in data if all(abs(x-y)<.001 for x,y in zip(b,occ.bounds(got.wrapped)))]
                    errors.append(abs(occ.volume(s)+occ.volume(other)-2*occ.common_volume(s,other)))
                self.assertLess(max(errors),.002)
                print("source IFC→reconstructed native STEP",m["length_mm"],m["depth_mm"],"max XOR mm³",max(errors))
    def test_unsupported_semantics_fail_closed(self):
        for mutation in ("third","wrong-level-elevation","wrong-world","local-rotation","shifted-wall","fractional",
                         "floating-slab","wrong-containment","wall-depth","uncontained-roof","entity-opening","wrong-units",
                         "missing-wall","third-party-custom-metadata-not-geometry"):
            with self.subTest(mutation=mutation):
                f=load(FIXTURES[0]);up=upper(f);p=wall(f);s=rect(p)
                if mutation=="third":
                    f.create_entity("IfcBuildingStorey", GlobalId=ifcopenshell.guid.new(),Elevation=6100.)
                elif mutation=="wrong-level-elevation":up.Elevation+=1
                elif mutation=="wrong-world":up.ObjectPlacement.RelativePlacement.Location.Coordinates=(0.,0.,3120.)
                elif mutation=="local-rotation":
                    p.ObjectPlacement.RelativePlacement.RefDirection=f.create_entity("IfcDirection",DirectionRatios=(1.,1.,0.))
                elif mutation=="shifted-wall":p.ObjectPlacement.RelativePlacement.Location.Coordinates=(1.,0.,0.)
                elif mutation=="fractional":p.ObjectPlacement.RelativePlacement.Location.Coordinates=(.01,0.,0.)
                elif mutation=="floating-slab":
                    u=next(i for i in up.ContainsElements[0].RelatedElements if i.is_a("IfcSlab"))
                    u.ObjectPlacement.RelativePlacement.Location.Coordinates=(0.,0.,-205.)
                elif mutation=="wrong-containment":
                    up.ContainsElements[0].RelatingStructure=min(f.by_type("IfcBuildingStorey"),key=lambda o:o.Elevation)
                elif mutation=="wall-depth":s.Depth+=1
                elif mutation=="uncontained-roof":f.create_entity("IfcRoof",GlobalId=ifcopenshell.guid.new())
                elif mutation=="entity-opening":f.create_entity("IfcOpeningElement",GlobalId=ifcopenshell.guid.new())
                elif mutation=="wrong-units":
                    next(o for o in f.by_type("IfcSIUnit") if o.UnitType=="LENGTHUNIT").Prefix="CENTI"
                elif mutation=="missing-wall":
                    rel=p.ContainedInStructure[0];rel.RelatedElements=[o for o in rel.RelatedElements if o!=p]
                elif mutation=="third-party-custom-metadata-not-geometry":
                    p.Name="Wall 11940 mm × 187 mm × 2917 mm"
                    p.Representation=None
                with self.assertRaises(InputError):read_for_review(encoded(f))
        for data in (b"",b"PK\0",b"ISO-10303-21;",b" "*262145):
            with self.assertRaises(InputError):read_for_review(data)
if __name__=="__main__":unittest.main()
