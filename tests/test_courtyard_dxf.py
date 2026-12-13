"""Native editable model-space DXF is a true plan cut, not a paper drawing."""
from collections import Counter, defaultdict
import io
import unittest
from urllib.error import HTTPError

import cadquery as cq
import ezdxf
import test_courtyard_workflow as base
import test_courtyard_window as win
import test_ifc as occ
from test_project_chat import BRIEF as LEGACY_BRIEF

P='ARCHI_COURT_'


class CourtyardDxf(unittest.TestCase):
    request=base.CourtyardWorkflow.request
    setUp=base.CourtyardWorkflow.setUp
    launch=base.CourtyardWorkflow.launch
    stop=staticmethod(base.CourtyardWorkflow.stop)
    call=base.CourtyardWorkflow.call
    reject=base.CourtyardWorkflow.reject
    snapshot=base.CourtyardWorkflow.snapshot
    create=win.CourtyardWindow.create
    command=win.CourtyardWindow.command

    def apply(self,at,rev,command):
        body={'revision':rev,'instruction':command}
        offer=self.call(at+'/chat/propose',body)
        return self.call(at+'/chat/apply',{**body,'proposal_token':offer['proposal_token']})

    def parse(self,data):
        doc=ezdxf.read(io.StringIO(data.decode('utf-8-sig')))
        self.assertEqual((doc.dxfversion,doc.units,doc.header['$MEASUREMENT']),('AC1024',4,1))
        self.assertFalse(doc.audit().errors)
        return doc

    def signature(self,doc):
        m=doc.modelspace()
        rows=[(e.dxf.layer,tuple(e.get_points('xy'))) for e in m.query('LWPOLYLINE')]
        dims=[(e.dxf.layer,round(float(e.get_measurement()),6)) for e in m.query('DIMENSION')]
        text=[(e.dxf.layer,e.dxf.text) for e in m.query('TEXT')]
        return sorted(rows),sorted(dims),sorted(text)

    def body(self,points):
        vertices=[cq.Vector(float(x),float(y),0) for x,y in points]
        wire=cq.Wire.makePolygon(vertices,close=True)
        shape=cq.Solid.extrudeLinear(wire,[],(0,0,1))
        self.assertTrue(shape.isValid())
        return shape.wrapped

    def plan(self,at,revision,d,item):
        raw,headers=self.request(at+f'/export/dxf?revision={revision}')
        self.assertEqual(headers['Content-Disposition'],f'attachment; filename="archi-courtyard-plan-r{revision}.dxf"')
        f=self.parse(raw)
        m=f.modelspace()
        self.assertFalse(m.query('INSERT IMAGE OLE2FRAME WIPEOUT'))
        L,D,C,E,w,t,_,_,_,_,dw,_,_=d
        side,center,width,_,sill,_,_=item
        families={P+'DIM_'+a:b for a,b in (('OVERALL',[L,D]),('COURT',[C,E]),('WALK',[w]),
                                           ('OPENINGS',[dw]*5+([width] if revision>=2 else [])))}
        dims=Counter((e.dxf.layer,round(float(e.get_measurement()),6)) for e in m.query('DIMENSION'))
        self.assertEqual(dims,Counter((k,round(b,6)) for k,values in families.items() for b in values))
        for entity in m.query('DIMENSION'):
            self.assertIn(entity.dxf.get('text',''),('','<>'))
            self.assertIsNotNone(entity.get_geometry_block())
            p,q=entity.dxf.defpoint2,entity.dxf.defpoint3
            self.assertAlmostEqual((p-q).magnitude,abs(entity.get_measurement()),delta=.00001)
        material=defaultdict(list)
        sketches=defaultdict(list)
        for entity in m.query('LWPOLYLINE'):
            self.assertTrue(entity.closed)
            self.assertAlmostEqual(entity.dxf.elevation,0,delta=.00001)
            self.assertTrue(all(abs(p[2])<1e-9 and abs(p[3])<1e-9 and abs(p[4])<1e-9
                                for p in entity.get_points('xyseb')))
            name=entity.dxf.layer
            shape=self.body(entity.get_points('xy'))
            if name.startswith(P+'CUT_'):
                material[name.removeprefix(P+'CUT_').lower()].append(shape)
            else:
                sketches[name].append(shape)
        native=self.call(at+f'/section?axis=z&coordinate_mm=1000&revision={revision}')
        ref=defaultdict(list)
        for ring in native['paths']:
            self.assertEqual(ring['role'],'outer')
            ref[ring['layer']].append(self.body(ring['points_mm'][:-1]))
        self.assertEqual(set(material),set(ref))
        for k in material:
            common=sum(occ.common_volume(a,b) for a in material[k] for b in ref[k])
            self.assertAlmostEqual(sum(map(occ.volume,material[k])),common,delta=.001)
            self.assertAlmostEqual(sum(map(occ.volume,ref[k])),common,delta=.001)
        self.assertEqual(len(sketches[P+'FLOOR_BELOW']),4)
        self.assertEqual(len(sketches[P+'CANOPY_ABOVE']),2)
        self.assertEqual(f.layers.get(P+'CANOPY_ABOVE').dxf.linetype.upper(),'DASHED')
        end,twin=(L-t,L) if side=='east' else (D-t,D)
        a,b=center-width/2,center+width/2
        rect=(end,a,0,twin,b,1) if side=='east' else (a,end,0,b,twin,1)
        probe=occ.box(*rect)
        inside=sum(occ.common_volume(s,probe) for s in material['outside_'+side])
        self.assertAlmostEqual(inside,t*width if revision==1 or sill>1000 else 0,delta=.001)
        self.assertEqual(P+'WINDOW_ABOVE' in sketches,revision>=2 and sill>1000)
        self.assertEqual(P+'FRAME_PROJECTION_ABOVE' in sketches,revision==3 and sill>1000)
        self.assertEqual('assembly_w58' in material,revision==3 and sill<1000)
        for name in (P+'WINDOW_ABOVE',P+'FRAME_PROJECTION_ABOVE'):
            if name in sketches:
                self.assertEqual(f.layers.get(name).dxf.linetype.upper(),'DASHED')
        if P+'WINDOW_ABOVE' in sketches:
            self.assertAlmostEqual(sum(occ.common_volume(a,probe) for a in sketches[P+'WINDOW_ABOVE']),t*width,delta=.001)
        yard=occ.box((L-C)/2,(D-E)/2,0,(L+C)/2,(D+E)/2,1)
        for shapes in material.values():
            self.assertTrue(all(occ.common_volume(s,yard)<.001 for s in shapes))
        if 'assembly_w58' in material:
            self.assertAlmostEqual(sum(map(occ.volume,material['assembly_w58'])),60*(2*60+2*35),delta=.001)
        notes=' '.join(e.dxf.text for e in m.query('TEXT') if e.dxf.layer==P+'NOTES')
        self.assertIn(f'REV {revision} | 1:1 MM | CUT Z = 1000',notes)
        self.assertIn('NOT THE ARCHI AUTHORING/RE-IMPORT PROFILE',notes)
        return raw,self.signature(f)

    def test_true_material_and_projection_in_pinned_editable_drawings(self):
        self.launch()
        legacy=self.call('/api/projects/from-brief',{'brief':LEGACY_BRIEF})
        legacy_uri='/api/projects/'+legacy['id']+'/export/dxf?revision=1'
        legacy_before=self.signature(self.parse(self.call(legacy_uri)))
        for (d,brief),item in zip(base.CASES,win.WINDOWS):
            p=self.create(brief)
            at='/api/projects/'+p['id']
            self.assertIn('dxf',p['export_formats'])
            _,control=self.plan(at,1,d,item)
            self.assertEqual(self.apply(at,1,self.command(*item[:5]))['revision'],2)
            _,window_controls=self.plan(at,2,d,item)
            self.assertEqual(self.apply(at,2,'Apply timber grid to W58')['revision'],3)
            frozen=self.snapshot()
            raw,_=self.plan(at,3,d,item)
            self.assertEqual(self.plan(at,1,d,item)[1],control)
            self.assertEqual(self.plan(at,2,d,item)[1],window_controls)
            self.reject(at+'/export/dxf?revision=3&layers=outside_east',None,422)
            self.reject(at+'/export/dxf?revision=9',None,404)
            self.reject(at+'/export/dxf-model?revision=3',None,422)
            boundary='archi-court-plan-not-model'
            body=(f'--{boundary}\r\nContent-Disposition: form-data; name="dxf"; filename="plan.dxf"\r\n'
                  'Content-Type: application/dxf\r\n\r\n').encode()+raw+f'\r\n--{boundary}--\r\n'.encode()
            with self.assertRaises(HTTPError) as err:
                self.request('/api/projects',body,f'multipart/form-data; boundary={boundary}')
            self.assertEqual(err.exception.code,422)
            self.assertEqual(self.snapshot(),frozen)
        self.assertEqual(self.signature(self.parse(self.call(legacy_uri))),legacy_before)
