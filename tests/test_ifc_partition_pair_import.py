"""Exact public IFC exchange for two independent native walls, with fail-closed near misses."""
from copy import deepcopy
from hashlib import sha256
import unittest

from OCP.BRepCheck import BRepCheck_Analyzer

from test_dxf import read_step
import test_ifc as q
import test_ifc_partition_import as one
import test_ifc_partitions as author


P47={**author.X,"id":"P47","doorway":{**author.X["doorway"],"id":"D47"}}
P79={**author.Y,"id":"P79","doorway":{**author.Y["doorway"],"id":"D79"}}
PAIRS={"D47":"P47","D79":"P79"}
METER_P79=dict(id="P79",axis="y",start=2850,end=4180,centerline=5300,thickness=124,
               height=2450,doorway=dict(id="D79",center=3480,width=800,height=2000))
THIRD={**author.N,"doorway":dict(id="D93",center=7100,width=720,height=1920)}


@unittest.skipIf(q.ifcopenshell is None,"Optional IfcOpenShell is unavailable")
class IfcPartitionPairImport(unittest.TestCase):
    setUp=one.IfcPartitionImport.setUp
    req=one.IfcPartitionImport.req
    upload=one.IfcPartitionImport.upload
    reject=one.IfcPartitionImport.reject
    snapshot=one.IfcPartitionImport.snapshot
    same=one.IfcPartitionImport.same
    equal_graph=one.IfcPartitionImport.equal_graph
    json_call=one.IfcPartitionImport.json_call

    def make_source(self):
        row=self.json_call("/api/projects/from-brief",{"brief":author.BRIEF})
        route="/api/projects/"+row["id"]
        # Deliberately add in reverse mark order; import should normalize it.
        for i,p in enumerate((P79,P47),1):
            row=self.json_call(route+"/partitions",{"revision":i,"partition":p})
        source=self.req(route+"/export/ifc?revision=3")
        return route,source

    @staticmethod
    def readback(raw):
        f=q.ifcopenshell.file.from_string(raw.decode("utf-8"))
        walls={w.Tag:w for w in f.by_type("IfcWall") if w.PredefinedType=="PARTITIONING"}
        rels={r.RelatedOpeningElement.Tag:r for r in f.by_type("IfcRelVoidsElement")
              if r.RelatingBuildingElement.PredefinedType=="PARTITIONING"}
        return f,walls,rels

    def imported(self,row,raw,parts):
        self.assertEqual((row["revision"],row["source"]["kind"]),(1,"ifc"))
        self.assertIs(row["policy"]["exterior_locked"],True)
        self.assertEqual(row["source"]["sha256"],sha256(raw).hexdigest())
        self.equal_graph(row["model"]["partitions"],parts)
        f,walls,rels=self.readback(raw)
        self.assertEqual({d:r.RelatingBuildingElement.Tag for d,r in rels.items()},PAIRS)
        saved=row["source"]["ifc"]
        self.assertEqual(saved["partition_global_ids"],{p:w.GlobalId for p,w in walls.items()})
        self.assertEqual(saved["partition_opening_global_ids"],{d:r.RelatedOpeningElement.GlobalId for d,r in rels.items()})
        self.assertEqual(set(saved["opening_global_ids"]),{"D14","W25"})
        ids=[e.GlobalId for e in f.by_type("IfcRoot")]
        self.assertEqual(len(ids),len(set(ids)))

    def verify_exchange_geometry(self,at,rev,specs):
        raw=self.req(at+f"/export/ifc?revision={rev}")
        f,walls,rels=self.readback(raw)
        self.assertEqual({d:r.RelatingBuildingElement.Tag for d,r in rels.items()},PAIRS)
        self.assertFalse(f.by_type("IfcRelFillsElement"))
        shapes=read_step(self.req(at+f"/export/step?revision={rev}"),self.folder)
        self.assertEqual(len(shapes),7)
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() and q.volume(s)>0 for s in shapes))
        for spec in specs:
            host=walls[spec["id"]]
            opening=rels[spec["doorway"]["id"]].RelatedOpeningElement
            gross,gap=one.boxes(spec)
            expected=q.cut(q.box(*gross),q.box(*gap))
            match=[s for s in shapes if all(abs(a-b)<.001 for a,b in zip(q.bounds(s),gross))]
            self.assertEqual(len(match),1)
            self.same(match[0],expected)
            self.same(q.read_brep(host,q.settings()),expected)
            self.same(q.read_brep(opening,q.settings()),q.box(*gap))
        root_ids={(x.is_a(),x.Name,x.GlobalId) for x in f.by_type("IfcRoot")}
        return raw,root_ids

    def test_independent_metre_fixture_preserves_both_source_guids_and_unit_provenance(self):
        raw=one.make_partition_source(extra_parts=(METER_P79,))
        row=self.upload(raw)
        f,walls,rels=self.readback(raw)
        self.assertEqual({d:r.RelatingBuildingElement.Tag for d,r in rels.items()},PAIRS)
        info=row["source"]["ifc"]
        self.assertEqual((info["source_length_unit"],info["mm_per_source_unit"]),("m",1000))
        self.equal_graph(info["source_wcs_southwest_ffl_mm"],one.shell.ORIGIN)
        self.assertEqual(info["partition_global_ids"],{p:w.GlobalId for p,w in walls.items()})
        self.assertEqual(info["partition_opening_global_ids"],{d:r.RelatedOpeningElement.GlobalId for d,r in rels.items()})
        self.assertEqual(set(info["opening_global_ids"]),{"D03","W04"})
        self.assertIs(row["policy"]["exterior_locked"],True)
        self.assertEqual(row["source"]["sha256"],sha256(raw).hexdigest())
        self.equal_graph(row["model"]["partitions"],[one.X,METER_P79])
        out,_=self.verify_exchange_geometry("/api/projects/"+row["id"],1,[one.X,METER_P79])
        again=self.upload(out)
        self.equal_graph(again["model"]["partitions"],[one.X,METER_P79])
        self.assertIs(again["policy"]["exterior_locked"],True)

    def test_two_freestanding_doors_keep_exact_identity_and_geometry_through_edit_and_reimport(self):
        producer,raw=self.make_source()
        source_before=self.snapshot()
        row=self.upload(raw)
        self.imported(row,raw,[P47,P79])
        at="/api/projects/"+row["id"]
        stable=self.snapshot()
        self.assertEqual({k:stable[k] for k in source_before},source_before)
        step=self.req(at+"/export/step?revision=1")
        before_ifc,before_ids=self.verify_exchange_geometry(at,1,[P47,P79])
        self.reject(lambda:self.json_call(at+"/chat/propose",{"revision":1,"instruction":"Move D14 125 mm east"}))
        edit={"revision":1,"instruction":"Move doorway D47 125 mm east"}
        draft=self.json_call(at+"/chat/propose",edit)
        self.assertEqual(self.snapshot(),stable)
        packet={**edit,"proposal_token":draft["proposal_token"]}
        newer=self.json_call(at+"/chat/apply",packet)
        self.assertEqual((newer["id"],newer["revision"],newer["source"]),(row["id"],2,row["source"]))
        self.assertIs(newer["policy"]["exterior_locked"],True)
        self.reject(lambda:self.json_call(at+"/chat/apply",packet),(409,))
        moved=deepcopy(P47); moved["doorway"]["center"]+=125
        self.equal_graph(newer["model"]["partitions"],[moved,P79])
        after_ifc,after_ids=self.verify_exchange_geometry(at,2,[moved,P79])
        self.assertEqual(before_ids,after_ids)
        diff=self.req(at+"/compare?from_revision=1&to_revision=2")
        layers=[x for x in diff["layers"] if x["added_mm3"] or x["removed_mm3"]]
        self.assertEqual([x["layer"] for x in layers],["partition_p47"])
        for k in ("added_mm3","removed_mm3"):
            self.assertAlmostEqual(layers[0][k],125*P47["thickness"]*P47["doorway"]["height"],delta=1)
        repeat=self.upload(after_ifc)
        self.assertNotEqual(repeat["id"],row["id"])
        self.imported(repeat,after_ifc,[moved,P79])
        _,repeat_ids=self.verify_exchange_geometry("/api/projects/"+repeat["id"],1,[moved,P79])
        self.assertTrue({x[-1] for x in after_ids}.isdisjoint(x[-1] for x in repeat_ids))
        self.assertEqual(self.req(at+"/export/step?revision=1"),step)
        self.assertEqual(self.req(at+"/export/ifc?revision=1").split(b"DATA;\n",1)[1],
                         before_ifc.split(b"DATA;\n",1)[1])
        self.assertEqual(self.req(producer)["revision"],3)
        after=self.snapshot()
        self.assertEqual({k:after[k] for k in source_before},source_before)
        for k in stable:
            if "/revision-1/" in k:
                self.assertEqual(after[k],stable[k])

    def test_pair_rejects_near_miss_geometry_semantics_and_graphs_without_writes(self):
        producer,raw=self.make_source()
        for mode,text in (
            ("touch","crosses, touches or overlaps"),
            ("cross","crosses, touches or overlaps"),
            ("duplicate_wall","distinct mark"),
            ("duplicate_door","Duplicate IFC opening mark"),
            ("ambiguous_door","unambiguous source Tag"),
            ("duplicate_guid","duplicated"),
            ("mixed_recess","unsupported opening subtype"),
            ("window_tag","unambiguous source Tag"),
            ("missing_void","exactly one rectangular doorway void"),
            ("two_voids_one_host","exactly one rectangular doorway void"),
            ("mis_hosted","one edit axis"),
            ("context_transform","Non-identity engineering context"),
            ("oblique","world-cardinal"),
            ("bearing","non-load-bearing"),
            ("connected","Joined or connected"),
            ("extra_storey","one IFC building storey"),
            ("door_fill","Unsupported IFC products"),
            ("exterior_contact","freestanding, floor-based"),
        ):
            with self.subTest(mode=mode):
                f,walls,rels=self.readback(raw)
                p1,p2=walls["P47"],walls["P79"]
                r1,r2=rels["D47"],rels["D79"]
                d1,d2=r1.RelatedOpeningElement,r2.RelatedOpeningElement
                if mode in ("touch","cross"):
                    # P47 ends at X=3731; set P79's west face to contact it or cross it.
                    location=p2.ObjectPlacement.RelativePlacement.Location
                    _,y,z=location.Coordinates
                    location.Coordinates=(3731. if mode=="touch" else 3671.,y,z)
                elif mode=="duplicate_wall": p2.Tag=p1.Tag
                elif mode=="duplicate_door": d2.Tag=d2.Name=d1.Tag
                elif mode=="ambiguous_door": d2.Name="D91"
                elif mode=="duplicate_guid": d2.GlobalId=p1.GlobalId
                elif mode=="mixed_recess": d2.PredefinedType="RECESS"
                elif mode=="window_tag": d2.Tag=d2.Name="W91"
                elif mode=="missing_void":
                    f.remove(r2); f.remove(d2)
                elif mode=="two_voids_one_host": r2.RelatingBuildingElement=p1
                elif mode=="mis_hosted":
                    r1.RelatingBuildingElement=p2; r2.RelatingBuildingElement=p1
                elif mode=="context_transform":
                    f.by_type("IfcGeometricRepresentationContext",include_subtypes=False)[0].WorldCoordinateSystem.Location.Coordinates=(10.,0.,0.)
                elif mode=="oblique":
                    p2.ObjectPlacement.RelativePlacement.RefDirection=f.create_entity("IfcDirection",DirectionRatios=(1.,1.,0.))
                elif mode=="bearing":
                    pset,=[r.RelatingPropertyDefinition for r in p2.IsDefinedBy if r.RelatingPropertyDefinition.Name=="Pset_WallCommon"]
                    item,=[p for p in pset.HasProperties if p.Name=="LoadBearing"]
                    item.NominalValue=f.create_entity("IfcBoolean",True)
                elif mode=="connected":
                    f.create_entity("IfcRelConnectsElements",GlobalId=q.ifcopenshell.guid.new(),RelatingElement=p1,RelatedElement=p2)
                elif mode=="extra_storey":
                    f.create_entity("IfcBuildingStorey",GlobalId=q.ifcopenshell.guid.new(),Name="Unsupported upper storey")
                elif mode=="door_fill":
                    leaf=f.create_entity("IfcDoor",GlobalId=q.ifcopenshell.guid.new(),Name="Unsupported separate leaf")
                    f.create_entity("IfcRelFillsElement",GlobalId=q.ifcopenshell.guid.new(),
                                    RelatingOpeningElement=d2,RelatedBuildingElement=leaf)
                elif mode=="exterior_contact":
                    point=p2.ObjectPlacement.RelativePlacement.Location
                    x,_,z=point.Coordinates
                    point.Coordinates=(x,213.,z)
                error=self.reject(lambda:self.upload(f.to_string().encode("utf-8")))
                self.assertIn(text,error["error"])
        self.json_call(producer+"/partitions",{"revision":3,"partition":THIRD})
        overloaded=self.req(producer+"/export/ifc?revision=4")
        self.assertIn("at most two",self.reject(lambda:self.upload(overloaded))["error"])
