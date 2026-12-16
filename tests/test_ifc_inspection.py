"""Loopback preflight acceptance using native independently authored IFC4 data."""
import hashlib
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request,urlopen

import test_ifc_import as fixture
import ifc_import

PATH="/api/ifc-inspection"
MIME="application/x-step"


def multi():
    """Add two real product declarations, one ambiguous and one indirect."""
    api=fixture.ifcopenshell
    f=api.file.from_string(fixture.make_source("multi_storey").decode())
    lo,hi=sorted(f.by_type("IfcBuildingStorey"),key=lambda o:o.Elevation)
    hi.Name="Customer floor name should not be returned"
    def add(kind,**fields):
        return f.create_entity(kind,GlobalId=api.guid.new(),**fields)
    door=add("IfcDoor")
    add("IfcWindow")  # no direct assignment
    wall=add("IfcWall")
    add("IfcRelContainedInSpatialStructure",RelatingStructure=hi,RelatedElements=[door,wall])
    add("IfcRelContainedInSpatialStructure",RelatingStructure=lo,RelatedElements=[wall])
    return f.to_string().encode()


class Inspection(unittest.TestCase):
    setUp=fixture.IfcImportWorkflow.setUp
    req=fixture.IfcImportWorkflow.req
    upload=fixture.IfcImportWorkflow.upload
    refuses=fixture.IfcImportWorkflow.refuses

    def snapshot(self):
        return {p.relative_to(self.store):p.read_bytes() if p.is_file() else None
                for p in self.store.rglob("*")}

    def check_file(self,data):
        before=self.snapshot()
        with urlopen(Request(self.origin+PATH,data,{"Content-Type":MIME}),timeout=40) as r:
            self.assertEqual((r.status,r.headers["Cache-Control"]),(200,"no-store"))
            reply=json.load(r)
        self.assertEqual(before,self.snapshot())
        self.assertIs(reply["committed"],False)
        self.assertFalse({"id","revision","model","proposal_token"}&reply.keys())
        self.assertEqual(reply["sha256"],hashlib.sha256(data).hexdigest())
        return reply

    @unittest.skipIf(fixture.ifcopenshell is None,"Optional IFC backend is absent")
    def test_multi_storey_report_is_not_import(self):
        data=multi()
        report=self.check_file(data)
        self.assertEqual(report["source_unit"],"m")
        self.assertEqual(report["schema"],"IFC4")
        self.assertIs(report["profile_match"],False)
        self.assertIn("storey",report["reason"])
        self.assertNotIn("Customer floor",json.dumps(report))
        self.assertEqual(report["opening_elements"],2)
        self.assertEqual(report["totals"],dict(walls=5,slabs=1,doors=1,windows=1))
        self.assertEqual(report["unresolved"],dict(walls=1,slabs=0,doors=0,windows=1))
        self.assertEqual([(o["elevation_mm"],o["walls"],o["slabs"],o["doors"],o["windows"])
                          for o in report["storeys"]],[(475.,4,1,0,0),(3000.,0,0,1,0)])
        self.refuses(data,"storey")
        self.assertEqual(self.snapshot(),{})

    @unittest.skipIf(fixture.ifcopenshell is None,"Optional IFC backend is absent")
    def test_check_matches_build_without_writing(self):
        data=fixture.make_source()
        report=self.check_file(data)
        self.assertIs(report["profile_match"],True)
        self.assertIsNone(report["reason"])
        self.assertEqual(report["storeys"][0]["elevation_mm"],475.)  # NOT WCS 3975
        self.assertEqual(self.snapshot(),{})
        built=self.upload(data)
        self.assertEqual(built["source"]["sha256"],report["sha256"])
        self.assertEqual(built["revision"],1)
        self.assertTrue(self.snapshot())
        invalid=fixture.make_source("wrong_host")
        denied=self.check_file(invalid)
        self.assertIs(denied["profile_match"],False)
        self.assertIn("declared wall",denied["reason"])
        self.refuses(invalid,"declared wall")
        self.assertEqual(report,self.check_file(data))

    def test_invalid_inputs_and_no_backend(self):
        for path,data,mime in ((PATH,b"bad",MIME),(PATH,b"not ifc","application/json"),
                               (PATH+"?build=1",b"bad",MIME),(PATH,b"",MIME)):
            with self.assertRaises(HTTPError) as err:
                self.req(path,data,mime)
            self.assertEqual(err.exception.code,422)
        with patch.object(ifc_import,"ifcopenshell",None):
            with self.assertRaises(HTTPError) as err:
                self.req(PATH,b"bad",MIME)
            self.assertEqual(err.exception.code,422)
            self.assertIn("IfcOpenShell",json.load(err.exception)["error"])
        self.assertEqual(self.snapshot(),{})


