"""Black-box IFC handoff tests on an independent, original workshop drawing."""
import io
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.BRepTools import BRepTools
from OCP.Bnd import Bnd_Box
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS_Shape
from OCP.gp import gp_Pnt

try:
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.validate
    from ifcopenshell import ifcopenshell_wrapper
except ModuleNotFoundError as err:
    if err.name != "ifcopenshell":
        raise
    ifcopenshell=None

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"archi"))
from app import Handler,Server
from sample_drawing import sample

L,D,T,H,S=6400,4400,180,2900,160
LENGTH_EPS=.01
VOL_EPS=1.


def source_shapes(center):
    """Exact independent analytic ground truth, not written/read via app CAD."""
    south=box(T,0,0,L-T,T,H)
    north=box(T,D-T,0,L-T,D,H)
    west=box(0,0,0,T,D,H)
    east=box(L-T,0,0,L,D,H)
    slab=box(0,0,-S,L,D,0)
    door_box=(center-425,0,0,center+425,T,2050)
    window_box=(L-T,1575,910,L,2825,1960)
    door=box(*door_box)
    window=box(*window_box)
    fixtures=[cut(south,door),north,west,cut(east,window),slab]
    return fixtures,{"south":(door_box,door),"east":(window_box,window)}


def box(x0,y0,z0,x1,y1,z1):
    return BRepPrimAPI_MakeBox(gp_Pnt(x0,y0,z0),gp_Pnt(x1,y1,z1)).Shape()


def cut(s,v):
    op=BRepAlgoAPI_Cut(s,v)
    if not op.IsDone():
        raise AssertionError("Could not make independent truth cut.")
    return op.Shape()


def volume(s):
    props=GProp_GProps()
    BRepGProp.VolumeProperties_s(s,props,True)
    return props.Mass()


def bounds(s):
    b=Bnd_Box()
    BRepBndLib.AddOptimal_s(s,b,False,False)
    return b.Get()


def common_volume(a,b):
    aa,bb=bounds(a),bounds(b)
    if any(min(aa[i+3],bb[i+3])<=max(aa[i],bb[i])+1e-6 for i in range(3)):
        return 0.
    op=BRepAlgoAPI_Common(a,b)
    if not op.IsDone():
        raise AssertionError("Could not compare reopened IFC solid with ground truth.")
    return volume(op.Shape())


def settings(*, voids=True, millimetres=True):
    s=ifcopenshell.geom.settings()
    s.set("use-world-coords",True)
    s.set("convert-back-units",millimetres)
    s.set("disable-opening-subtractions",not voids)
    s.set("iterator-output",ifcopenshell_wrapper.SERIALIZED)
    return s


def read_brep(entity, config):
    product=ifcopenshell.geom.create_shape(config,entity)
    raw=product.geometry.brep_data
    reader=TopoDS_Shape()
    BRepTools.Read_s(reader,io.BytesIO(raw.encode("ascii") if isinstance(raw,str) else raw),BRep_Builder())
    if reader.IsNull():
        raise AssertionError("IfcOpenShell did not return serialized BRep geometry.")
    exp=TopExp_Explorer(reader,TopAbs_SOLID)
    result=[]
    while exp.More():
        result.append(exp.Current())
        exp.Next()
    if len(result)!=1 or not BRepCheck_Analyzer(result[0],True).IsValid():
        raise AssertionError("Reopened IFC should contain one valid solid per product.")
    return result[0]


