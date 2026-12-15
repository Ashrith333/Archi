"""Independent native IFC4 authoring, import, signed edit and geometric readback."""

import hashlib
import json
import unittest
from urllib.error import HTTPError

from OCP.BRepCheck import BRepCheck_Analyzer

from test_dxf import read_step
import test_ifc as q
import test_ifc_import as shell

X = dict(id="P47", axis="x", start=750, end=4200, centerline=2300,
         thickness=130, height=2640, doorway=dict(id="D47", center=2300, width=880, height=2110))
# The doorway, not the longest side, determines the axis of this short wall.
Y = dict(id="P79", axis="y", start=1140, end=2540, centerline=3360,
         thickness=1450, height=2590, doorway=dict(id="D79", center=1890, width=820, height=2085))

def boxes(part, shift=0):
    a,b,c,t,h=(part[k] for k in ("start","end","centerline","thickness","height"))
    dl,dh=part["doorway"]["center"]+shift-part["doorway"]["width"]/2,part["doorway"]["height"]
    dr=dl+part["doorway"]["width"]
    lo,hi=c-t/2,c+t/2
    if part["axis"]=="x":
        return (a,lo,0,b,hi,h),(dl,lo,0,dr,hi,dh)
    return (lo,a,0,hi,b,h),(lo,dl,0,hi,dr,dh)

def make_partition_source(mode=None, *, short_axis=False, extra_parts=()):
    """Construct IFC4 entities directly in metre units and nested placements."""
    f=q.ifcopenshell.file.from_string(shell.make_source().decode("utf-8"))
    e=f.create_entity
    part=Y if short_axis else X
    def root(kind, name=None, **attr):
        return e(kind,GlobalId=q.ifcopenshell.guid.new(),Name=name,**attr)
    def point(*coords):
        return e("IfcCartesianPoint",Coordinates=tuple(map(float,coords)))
    def axis(x,y,z):
        return e("IfcAxis2Placement3D",Location=point(x,y,z))
    def place(parent,x,y,z):
        return e("IfcLocalPlacement",PlacementRelTo=parent,RelativePlacement=axis(x,y,z))
    context,=f.by_type("IfcGeometricRepresentationContext")
    level,=f.by_type("IfcBuildingStorey")
    containment,=f.by_type("IfcRelContainedInSpatialStructure")
    def body(dx,dy,dz):
        a,b,c=(v/1000 for v in (dx,dy,dz))
        profile=e("IfcRectangleProfileDef",ProfileType="AREA",XDim=a,YDim=b,
                  Position=e("IfcAxis2Placement2D",Location=point(a/2,b/2)))
        solid=e("IfcExtrudedAreaSolid",SweptArea=profile,Position=axis(0,0,0),
                ExtrudedDirection=e("IfcDirection",DirectionRatios=(0.,0.,1.)),Depth=c)
        rep=e("IfcShapeRepresentation",ContextOfItems=context,RepresentationIdentifier="Body",
              RepresentationType="SweptSolid",Items=[solid])
        return e("IfcProductDefinitionShape",Representations=[rep])
    for part in (part,*extra_parts):
        mark,door=part["id"],part["doorway"]["id"]
        gross,gap=boxes(part)
        gross=list(gross); gap=list(gap)
        if mode=="spanning":
            gross[0],gross[3]=shell.T,shell.L-shell.T
        if mode=="padded":
            gap[1]-=1;gap[4]+=1
        if mode=="short_depth":
            gap[1]+=1;gap[4]-=1
        if mode=="raised":
            gap[2]+=20
        if mode=="no_jamb":
            gap[0]=gross[0]
        x,y,z,Xe,Ye,Ze=gross
        host=root("IfcWall","Fabricated Screen",Tag=None if mode=="no_tag" else mark,
                  PredefinedType="STANDARD" if mode=="no_partition_type" else "PARTITIONING",
                  ObjectPlacement=place(level.ObjectPlacement,(1200+x)/1000,(200+y)/1000,z/1000),
                  Representation=body(Xe-x,Ye-y,Ze-z))
        if mode!="not_contained":
            containment.RelatedElements=[*containment.RelatedElements,host]
        values=[]
        for name,flag in [("IsExternal",mode=="external"),("LoadBearing",mode=="bearing")]:
            if (name,mode)==("LoadBearing","missing_property"):
                continue
            values.append(e("IfcPropertySingleValue",Name=name,NominalValue=e("IfcBoolean",flag)))
        wall_common=root("IfcPropertySet","Pset_WallCommon",HasProperties=values)
        root("IfcRelDefinesByProperties",RelatedObjects=[host],RelatingPropertyDefinition=wall_common)
        u,v,w,U,V,W=gap
        cut=root("IfcOpeningElement","Threshold-free aperture",Tag="D03" if mode=="duplicate_door" else door,
                 PredefinedType="OPENING",ObjectPlacement=place(host.ObjectPlacement,(u-x)/1000,(v-y)/1000,(w-z)/1000),
                 Representation=body(U-u,V-v,W-w))
        if mode!="missing_relation":
            north=next(wall for wall in f.by_type("IfcWall") if wall.Name=="Segment 4")
            root("IfcRelVoidsElement",RelatingBuildingElement=north if mode=="wrong_host" else host,
                 RelatedOpeningElement=cut)
    return f.to_string().encode("utf-8")