def doorway_source():
    from ifc_export import build_ifc
    return build_ifc(dict(length=8610,depth=5470,thickness=213,height=3270,slab=177,
                          openings=[dict(id="D14",wall="south",center=2140,width=932,height=2134,base=0)]),
                     project_id="doorway-evidence-fixture")


@unittest.skipIf(fixture.ifcopenshell is None,"Optional IFC backend is absent")
class DoorwayInspection(unittest.TestCase):
    setUp=Inspection.setUp
    snapshot=Inspection.snapshot
    check_file=Inspection.check_file

    def result_for(self,f):
        report=self.check_file(f.to_string().encode())
        self.assertIn("Not a door, circulation",report["doorway_geometry"]["scope"])
        return report["doorway_geometry"]

    def row(self,f):
        row,=self.result_for(f)["rows"]
        return row

    def test_verified_and_host_mismatch_against_native_solids(self):
        import test_ifc as native
        f=doorway_source()
        door,=f.by_type("IfcOpeningElement")
        relation,=f.by_type("IfcRelVoidsElement")
        host=relation.RelatingBuildingElement
        row=self.row(f)
        self.assertEqual(row,dict(mark="D14",opening_guid=door.GlobalId,host_guid=host.GlobalId,
                                  status="verified",width_mm=932,height_mm=2134,thickness_mm=213))
        expected=native.box(1674,0,0,2606,213,2134)
        settings=native.settings()
        self.assertLess(native.common_volume(native.read_brep(host,settings),expected),1)
        loc=door.ObjectPlacement.RelativePlacement.Location
        x,y,z=loc.Coordinates
        loc.Coordinates=(x,y+400,z)
        self.assertEqual(self.row(f)["status"],"host_mismatch")
        self.assertAlmostEqual(native.common_volume(native.read_brep(host,settings),expected),
                               native.volume(expected),delta=1)

    def test_touching_vs_positive_native_obstruction(self):
        import test_ifc as native
        f=doorway_source()
        west=next(w for w in f.by_type("IfcWall") if w.Name=="West wall")
        loc=west.ObjectPlacement.RelativePlacement.Location
        loc.Coordinates=(1461.,0.,0.)  # East face coincides with the aperture's west face.
        self.assertEqual(self.row(f)["status"],"verified")
        loc.Coordinates=(2000.,0.,0.)
        row=self.row(f)
        self.assertEqual((row["status"],row["blocking_guids"]),("obstructed",[west.GlobalId]))
        expected=native.box(1674,0,0,2606,213,2134)
        self.assertAlmostEqual(native.common_volume(native.read_brep(west,native.settings()),expected),
                               213*213*2134,delta=1)
        west.Representation.Representations[0].RepresentationType="Brep"
        row=self.row(f)
        self.assertEqual(row["status"],"unresolved")
        self.assertNotIn("blocking_guids",row)

    def test_checks_fail_closed(self):
        f=doorway_source()
        door,=f.by_type("IfcOpeningElement")
        rel,=f.by_type("IfcRelVoidsElement")
        original=rel.GlobalId
        rel.GlobalId=door.GlobalId
        row=self.row(f)
        self.assertEqual((row["status"],row["opening_guid"],row["host_guid"]),("unresolved",None,None))
        rel.GlobalId=original
        orientation=door.ObjectPlacement.RelativePlacement
        orientation.RefDirection=f.create_entity("IfcDirection",(1.,1.,0.))
        row=self.row(f)
        self.assertEqual(row["status"],"unresolved")
        self.assertIn("opening geometry",row["reason"])
        orientation.RefDirection=None
        f.create_entity("IfcBuildingStorey",GlobalId=fixture.ifcopenshell.guid.new())
        row=self.row(f)
        self.assertEqual(row["status"],"unresolved")
        self.assertIn("storey",row["reason"])

    def test_mark_alone_does_not_prove_aperture_and_row_count_is_bounded(self):
        f=doorway_source()
        door,=f.by_type("IfcOpeningElement")
        door.ObjectType=None
        self.assertEqual(self.row(f)["status"],"unresolved")
        door.Tag="W14"
        self.assertEqual(self.result_for(f)["rows"],[])
        for i in range(65):
            f.create_entity("IfcOpeningElement",GlobalId=fixture.ifcopenshell.guid.new(),Tag=f"D{i}")
        result=self.result_for(f)
        self.assertEqual(result["rows"],[])
        self.assertIn("Too many",result["reason"])

    def test_raised_and_full_wall_voids_are_not_doorway_evidence(self):
        f=doorway_source()
        door,=f.by_type("IfcOpeningElement")
        location=door.ObjectPlacement.RelativePlacement.Location
        x,y,z=location.Coordinates
        location.Coordinates=(x,y,z+100)
        self.assertEqual(self.row(f)["status"],"host_mismatch")
        location.Coordinates=(0.,y,z)
        profile=door.Representation.Representations[0].Items[0].SweptArea
        profile.XDim=8610.
        _,center_y=profile.Position.Location.Coordinates
        profile.Position.Location.Coordinates=(4305.,center_y)
        self.assertEqual(self.row(f)["status"],"host_mismatch")

    def test_through_axis_comes_from_cutter_geometry_not_wall_aspect(self):
        import test_ifc as native
        f=doorway_source()
        door,=f.by_type("IfcOpeningElement")
        rel,=f.by_type("IfcRelVoidsElement")
        host=rel.RelatingBuildingElement
        wall_profile=host.Representation.Representations[0].Items[0].SweptArea
        wall_profile.XDim,wall_profile.YDim=500.,700.
        wall_profile.Position.Location.Coordinates=(250.,350.)
        door_profile=door.Representation.Representations[0].Items[0].SweptArea
        door_profile.XDim,door_profile.YDim=400.,700.
        door_profile.Position.Location.Coordinates=(200.,350.)
        door.ObjectPlacement.RelativePlacement.Location.Coordinates=(50.,0.,0.)
        west=next(w for w in f.by_type("IfcWall") if w.Name=="West wall")
        west.ObjectPlacement.RelativePlacement.Location.Coordinates=(-213.,0.,0.)
        row=self.row(f)
        self.assertEqual(tuple(row[k] for k in ("status","width_mm","height_mm","thickness_mm")),
                         ("verified",400,2134,700))
        expected=native.box(50,0,0,450,700,2134)
        self.assertLess(native.common_volume(native.read_brep(host,native.settings()),expected),1)

    def test_authored_joins_and_fills_abstain(self):
        f=doorway_source()
        rel,=f.by_type("IfcRelVoidsElement")
        wall=rel.RelatingBuildingElement
        west=next(w for w in f.by_type("IfcWall") if w.Name=="West wall")
        join=f.create_entity("IfcRelConnectsElements",GlobalId=fixture.ifcopenshell.guid.new(),
                             RelatingElement=wall,RelatedElement=west)
        row=self.row(f)
        self.assertEqual(row["status"],"unresolved")
        self.assertIn("Joined",row["reason"])
        f.remove(join)
        f.create_entity("IfcRelFillsElement",GlobalId=fixture.ifcopenshell.guid.new(),
                        RelatingOpeningElement=rel.RelatedOpeningElement,RelatedBuildingElement=west)
        row=self.row(f)
        self.assertEqual(row["status"],"unresolved")
        self.assertIn("unfilled",row["reason"])

    def test_missing_void_host_never_claims_open_or_returns_internal_error(self):
        f=doorway_source()
        rel,=f.by_type("IfcRelVoidsElement")
        # Skip the Python setter's required-field enforcement: external STEP
        # files can still contain a null mandatory reference.
        lines=f.to_string().splitlines()
        prefix=f"#{rel.id()}="
        index=next(i for i,line in enumerate(lines) if line.startswith(prefix))
        host_token=f"#{rel.RelatingBuildingElement.id()},"
        self.assertIn(host_token,lines[index])
        lines[index]=lines[index].replace(host_token,"$,")
        raw="\n".join(lines).encode()
        before=self.snapshot()
        try:
            report=self.check_file(raw)
        except HTTPError as err:
            self.assertEqual(err.code,422)
            self.assertIn("invalid",json.load(err)["error"])
        else:
            row,=report["doorway_geometry"]["rows"]
            self.assertEqual(row["status"],"unresolved")
        self.assertEqual(before,self.snapshot())

    def test_opening_relationship_count_is_bounded(self):
        f=doorway_source()
        rel,=f.by_type("IfcRelVoidsElement")
        for _ in range(128):
            f.create_entity("IfcRelVoidsElement",GlobalId=fixture.ifcopenshell.guid.new(),
                            RelatingBuildingElement=rel.RelatingBuildingElement,
                            RelatedOpeningElement=rel.RelatedOpeningElement)
        result=self.result_for(f)
        self.assertEqual(result["rows"],[])
        self.assertIn("Too many opening or fill",result["reason"])