class IfcWorkflow(unittest.TestCase):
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

    def request(self, path, raw=None, content_type="application/json"):
        if isinstance(raw,dict):
            raw=json.dumps(raw).encode()
        with urlopen(Request(self.origin+path,raw,{"Content-Type":content_type}),timeout=40) as response:
            payload=response.read()
            if response.headers.get_content_type()=="application/json":
                payload=json.loads(payload)
            return payload,response.headers

    def upload(self):
        boundary="archi-ifc-independent-workshop"
        form=(f'--{boundary}\r\nContent-Disposition: form-data; name="pdf"; filename="workshop.pdf"\r\n'
              'Content-Type: application/pdf\r\n\r\n').encode()+sample()+f"\r\n--{boundary}--\r\n".encode()
        project,_=self.request("/api/projects",form,f"multipart/form-data; boundary={boundary}")
        return project,"/api/projects/"+project["id"]

    def test_ifc_capability_and_scope_behavior(self):
        project,route=self.upload()
        expected=ifcopenshell is not None
        self.assertEqual("ifc" in project["export_formats"],expected)
        with self.assertRaises(HTTPError) as err:
            self.request(route+"/export/ifc?layers=south")
        self.assertEqual(err.exception.code,422)
        self.assertEqual(len(list(self.store.iterdir())),1)
        self.assertEqual(self.request(route)[0]["revision"],1)
        if not expected:
            with self.assertRaises(HTTPError) as err:
                self.request(route+"/export/ifc")
            self.assertEqual(err.exception.code,422)

    @unittest.skipIf(ifcopenshell is None,"Optional IfcOpenShell dependency is not installed")
    def test_native_bim_handoff_reopens_current_and_historical_geometry(self):
        project,route=self.upload()
        self.assertIn("ifc",project["export_formats"])
        edited,_=self.request(route+"/edit",{"opening":"D01","delta_mm":300,"revision":1})
        self.assertEqual(edited["revision"],2)
        roles_by_revision=[]
        for revision,door_center in ((1,1750),(2,2050)):
            payload,headers=self.request(route+f"/export/ifc?revision={revision}")
            self.assertEqual(headers["Content-Disposition"],f'attachment; filename="archi-r{revision}.ifc"')
            p=self.folder/f"revision-{revision}.ifc"
            p.write_bytes(payload)
            roles_by_revision.append(self.check_ifc(p,door_center))
        self.assertEqual(roles_by_revision[0],roles_by_revision[1],
                         "Stable identities should survive a revision without duplicating products.")
        _,headers=self.request(route+"/export/ifc")
        self.assertEqual(headers["Content-Disposition"],'attachment; filename="archi-r2.ifc"')
        self.assertEqual(len(list(self.store.iterdir())),1)
        self.assertEqual(self.request(route)[0]["revision"],2)

    def check_ifc(self,path,center):
        f=ifcopenshell.open(str(path))
        self.assertEqual(f.schema,"IFC4")
        log=ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(f,log)
        self.assertEqual([m.get("message") for m in log.statements if m.get("level")=="error"],[])
        project,=f.by_type("IfcProject")
        site,=f.by_type("IfcSite")
        building,=f.by_type("IfcBuilding")
        storey,=f.by_type("IfcBuildingStorey")
        actual_tree=[(r.RelatingObject.id(),e.id()) for r in f.by_type("IfcRelAggregates") for e in r.RelatedObjects]
        self.assertCountEqual(actual_tree,[(project.id(),site.id()),(site.id(),building.id()),(building.id(),storey.id())])
        units=[x for x in project.UnitsInContext.Units if x.UnitType=="LENGTHUNIT"]
        self.assertEqual(len(units),1)
        self.assertEqual((units[0].is_a(),units[0].Prefix,units[0].Name),("IfcSIUnit","MILLI","METRE"))
        walls=f.by_type("IfcWall")
        slab,=f.by_type("IfcSlab")
        openings=f.by_type("IfcOpeningElement")
        self.assertEqual(len(walls),4)
        self.assertEqual(len(openings),2)
        relations=f.by_type("IfcRelContainedInSpatialStructure")
        self.assertTrue(all(r.RelatingStructure.id()==storey.id() for r in relations))
        self.assertCountEqual([e.id() for r in relations for e in r.RelatedElements],[e.id() for e in [*walls,slab]])
        self.assertEqual(len(f.by_type("IfcElement")),7)
        self.assertFalse(f.by_type("IfcRelFillsElement"))

        wc=settings()
        physical={w.id():read_brep(w,wc) for w in walls}
        slab_brep=read_brep(slab,wc)
        all_solids=[*physical.values(),slab_brep]
        for actual,expected in zip(bounds(slab_brep),(0,0,-S,L,D,0)):
            self.assertAlmostEqual(actual,expected,delta=LENGTH_EPS)
        for metre,millimetre in zip(bounds(read_brep(slab,settings(millimetres=False))),bounds(slab_brep)):
            self.assertAlmostEqual(metre*1000,millimetre,delta=LENGTH_EPS)
        theory,hosted=source_shapes(center)
        actual_volume=sum(map(volume,all_solids))
        expected_volume=(L*D-(L-2*T)*(D-2*T))*H+L*D*S-T*(850*2050+1250*1050)
        cross_volume=sum(common_volume(a,b) for a in all_solids for b in theory)
        self.assertAlmostEqual(actual_volume,expected_volume,delta=VOL_EPS)
        self.assertAlmostEqual(cross_volume,expected_volume,delta=VOL_EPS)
        self.assertAlmostEqual(sum(common_volume(a,b) for i,a in enumerate(all_solids) for b in all_solids[i+1:]),0,delta=VOL_EPS)

        classified={}
        stable_ids={"project":project.GlobalId,"site":site.GlobalId,"building":building.GlobalId,
                    "storey":storey.GlobalId,"slab":slab.GlobalId}
        for w in walls:
            x0,y0,_,x1,y1,_=bounds(physical[w.id()])
            pair={"south":((y0,y1),(0,T)),"north":((y0,y1),(D-T,D)),
                  "east":((x0,x1),(L-T,L)),"west":((x0,x1),(0,T))}
            sides=[side for side,(actual,expected) in pair.items() if all(
                abs(a-b)<LENGTH_EPS for a,b in zip(actual,expected))]
            side,=sides
            classified[w.id()]=side
            stable_ids[side+"-wall"]=w.GlobalId
        self.assertEqual(set(classified.values()),{"south","north","east","west"})

        relations=f.by_type("IfcRelVoidsElement")
        self.assertCountEqual([r.RelatedOpeningElement.id() for r in relations],[o.id() for o in openings])
        self.assertCountEqual([classified[r.RelatingBuildingElement.id()] for r in relations],list(hosted))
        for relation in relations:
            opening=relation.RelatedOpeningElement
            wall=relation.RelatingBuildingElement
            side=classified[wall.id()]
            expected_bbox,void=hosted[side]
            stand_alone=read_brep(opening,wc)
            indices=(0,2,3,5) if side=="south" else (1,2,4,5)
            b=bounds(stand_alone)
            for i in indices:
                self.assertAlmostEqual(b[i],expected_bbox[i],delta=LENGTH_EPS)
            self.assertAlmostEqual(common_volume(stand_alone,void),volume(void),delta=VOL_EPS)
            self.assertAlmostEqual(sum(common_volume(s,void) for s in all_solids),0,delta=VOL_EPS)
            uncut=read_brep(wall,settings(voids=False))
            self.assertAlmostEqual(volume(uncut)-volume(physical[wall.id()]),volume(void),delta=VOL_EPS)
            stable_ids[side+"-opening"]=opening.GlobalId
        return stable_ids
