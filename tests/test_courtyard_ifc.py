"""Independent IFC4 semantic and native solid readback of a courtyard."""
import unittest
from urllib.error import HTTPError

import test_courtyard_workflow as forms
import test_ifc as q
from test_dxf import read_step

SIDES=('north','east','south','west')


class CourtyardIfc(unittest.TestCase):
    request=forms.CourtyardWorkflow.request
    setUp=forms.CourtyardWorkflow.setUp
    launch=forms.CourtyardWorkflow.launch
    stop=staticmethod(forms.CourtyardWorkflow.stop)
    call=forms.CourtyardWorkflow.call
    reject=forms.CourtyardWorkflow.reject
    snapshot=forms.CourtyardWorkflow.snapshot

    def create(self):
        dims,brief=forms.CASES[0]
        review=self.call('/api/brief/preview',{'brief':brief})
        project=self.call('/api/projects/from-brief',{'brief':brief,'review_token':review['review_token']})
        return project,'/api/projects/'+project['id'],dims

    def test_optional_backend_and_ifc_scope_policy(self):
        self.launch()
        p,at,_=self.create()
        self.assertEqual('ifc' in p['export_formats'],q.ifcopenshell is not None)
        before=self.snapshot()
        self.reject(at+'/export/ifc?revision=1&layers=outside_east',None,422)
        if q.ifcopenshell is None:
            self.reject(at+'/export/ifc?revision=1',None,422)
        self.assertEqual(self.snapshot(),before)

    def mesh_geometry(self,at,rev,f,d,entry):
        L,D,C,E,w,t,H,S,rt,rh,dw,dh,_=d
        step=read_step(self.call(at+f'/export/step?revision={rev}'),self.folder)
        products=[*f.by_type('IfcWall'),*f.by_type('IfcSlab')]
        self.assertEqual(len(step),20)
        self.assertEqual(len(products),20)
        self.assertTrue(all(q.BRepCheck_Analyzer(s,True).IsValid() for s in step))
        settings=q.settings()
        reopened={e.Tag:q.read_brep(e,settings) for e in products}
        self.assertEqual(len(reopened),20)
        for cad in step:
            candidate,=[s for s in reopened.values() if all(abs(a-b)<.01 for a,b in zip(q.bounds(cad),q.bounds(s)))]
            shared=q.common_volume(candidate,cad)
            self.assertAlmostEqual(shared,q.volume(cad),delta=1)
            self.assertAlmostEqual(shared,q.volume(candidate),delta=1)
        box=q.box((L-C)/2,(D-E)/2,-S,(L+C)/2,(D+E)/2,H)
        self.assertAlmostEqual(sum(q.common_volume(s,box) for s in reopened.values()),0,delta=1)
        for family,z,v in (('floor',-S,(L*D-C*E)*S),('canopy',rh,((C+2*w)*(E+2*w)-C*E)*rt)):
            shapes=[reopened[f'{family}_{side}'] for side in SIDES]
            self.assertTrue(all(abs(q.bounds(s)[2]-z)<.01 for s in shapes))
            self.assertAlmostEqual(sum(map(q.volume,shapes)),v,delta=1)
        for rel in f.by_type('IfcRelVoidsElement'):
            opening,host=rel.RelatedOpeningElement,rel.RelatingBuildingElement
            old=q.read_brep(host,q.settings(voids=False))
            physical=reopened[host.Tag]
            self.assertAlmostEqual(q.volume(old)-q.volume(physical),t*dw*dh,delta=1)
            cavity=q.read_brep(opening,settings)
            self.assertAlmostEqual(q.common_volume(cavity,old),t*dw*dh,delta=1)
            self.assertAlmostEqual(q.common_volume(cavity,physical),0,delta=1)
            x,y,z,X,Y,Z=q.bounds(cavity)
            self.assertAlmostEqual(z,0,delta=.01)
            self.assertAlmostEqual(Z,dh,delta=.01)
            side=host.Tag.rsplit('_',1)[-1]
            if side in ('north','south'):
                self.assertAlmostEqual(x,(L-dw)/2,delta=.01)
                self.assertAlmostEqual(X,(L+dw)/2,delta=.01)
            else:
                self.assertAlmostEqual(y,(D-dw)/2,delta=.01)
                self.assertAlmostEqual(Y,(D+dw)/2,delta=.01)
        # Reopen and independently probe full volumes of old and new apertures.
        east=q.box(L-t,(D-dw)/2,0,L,(D+dw)/2,dh)
        north=q.box((L-dw)/2,D-t,0,(L+dw)/2,D,dh)
        for side,slot in (('east',east),('north',north)):
            self.assertAlmostEqual(sum(q.common_volume(s,slot) for s in reopened.values()),0 if side==entry else t*dw*dh,delta=1)

    def check_semantics(self,f,entry):
        self.assertEqual(f.schema,'IFC4')
        log=q.ifcopenshell.validate.json_logger()
        q.ifcopenshell.validate.validate(f,log)
        self.assertEqual([e['message'] for e in log.statements if e['level']=='error'],[])
        project,=f.by_type('IfcProject')
        site,=f.by_type('IfcSite')
        building,=f.by_type('IfcBuilding')
        storey,=f.by_type('IfcBuildingStorey')
        self.assertCountEqual([(r.RelatingObject.id(),item.id()) for r in f.by_type('IfcRelAggregates')
                              for item in r.RelatedObjects],[(project.id(),site.id()),(site.id(),building.id()),(building.id(),storey.id())])
        unit,=[u for u in project.UnitsInContext.Units if u.UnitType=='LENGTHUNIT']
        self.assertEqual((unit.is_a(),unit.Prefix,unit.Name),('IfcSIUnit','MILLI','METRE'))
        walls,slabs=f.by_type('IfcWall'),f.by_type('IfcSlab')
        expected_walls={f'{group}_{side}' for group in ('outside','walk_wall') for side in SIDES}
        expected_walls|={'room_divider_'+corner for corner in ('northwest','northeast','southwest','southeast')}
        self.assertEqual({w.Tag for w in walls},expected_walls)
        for wall in walls:
            props,=[rel.RelatingPropertyDefinition for rel in wall.IsDefinedBy
                    if rel.RelatingPropertyDefinition.Name=='Pset_WallCommon']
            values={prop.Name:prop.NominalValue.wrappedValue for prop in props.HasProperties}
            self.assertEqual(values,{'IsExternal':wall.Tag.startswith('outside_')})
        self.assertEqual({s.Tag for s in slabs if s.PredefinedType=='FLOOR'},{'floor_'+x for x in SIDES})
        self.assertEqual({s.Tag for s in slabs if s.PredefinedType=='USERDEFINED' and s.ObjectType=='Covered walkway canopy panel'},
                         {'canopy_'+x for x in SIDES})
        for cls in ('IfcDoor','IfcRoof','IfcSpace','IfcRelFillsElement','IfcBuildingElementProxy'):
            self.assertFalse(f.by_type(cls),cls)
        contained,=f.by_type('IfcRelContainedInSpatialStructure')
        self.assertEqual(contained.RelatingStructure.id(),storey.id())
        self.assertCountEqual([x.id() for x in contained.RelatedElements],[x.id() for x in [*walls,*slabs]])
        holes=f.by_type('IfcOpeningElement')
        self.assertCountEqual([x.Tag for x in holes],['portal_entry',*('portal_'+x for x in SIDES)])
        relations=f.by_type('IfcRelVoidsElement')
        self.assertCountEqual([r.RelatedOpeningElement.id() for r in relations],[o.id() for o in holes])
        result={}
        for rel in relations:
            opening,host=rel.RelatedOpeningElement,rel.RelatingBuildingElement
            expected='outside_'+entry if opening.Tag=='portal_entry' else 'walk_wall_'+opening.Tag.removeprefix('portal_')
            self.assertEqual(host.Tag,expected)
            self.assertEqual(opening.ObjectPlacement.PlacementRelTo.id(),host.ObjectPlacement.id())
            result[opening.Tag]=(opening.GlobalId,rel.GlobalId)
        result.update({e.Tag:e.GlobalId for e in [*walls,*slabs]})
        self.assertEqual(len({x.GlobalId for x in f.by_type('IfcRoot')}),len(f.by_type('IfcRoot')))
        return result

    @unittest.skipIf(q.ifcopenshell is None,'Optional IfcOpenShell dependency not available')
    def test_saved_ifc4_handoff_before_and_after_entrance_move(self):
        self.launch()
        p,at,dimensions=self.create()
        move={'revision':1,'instruction':'Move the entrance to the north side'}
        offer=self.call(at+'/chat/propose',move)
        saved=self.call(at+'/chat/apply',{**move,'proposal_token':offer['proposal_token']})
        self.assertEqual((saved['id'],saved['revision']),(p['id'],2))
        before=self.snapshot()
        ids=[]
        for rev,entry in ((1,'east'),(2,'north')):
            raw,headers=self.request(at+f'/export/ifc?revision={rev}')
            self.assertEqual(headers['Content-Disposition'],f'attachment; filename="archi-r{rev}.ifc"')
            f=q.ifcopenshell.file.from_string(raw.decode('ascii'))
            ids.append(self.check_semantics(f,entry))
            self.mesh_geometry(at,rev,f,dimensions,entry)
        self.assertEqual(ids[0],ids[1])
        boundary='archi-independent-court-ifc'
        multipart=(f'--{boundary}\r\nContent-Disposition: form-data; name="ifc"; filename="courtyard.ifc"\r\n'
                   'Content-Type: application/octet-stream\r\n\r\n').encode()+raw+f'\r\n--{boundary}--\r\n'.encode()
        with self.assertRaises(HTTPError) as err:
            self.request('/api/projects',multipart,f'multipart/form-data; boundary={boundary}')
        self.assertEqual(err.exception.code,422)
        self.assertEqual(self.call(at)['revision'],2)
        self.assertEqual(self.snapshot(),before)
