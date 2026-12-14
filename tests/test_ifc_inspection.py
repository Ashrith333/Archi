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