@unittest.skipIf(q.ifcopenshell is None,"Optional IfcOpenShell is unavailable")
class IfcPartitionImport(unittest.TestCase):
    setUp=shell.IfcImportWorkflow.setUp
    req=shell.IfcImportWorkflow.req
    upload=shell.IfcImportWorkflow.upload

    def json_call(self, at, packet):
        return self.req(at,json.dumps(packet).encode())

    def snapshot(self):
        return {str(p.relative_to(self.store)):hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.store.rglob("*") if p.is_file()}

    def same(self,a,b):
        shared=q.common_volume(a,b)
        self.assertAlmostEqual(shared,q.volume(a),delta=1)
        self.assertAlmostEqual(shared,q.volume(b),delta=1)

    def equal_graph(self,actual,expected):
        if isinstance(expected,dict):
            self.assertIsInstance(actual,dict)
            self.assertEqual(set(actual),set(expected))
            for key,want in expected.items():
                self.equal_graph(actual[key],want)
        elif isinstance(expected,list):
            self.assertIsInstance(actual,list)
            self.assertEqual(len(actual),len(expected))
            for got,want in zip(actual,expected):
                self.equal_graph(got,want)
        elif type(expected) in (int,float):
            self.assertAlmostEqual(actual,expected,places=6)
        else:
            self.assertEqual(actual,expected)

    def verify_step(self,raw,part,shift=0):
        shapes=read_step(raw,self.folder)
        self.assertEqual(len(shapes),6)
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() and q.volume(s)>0 for s in shapes))
        gross,gap=boxes(part,shift)
        host=[s for s in shapes if all(abs(a-b)<.001 for a,b in zip(q.bounds(s),gross))]
        self.assertEqual(len(host),1)
        self.same(host[0],q.cut(q.box(*gross),q.box(*gap)))
        self.assertAlmostEqual(q.volume(host[0]),q.volume(q.box(*gross))-q.volume(q.box(*gap)),delta=1)
        outside=[s for s in shapes if s is not host[0]]
        truth=shell.ground_truth()
        self.assertAlmostEqual(sum(q.volume(s) for s in outside),sum(q.volume(s) for s in truth),delta=1)
        for s in outside:
            self.assertAlmostEqual(sum(q.common_volume(s,t) for t in truth),q.volume(s),delta=1)
        return host[0],outside

    def verify_ifc(self,raw,part,shift=0):
        f=q.ifcopenshell.file.from_string(raw.decode("utf-8"))
        self.assertEqual(f.schema,"IFC4")
        project,=f.by_type("IfcProject")
        units,=[e for e in project.UnitsInContext.Units if e.UnitType=="LENGTHUNIT"]
        self.assertEqual((units.Name,units.Prefix),("METRE","MILLI"))
        walls=f.by_type("IfcWall"); self.assertEqual(len(walls),5)
        host,=[w for w in walls if w.Tag==part["id"]]
        self.assertEqual(host.PredefinedType,"PARTITIONING")
        pset,=[r.RelatingPropertyDefinition for r in host.IsDefinedBy
               if r.RelatingPropertyDefinition.Name=="Pset_WallCommon"]
        props={p.Name:p.NominalValue.wrappedValue for p in pset.HasProperties}
        self.assertIs(props["IsExternal"],False); self.assertIs(props["LoadBearing"],False)
        rel,=[r for r in f.by_type("IfcRelVoidsElement")
              if r.RelatedOpeningElement.Tag==part["doorway"]["id"]]
        self.assertEqual(rel.RelatingBuildingElement.id(),host.id())
        void=rel.RelatedOpeningElement
        self.assertFalse(void.HasFillings)
        self.assertEqual(len(f.by_type("IfcRelVoidsElement")),3)
        self.assertEqual(len(f.by_type("IfcRelContainedInSpatialStructure")),1)
        self.assertIn(host,f.by_type("IfcRelContainedInSpatialStructure")[0].RelatedElements)
        gross,gap=boxes(part,shift)
        self.same(q.read_brep(host,q.settings(voids=False)),q.box(*gross))
        self.same(q.read_brep(void,q.settings()),q.box(*gap))
        self.same(q.read_brep(host,q.settings()),q.cut(q.box(*gross),q.box(*gap)))
        ids={(e.is_a(),e.Name,e.GlobalId) for e in f.by_type("IfcRoot")}
        self.assertEqual(len(ids),len({e.GlobalId for e in f.by_type("IfcRoot")}))
        return ids,(host.GlobalId,void.GlobalId)

    def reject(self,fn,status=(422,)):
        before=self.snapshot()
        listing=self.req("/api/projects")
        with self.assertRaises(HTTPError) as failure:
            fn()
        self.assertIn(failure.exception.code,status)
        err=json.loads(failure.exception.read())
        self.assertIn("error",err)
        self.assertNotIn("model",err)
        self.assertEqual(before,self.snapshot())
        self.assertEqual(listing,self.req("/api/projects"))
        return err

    def check_imported(self,item,part,raw,old_ids=None):
        self.assertEqual(item["revision"],1)
        self.assertIs(item["policy"]["exterior_locked"],True)
        self.assertEqual(item["source"]["kind"],"ifc")
        self.assertEqual(item["source"]["sha256"],hashlib.sha256(raw).hexdigest())
        info=item["source"]["ifc"]
        self.assertEqual(info["schema"],"IFC4")
        unit,scale,origin=("m",1000,shell.ORIGIN) if old_ids is None else ("mm",1,[0,0,0])
        self.assertEqual((info["source_length_unit"],info["mm_per_source_unit"]),(unit,scale))
        self.equal_graph(info["source_wcs_southwest_ffl_mm"],origin)
        self.assertEqual(set(info["opening_global_ids"]),{"D03","W04"})
        f=q.ifcopenshell.file.from_string(raw.decode("utf-8"))
        old_host,=[w for w in f.by_type("IfcWall") if w.Tag==part["id"]]
        old_door,=[d for d in f.by_type("IfcOpeningElement") if d.Tag==part["doorway"]["id"]]
        incoming=(old_host.GlobalId,old_door.GlobalId)
        if old_ids is not None:
            self.assertEqual(incoming,old_ids)
        self.assertEqual(info["partition_global_ids"],{part["id"]:incoming[0]})
        self.assertEqual(info["partition_opening_global_ids"],{part["doorway"]["id"]:incoming[1]})
        m=item["model"]
        dims=(m["length"],m["depth"],m["thickness"],m["height"],m["slab"])
        for actual,want in zip(dims,(shell.L,shell.D,shell.T,shell.H,shell.S)):
            self.assertAlmostEqual(actual,want,places=6)
        self.equal_graph(m["partitions"],[part])
        self.equal_graph(m["openings"],[shell.EXPECTED_DOOR,shell.EXPECTED_WINDOW])
        return incoming

    def test_import_move_and_normalized_reimport_preserve_hosted_native_geometry(self):
        original=make_partition_source()
        project=self.upload(original)
        incoming=self.check_imported(project,X,original)
        at="/api/projects/"+project["id"]
        get=lambda fmt,rev:self.req(at+f"/export/{fmt}?revision={rev}")
        step1=get("step",1); ifc1=get("ifc",1)
        old,other_old=self.verify_step(step1,X)
        self.assertAlmostEqual(q.volume(old),942656000,delta=1)
        roots1,new_ids=self.verify_ifc(ifc1,X)
        self.assertTrue(set(incoming).isdisjoint(new_ids))
        chat=at+"/chat"
        self.reject(lambda:self.json_call(chat+"/propose",{"revision":1,"instruction":"Move D03 125 mm east"}))
        body={"revision":1,"instruction":"Move doorway D47 125 mm east"}
        empty=self.snapshot()
        proposal=self.json_call(chat+"/propose",body)
        self.assertEqual(self.snapshot(),empty)
        self.assertFalse(proposal["committed"])
        self.assertEqual(proposal["operation"]["type"],"partition_doorway_move")
        self.assertAlmostEqual(proposal["operation"]["to_mm"],2425,places=6)
        packet={**body,"proposal_token":proposal["proposal_token"]}
        self.reject(lambda:self.json_call(chat+"/apply",{**packet,"instruction":"Move doorway D47 126 mm east"}))
        current=self.json_call(chat+"/apply",packet)
        self.assertEqual((current["id"],current["revision"],current["source"]),(project["id"],2,project["source"]))
        self.assertIs(current["policy"]["exterior_locked"],True)
        self.reject(lambda:self.json_call(chat+"/apply",packet),(409,))
        current_ifc=get("ifc",2)
        latest,left_others=self.verify_step(get("step",2),X,125)
        roots2,current_ids=self.verify_ifc(current_ifc,X,125)
        self.assertEqual((roots1,new_ids),(roots2,current_ids))
        shared=q.common_volume(old,latest)
        for shape in (old,latest):
            self.assertAlmostEqual(q.volume(shape)-shared,34287500,delta=1)
        for before in other_old:
            candidate=[s for s in left_others if all(abs(a-b)<.001 for a,b in zip(q.bounds(s),q.bounds(before)))]
            self.assertEqual(len(candidate),1)
            self.same(before,candidate[0])
        diff=self.req(at+"/compare?from_revision=1&to_revision=2")
        changed=[x for x in diff["layers"] if x["added_mm3"] or x["removed_mm3"]]
        self.assertEqual([x["layer"] for x in changed],["partition_p47"])
        for key in ("added_mm3","removed_mm3"):
            self.assertAlmostEqual(changed[0][key],34287500,delta=1)
        self.assertEqual(get("step",1),step1)
        # IFC is reserialized on download; its DATA section is stable, not a header timestamp.
        self.assertEqual(get("ifc",1).split(b"DATA;\n",1)[1],ifc1.split(b"DATA;\n",1)[1])
        moved={**X,"doorway":{**X["doorway"],"center":2425}}
        roundtrip=self.upload(current_ifc)
        self.check_imported(roundtrip,moved,current_ifc,current_ids)
        self.assertNotEqual(roundtrip["id"],project["id"])
        clone_at="/api/projects/"+roundtrip["id"]
        imported,_=self.verify_step(self.req(clone_at+"/export/step?revision=1"),moved)
        self.same(latest,imported)
        _,clone_ids=self.verify_ifc(self.req(clone_at+"/export/ifc?revision=1"),moved)
        self.assertTrue(set(current_ids).isdisjoint(clone_ids))
        self.assertEqual(self.req(at)["revision"],2)
        self.assertEqual(get("step",1),step1)

    def test_short_span_is_the_door_axis_and_invalid_variants_leave_store_unchanged(self):
        raw=make_partition_source(short_axis=True)
        project=self.upload(raw)
        self.check_imported(project,Y,raw)
        at="/api/projects/"+project["id"]
        step=self.req(at+"/export/step?revision=1")
        self.verify_step(step,Y)
        self.verify_ifc(self.req(at+"/export/ifc?revision=1"),Y)
        for mode in ("wrong_host","padded","short_depth","spanning","raised","no_jamb",
                     "missing_property","no_tag","no_partition_type","missing_relation",
                     "not_contained","external","bearing","duplicate_door"):
            with self.subTest(mode=mode):
                self.reject(lambda:self.upload(make_partition_source(mode)))
        self.assertEqual(self.req(at+"/export/step?revision=1"),step)
