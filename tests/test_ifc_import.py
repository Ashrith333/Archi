"""HTTP intake controls using a standalone metre IFC fixture, not Archi's writer."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen

from OCP.BRepCheck import BRepCheck_Analyzer

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"archi"))
from app import Handler,Server
from test_dxf import read_step
from test_ifc import bounds,box,common_volume,cut,ifcopenshell,volume

L,D,T,H,S=5875,4550,175,2775,160
ORIGIN=[8200.,-1700.,3975.]
EXPECTED_DOOR={"id":"D03","wall":"south","center":1450,"width":815,"height":2055,"base":0}
EXPECTED_WINDOW={"id":"W04","wall":"east","center":2635,"width":1185,"height":1120,"base":825}


def make_source(mode=None):
    """Author native IFC entities directly; use metre units and nested frames."""
    f=ifcopenshell.file(schema="IFC4")
    e=f.create_entity

    def root(kind, name=None, **attrs):
        return e(kind, GlobalId=ifcopenshell.guid.new(), Name=name, **attrs)

    def point(*coordinates):
        return e("IfcCartesianPoint",Coordinates=tuple(map(float,coordinates)))

    def axis(x,y,z):
        return e("IfcAxis2Placement3D",Location=point(x,y,z))

    def place(parent,x,y,z):
        return e("IfcLocalPlacement",PlacementRelTo=parent,RelativePlacement=axis(x,y,z))

    geom=e("IfcGeometricRepresentationContext",ContextType="Model",CoordinateSpaceDimension=3,
           Precision=1e-8,WorldCoordinateSystem=axis(0,0,0))
    units=e("IfcUnitAssignment",Units=[e("IfcSIUnit",UnitType="LENGTHUNIT",Name="METRE")])
    project=root("IfcProject","Verification studio",RepresentationContexts=[geom],UnitsInContext=units)
    site=root("IfcSite","Site",CompositionType="ELEMENT",ObjectPlacement=place(None,10,-5,2.5))
    bldg=root("IfcBuilding","Hexa",CompositionType="ELEMENT",ObjectPlacement=place(site.ObjectPlacement,-2,3,1))
    level=root("IfcBuildingStorey","Floor",CompositionType="ELEMENT",Elevation=.475,
               ObjectPlacement=place(bldg.ObjectPlacement,-1,.1,.475))
    for parent,child in [(project,site),(site,bldg),(bldg,level)]:
        root("IfcRelAggregates",RelatingObject=parent,RelatedObjects=[child])
    if mode=="multi_storey":
        level2=root("IfcBuildingStorey","Extra storey",CompositionType="ELEMENT",Elevation=3.,
                    ObjectPlacement=place(bldg.ObjectPlacement,-1,.1,3.))
        root("IfcRelAggregates",RelatingObject=bldg,RelatedObjects=[level2])

    def body(a,b,c):
        a,b,c=(v/1000 for v in (a,b,c))
        profile=e("IfcRectangleProfileDef",ProfileType="AREA",XDim=a,YDim=b,
                  Position=e("IfcAxis2Placement2D",Location=point(a/2,b/2)))
        shape=e("IfcExtrudedAreaSolid",SweptArea=profile,Position=axis(0,0,0),
                ExtrudedDirection=e("IfcDirection",DirectionRatios=(0.,0.,1.)),Depth=c)
        rep=e("IfcShapeRepresentation",ContextOfItems=geom,RepresentationIdentifier="Body",RepresentationType="SweptSolid",Items=[shape])
        return e("IfcProductDefinitionShape",Representations=[rep])

    def structure(kind,name,x,y,z,a,b,c):
        # Origin of exterior geometry intentionally offset from storey X/Y.
        return root(kind,name,ObjectPlacement=place(level.ObjectPlacement,(1200+x)/1000,(200+y)/1000,z/1000),
                    Representation=body(a,b,c))

    south=structure("IfcWall","Segment 8",0,0,0,L,T,H)
    north=structure("IfcWall","Segment 4",0,D-T,0,L,T,H)
    east=structure("IfcWall","Segment 6",L-T,T,0,T,D-2*T,H)
    west=structure("IfcWall","Segment 7",0,T,0,T,D-2*T,H)
    slab=structure("IfcSlab","Plinth",0,0,-S,L,D,S)
    root("IfcRelContainedInSpatialStructure",RelatingStructure=level,RelatedElements=[south,north,east,west,slab])
    door=EXPECTED_DOOR
    start=door["center"]-door["width"]/2
    d=root("IfcOpeningElement","Cut 3",Tag=door["id"],PredefinedType="OPENING",
           ObjectPlacement=place(south.ObjectPlacement,start/1000,-.0012,0),
           Representation=body(door["width"],T+2.4,door["height"]))
    win=EXPECTED_WINDOW
    start=win["center"]-win["width"]/2-T
    w=root("IfcOpeningElement",win["id"],PredefinedType="OPENING",
           ObjectPlacement=place(east.ObjectPlacement,-.0012,start/1000,win["base"]/1000),
           Representation=body(T+2.4,win["width"],win["height"]))
    root("IfcRelVoidsElement",RelatingBuildingElement=south,RelatedOpeningElement=d)
    root("IfcRelVoidsElement",RelatingBuildingElement=north if mode=="wrong_host" else east,RelatedOpeningElement=w)
    return f.to_string().encode("utf-8")


def ground_truth():
    door=EXPECTED_DOOR
    center,w,h=door["center"],door["width"],door["height"]
    v_d=box(center-w/2,0,0,center+w/2,T,h)
    win=EXPECTED_WINDOW
    center,w,h,z=(win[k] for k in ("center","width","height","base"))
    v_w=box(L-T,center-w/2,z,L,center+w/2,z+h)
    # Different corner ownership from the input file; check occupied space.
    return [
        cut(box(T,0,0,L-T,T,H),v_d),box(T,D-T,0,L-T,D,H),box(0,0,0,T,D,H),
        cut(box(L-T,0,0,L,D,H),v_w),box(0,0,-S,L,D,0),
    ]


class IfcImportWorkflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.store=self.folder/"projects"
        self.store.mkdir()
        server=Server(("127.0.0.1",0),Handler)
        self.addCleanup(server.server_close)
        server.data=self.store
        self.origin="http://127.0.0.1:"+str(server.server_port)
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)

    def req(self,route,body=None,ctype="application/json"):
        with urlopen(Request(self.origin+route,body,{"Content-Type":ctype}),timeout=40) as response:
            blob=response.read()
            return json.loads(blob) if response.headers.get_content_type()=="application/json" else blob

    def upload(self,body,*,lock_exterior=False):
        boundary="independent-authored-metre-ifc"
        lock=(f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="lock_exterior"\r\n\r\ntrue'.encode()
              if lock_exterior else b"")
        form=(f'--{boundary}\r\nContent-Disposition: form-data; name="ifc"; filename="studio.ifc"\r\n'
              'Content-Type: application/octet-stream\r\n\r\n').encode()+body+lock+f"\r\n--{boundary}--\r\n".encode()
        return self.req("/api/projects",form,f"multipart/form-data; boundary={boundary}")

    def refuses(self,raw,anchor):
        before={p.name for p in self.store.iterdir()}
        with self.assertRaises(HTTPError) as err:
            self.upload(raw)
        self.assertEqual(err.exception.code,422)
        error=json.loads(err.exception.read())
        self.assertFalse({"id","model","revision"}&set(error))
        self.assertIn(anchor,error["error"].lower())
        self.assertEqual(before,{p.name for p in self.store.iterdir()})

    def test_explicit_ifc_intake_failure_creates_no_project(self):
        if ifcopenshell is None:
            self.refuses(b"ISO-10303-21;\nEND-ISO-10303-21;","ifcopenshell")
        else:
            self.refuses(b"ISO-10303-21;\n","step")
            self.refuses(make_source("multi_storey"),"storey")
            self.refuses(make_source("wrong_host"),"declared wall")
        self.assertFalse(list(self.store.iterdir()))

    @unittest.skipIf(ifcopenshell is None,"Optional IfcOpenShell dependency is not installed")
    def test_nested_metre_ifc_normalizes_then_roundtrips_to_exact_step(self):
        result=self.upload(make_source())
        self.assertEqual(result["source"]["kind"],"ifc")
        original=result["source"]["ifc"]
        self.assertEqual(original["schema"],"IFC4")
        self.assertEqual(original["source_length_unit"],"m")
        self.assertEqual(original["mm_per_source_unit"],1000)
        self.assertEqual(set(original["opening_global_ids"]),{"D03","W04"})
        for actual,expected in zip(original["source_wcs_southwest_ffl_mm"],ORIGIN):
            self.assertAlmostEqual(actual,expected,places=6)
        at="/api/projects/"+result["id"]
        self.verify_step(self.req(at+"/export/step"))
        restored=self.upload(self.req(at+"/export/ifc"))
        self.assertEqual(restored["source"]["ifc"]["source_length_unit"],"mm")
        for p in restored["source"]["ifc"]["source_wcs_southwest_ffl_mm"]:
            self.assertAlmostEqual(p,0,places=6)
        for p in (result,restored):
            model=p["model"]
            for key,expected in zip(("length","depth","thickness","height","slab"),(L,D,T,H,S)):
                self.assertAlmostEqual(model[key],expected,places=6)
            openings={o["id"]:o for o in model["openings"]}
            self.assertEqual(set(openings),{"D03","W04"})
            for expected in (EXPECTED_DOOR,EXPECTED_WINDOW):
                actual=openings[expected["id"]]
                self.assertEqual(actual["wall"],expected["wall"])
                for field in ("center","width","height","base"):
                    self.assertAlmostEqual(actual[field],expected[field],places=6)
        self.verify_step(self.req("/api/projects/"+restored["id"]+"/export/step"))
        self.assertEqual(len(list(self.store.iterdir())),2)

    @unittest.skipIf(ifcopenshell is None,"Optional IfcOpenShell dependency is not installed")
    def test_rectangular_opening_tags_survive_bim_display_renaming(self):
        source=self.upload(make_source(),lock_exterior=True)
        self.assertEqual(source["revision"],1)
        self.assertTrue(source["policy"]["exterior_locked"])
        at="/api/projects/"+source["id"]
        raw=self.req(at+"/export/ifc?revision=1")
        original={p:p.read_bytes() for p in (self.store/source["id"]).rglob("*") if p.is_file()}
        f=ifcopenshell.file.from_string(raw.decode("utf-8"))
        expected={"D03":"South wall","W04":"East wall"}
        voids=f.by_type("IfcRelVoidsElement")
        self.assertEqual(len(voids),2)
        self.assertEqual({x.RelatedOpeningElement.Name:x.RelatingBuildingElement.Name for x in voids},expected)
        for rel in voids:
            item=rel.RelatedOpeningElement
            item.Name=f"Architectural opening {item.Name[1:]} - {rel.RelatingBuildingElement.Name}"
        reopened=self.upload(f.to_string().encode("utf-8"),lock_exterior=True)
        self.assertNotEqual(reopened["id"],source["id"])
        self.assertEqual(reopened["revision"],1)
        self.assertTrue(reopened["policy"]["exterior_locked"])
        self.assertEqual({x.RelatedOpeningElement.Tag:x.RelatingBuildingElement.Name for x in voids},expected)
        self.assertEqual(reopened["source"]["ifc"]["opening_global_ids"],
                         {x.RelatedOpeningElement.Tag:x.RelatedOpeningElement.GlobalId for x in voids})
        self.assertEqual(len(reopened["model"]["openings"]),len(source["model"]["openings"]))
        for expected_opening,actual in zip(source["model"]["openings"],reopened["model"]["openings"]):
            self.assertEqual((actual["id"],actual["wall"]),(expected_opening["id"],expected_opening["wall"]))
            for field in ("center","width","height","base"):
                self.assertAlmostEqual(actual[field],expected_opening[field],places=6)
        self.verify_step(self.req("/api/projects/"+reopened["id"]+"/export/step?revision=1"))
        # A real disagreement between native Tag and a structured Name still
        # fails closed instead of selecting a different cut or creating a project.
        voids[0].RelatedOpeningElement.Name="W999"
        self.refuses(f.to_string().encode("utf-8"),"unambiguous mark")
        self.assertTrue(original)
        self.assertEqual({p:p.read_bytes() for p in (self.store/source["id"]).rglob("*") if p.is_file()},original)

    def verify_step(self,raw):
        reopened=read_step(raw,self.folder)
        self.assertEqual(len(reopened),5)
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in reopened))
        dims=[bounds(b) for b in reopened]
        corners=[min(b[i] for b in dims) if i<3 else max(b[i] for b in dims) for i in range(6)]
        for actual,expected in zip(corners,[0,0,-S,L,D,H]):
            self.assertAlmostEqual(actual,expected,delta=.01)
        truth=ground_truth()
        left=sum(map(volume,reopened))
        right=sum(map(volume,truth))
        shared=sum(common_volume(a,b) for a in reopened for b in truth)
        self.assertAlmostEqual(left,shared,delta=1)
        self.assertAlmostEqual(right,shared,delta=1)
