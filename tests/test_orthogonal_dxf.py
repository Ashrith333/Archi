"""Native A302 profile and dimensions read back with independent ground truth."""
import io
import unittest
from urllib.error import HTTPError

import ezdxf
import fitz
from test_courtyard_workflow import CASES
from test_dxf_spanning_divider import original_drawing
from test_framed_pdf import area, contains
from test_orthogonal_sheet_set import RECT
import test_project_chat as workflow


class SectionDxf(unittest.TestCase):
    request=workflow.ProjectChatWorkflow.request
    setUp=workflow.ProjectChatWorkflow.setUp
    launch=workflow.ProjectChatWorkflow.launch
    stop=staticmethod(workflow.ProjectChatWorkflow.stop)
    call=workflow.ProjectChatWorkflow.call
    reject=workflow.ProjectChatWorkflow.reject
    snapshot=workflow.ProjectChatWorkflow.snapshot

    def upload_dxf(self,raw):
        from urllib.request import Request, urlopen
        import json
        boundary="orthogonal-native-profile"
        body=(f'--{boundary}\r\nContent-Disposition: form-data; name="dxf"; filename="envelope.dxf"\r\n'
              'Content-Type: application/dxf\r\n\r\n').encode()+raw+f"\r\n--{boundary}--\r\n".encode()
        with urlopen(Request(self.origin+'/api/projects',body,{"Content-Type":'multipart/form-data; boundary='+boundary}),
                     timeout=45) as result:
            self.assertEqual(result.status,201)
            return json.load(result)

    def native(self,raw,revision,*,length,height,slab):
        decoded=ezdxf.read(io.StringIO(raw.decode('ascii')))
        self.assertEqual(decoded.dxfversion,'AC1024')
        self.assertFalse(decoded.audit().errors)
        self.assertEqual(decoded.units,ezdxf.units.MM)
        self.assertEqual(decoded.header['$DIMASSOC'],1)
        msp=decoded.modelspace()
        self.assertEqual(set(e.dxftype() for e in msp),{'LWPOLYLINE','DIMENSION','TEXT'})
        contours={}
        for e in msp.query('LWPOLYLINE'):
            self.assertTrue(e.closed)
            self.assertEqual(e.dxf.elevation,0)
            self.assertTrue(e.dxf.layer.startswith('ARCHI_A302_CUT_'))
            v=[(float(x),float(y)) for x,y,bulge in e.get_points('xyb') if bulge==0]
            self.assertEqual(len(v),len(e))
            contours.setdefault(e.dxf.layer,[]).append(v)
        dims=list(msp.query('DIMENSION'))
        self.assertEqual(len(dims),3)
        for e,angle,p1,p2,want in zip(dims,(0,90,90),
                ((0,-slab),(length,0),(length,-slab)),
                ((length,-slab),(length,height),(length,0)),(length,height,slab)):
            self.assertEqual(e.dxf.dimtype&15,0)  # real linear dimensions
            self.assertEqual(e.dxf.get('angle',0),angle)
            self.assertEqual(tuple(e.dxf.defpoint2)[:2],p1)
            self.assertEqual(tuple(e.dxf.defpoint3)[:2],p2)
            self.assertIn(e.dxf.text,('', '<>'))
            self.assertAlmostEqual(e.get_measurement(),want,delta=1e-6)
            self.assertTrue(any(v.dxftype()=='MTEXT' for v in e.virtual_entities()))
        notes=[e.dxf.text for e in msp.query('TEXT')]
        self.assertIn(f'A302 EAST-WEST SECTION | SAVED REVISION {revision}',notes)
        self.assertTrue(any('CAD Y = MODEL Z' in n for n in notes))
        return contours,notes

    def legacy_profiles(self,route):
        fmt=route+'/export/'
        legacy=[]
        for suffix in ('dxf','dxf-model'):
            doc=ezdxf.read(io.StringIO(self.call(fmt+suffix+'?revision=1').decode('ascii')))
            self.assertFalse(doc.audit().errors)
            self.assertEqual(doc.units,ezdxf.units.MM)
            rows=[]
            for e in doc.modelspace():
                self.assertFalse(e.dxf.layer.startswith('ARCHI_A302_'))
                props=(e.dxftype(), e.dxf.layer)
                if e.dxftype()=='LINE':
                    props+=(tuple(e.dxf.start),tuple(e.dxf.end))
                elif e.dxftype()=='LWPOLYLINE':
                    props+=(e.closed,tuple(tuple(p) for p in e.get_points('xyb')))
                elif e.dxftype()=='TEXT':
                    props+=(e.dxf.text,tuple(e.dxf.insert))
                else:
                    self.fail("Unexpected legacy profile entity: "+e.dxftype())
                rows.append(props)
            legacy.append(rows)
        return legacy

    def edit_native_span(self,raw):
        doc=ezdxf.read(io.StringIO(raw.decode('ascii')))
        dims=list(doc.modelspace().query('DIMENSION'))
        span=dims[0]
        # Change an editable reference point, regenerate the graphic, and
        # reopen the edited file. Do not just edit a displayed text string.
        span.dxf.defpoint3=span.dxf.defpoint3.replace(x=8125)
        span.override().render()
        edited=io.StringIO()
        doc.write(edited)
        reread=ezdxf.read(io.StringIO(edited.getvalue()))
        self.assertFalse(reread.audit().errors)
        dims=list(reread.modelspace().query('DIMENSION'))
        self.assertEqual([e.get_measurement() for e in dims],[8125.,3000.,180.])
        self.assertTrue(any('8125' in v.text for v in dims[0].virtual_entities() if v.dxftype()=='MTEXT'))

    def test_uploaded_dxf_signed_revision_archived_contours_and_native_dimensions(self):
        self.launch()
        project=self.upload_dxf(original_drawing(axis="y"))
        route='/api/projects/'+project['id']
        export=route+'/export/dxf-section'
        before=self.snapshot()
        step=self.call(route+'/export/step')
        legacy=self.legacy_profiles(route)
        raw,headers=self.request(export+'?revision=1')
        self.assertEqual(headers.get_content_type(),'application/dxf')
        self.assertEqual(headers['Content-Disposition'],'attachment; filename="archi-a302-r1.dxf"')
        old,notes=self.native(raw,1,length=8000,height=3000,slab=180)
        self.edit_native_span(raw)
        self.assertIn('CUT B-B AT MODEL Y = 3000 MM FROM SOUTHWEST ORIGIN',notes)
        self.assertEqual(set(old),{'ARCHI_A302_CUT_'+key for key in ('WEST','EAST','SLAB','PARTITION_P17')})
        for key,target in (('WEST',600000),('EAST',600000),('SLAB',1440000),('PARTITION_P17',324000)):
            # Outer walls each extend 200 x 3000; partition 120 x 2700.
            self.assertAlmostEqual(sum(area(v) for v in old['ARCHI_A302_CUT_'+key]),target,delta=.01)
        self.assertEqual(self.snapshot(),before)
        draft={'revision':1,'instruction':'Move doorway D57 400 mm south'}
        proposed=self.call(route+'/chat/propose',draft)
        saved=self.call(route+'/chat/apply',{**draft,'proposal_token':proposed['proposal_token']})
        self.assertEqual(saved['revision'],2)
        latest=self.snapshot()
        new,_=self.native(self.call(export),2,length=8000,height=3000,slab=180)
        for key,contours in old.items():
            if key!='ARCHI_A302_CUT_PARTITION_P17': self.assertEqual(contours,new[key])
        partition,=new['ARCHI_A302_CUT_PARTITION_P17']
        self.assertEqual((min(x for x,y in partition),max(x for x,y in partition)),(4440,4560))
        self.assertAlmostEqual(area(partition),72000.,delta=.01)
        self.assertFalse(contains(partition,4500,1000))
        self.assertTrue(contains(partition,4500,2300))
        with fitz.open(stream=self.call(route+'/export/drawing-set-orthogonal'),filetype='pdf') as pdf:
            self.assertIn("Y = 3000 mm",pdf[-1].get_text())
            self.assertIn('ARCHI  /  REV 2',pdf[-1].get_text())
        self.assertEqual(self.native(self.call(export+'?revision=1'),1,length=8000,height=3000,slab=180),(old,notes))
        self.assertEqual(self.call(route+'/export/step?revision=1'),step)
        self.assertEqual(self.legacy_profiles(route),legacy)
        self.reject(export+'?revision=1&layers=slab',None,422)
        self.reject(export+'?revision=99',None,404)
        self.assertEqual(self.snapshot(),latest)
        # Native section is a presentation view, not an editable 3D import recipe.
        with self.assertRaises(HTTPError) as e:
            self.upload_dxf(raw)
        self.assertEqual(e.exception.code,422)
        self.assertEqual(self.snapshot(),latest)

    def test_coincident_cut_matches_pdf_and_courtyard_refuses_narrow_profile(self):
        self.launch()
        project=self.call('/api/projects/from-brief',{'brief':RECT})
        route='/api/projects/'+project['id']
        self.call(route+'/partitions',{'revision':1,'partition':{'id':'P01','axis':'x','start':1800,
            'end':5800,'centerline':2990,'thickness':120,'height':2600,
            'doorway':{'id':'D02','center':3300,'width':900,'height':2100}}})
        before=self.snapshot()
        rings,annotations=self.native(self.call(route+'/export/dxf-section'),2,length=8320,height=3125,slab=176)
        self.assertIn('CUT B-B AT MODEL Y = 2990 MM FROM SOUTHWEST ORIGIN',annotations)
        notch,=rings['ARCHI_A302_CUT_PARTITION_P01']
        self.assertEqual(set(notch),{(1800,0),(2850,0),(2850,2100),(3750,2100),
                                    (3750,0),(5800,0),(5800,2600),(1800,2600)})
        self.assertAlmostEqual(area(notch),8510000.,delta=.01)
        old,old_notes=self.native(self.call(route+'/export/dxf-section?revision=1'),1,length=8320,height=3125,slab=176)
        self.assertIn('CUT B-B AT MODEL Y = 2930 MM FROM SOUTHWEST ORIGIN',old_notes)
        self.assertNotIn('ARCHI_A302_CUT_PARTITION_P01',old)
        for revision,station in ((1,2930),(2,2990)):
            with fitz.open(stream=self.call(route+f'/export/drawing-set-orthogonal?revision={revision}'),filetype='pdf') as pdf:
                self.assertIn(f'Y = {station} mm',pdf[-1].get_text())
            native=self.call(route+f'/section?axis=y&coordinate_mm={station}&revision={revision}')
            self.assertEqual(native['plane']['coordinate_mm'],station)
            self.assertEqual('partition_p01' in native['layer_area_mm2'],revision==2)
        self.assertEqual(self.snapshot(),before)
        body={'brief':CASES[0][1]}
        review=self.call('/api/brief/preview',body)
        court=self.call('/api/projects/from-brief',{**body,'review_token':review['review_token']})
        before=self.snapshot()
        self.reject('/api/projects/'+court['id']+'/export/dxf-section',None,422)
        self.assertEqual(self.snapshot(),before)
