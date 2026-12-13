"""A second, lexically earlier mark must not steal the first window's timber frame."""
import unittest

import fitz
import test_courtyard_workflow as base
import test_courtyard_window as win
import test_courtyard_window_frame as frames
import test_courtyard_rhino as rhino
import test_courtyard_dxf as dxf_tests
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

OLD='Add window W64 to the east wall, station 2570 mm, width 1100 mm, height 1075 mm, sill 840 mm'
NEW='Add window W21 to the east wall, station 567 cm, width 940 mm, height 1010 mm, sill 1.24 m'
CLOSE='Add window W21 to the east wall, station 3335 mm, width 350 mm, height 900 mm, sill 1080 mm'
FRAME='assembly_w64'
HOST='outside_east'
P='ARCHI_COURT_'


class CourtyardTwoWindows(unittest.TestCase):
    request=base.CourtyardWorkflow.request
    setUp=base.CourtyardWorkflow.setUp
    launch=base.CourtyardWorkflow.launch
    stop=staticmethod(base.CourtyardWorkflow.stop)
    call=base.CourtyardWorkflow.call
    reject=base.CourtyardWorkflow.reject
    snapshot=base.CourtyardWorkflow.snapshot
    create=win.CourtyardWindow.create
    apply=frames.CourtyardWindowFrame.apply
    exact_solid=frames.CourtyardWindowFrame.exact_solid
    reconstruct=rhino.CourtyardRhino.reconstruct
    rhino_download=rhino.CourtyardRhino.download
    parse=dxf_tests.CourtyardDxf.parse
    signature=dxf_tests.CourtyardDxf.signature

    def same(self,a,b):
        both=q.common_volume(a,b)
        self.assertAlmostEqual(both,abs(q.volume(a)),delta=1)
        self.assertAlmostEqual(both,abs(q.volume(b)),delta=1)

    def holes(self,wall,high=True):
        t=182
        cavities=((2020,3120,840,1915),(3674,4506,0,2070),(5200,6140,1240,2250))
        for i,(a,b,z,h) in enumerate(cavities):
            prism=q.box(12158,a,z,12340,b,h)
            self.assertAlmostEqual(q.common_volume(wall,prism),(b-a)*(h-z)*t if i==2 and not high else 0,delta=1)

    def check_formats(self,at,wall,frame,prior_pdf,prior_dxf):
        if rhino.rh is not None:
            current=self.rhino_download(at,4,{HOST,FRAME})
            self.holes(current[HOST])
            self.same(frame,current[FRAME])
        if q.ifcopenshell is not None:
            old,loaded=(q.ifcopenshell.file.from_string(self.call(at+f'/export/ifc?revision={i}').decode('ascii')) for i in (3,4))
            old_proxy,=old.by_type('IfcBuildingElementProxy')
            proxy,=loaded.by_type('IfcBuildingElementProxy')
            self.assertEqual((old_proxy.Tag,proxy.Tag,proxy.GlobalId),(FRAME,FRAME,old_proxy.GlobalId))
            self.same(frame,q.read_brep(proxy,q.settings()))
            self.assertEqual(len(loaded.by_type('IfcRelVoidsElement')),7)
            links={r.RelatedOpeningElement.Tag:r for r in loaded.by_type('IfcRelVoidsElement')}
            for mark in ('portal_entry','W64','W21'):
                self.assertEqual(links[mark].RelatingBuildingElement.Tag,HOST)
            fill,=loaded.by_type('IfcRelFillsElement')
            self.assertEqual((fill.GlobalId,fill.RelatingOpeningElement.Tag,fill.RelatedBuildingElement.Tag),
                             (old.by_type('IfcRelFillsElement')[0].GlobalId,'W64',FRAME))
            self.assertFalse(loaded.by_type('IfcWindow'))
            native=q.read_brep(links['W21'].RelatingBuildingElement,q.settings())
            self.holes(native)
            self.same(wall,native)
        gallery=self.call(at+'/drawings?revision=4')
        position=[x['id'] for x in gallery['sheets']].index('C402')
        with fitz.open(stream=self.call(gallery['download_url']),filetype='pdf') as pdf:
            page=pdf[position]
            pt=72/25.4
            k=pt/50
            rings=[[((x-45*pt)/k,(page.rect.height-52*pt-y)/k-166) for x,y in p]
                   for path in page.get_drawings() if path['fill'] and v.close(path['fill'],(.22,.34,.38),.004)
                   for p in v.contours(path)]
            for target in ((2020,840,3120,1915),(5200,1240,6140,2250)):
                self.assertEqual(sum(v.close(v.bounds(p),target,.085) for p in rings),1)
            self.assertFalse(sum(v.contains(p,5670,1750) for p in rings)%2)
            self.assertIn('W64',page.get_text())
            self.assertIn('W21',page.get_text())
        self.assertEqual(self.call(at+'/export/drawing-set?revision=3'),prior_pdf)
        dx=self.parse(self.call(at+'/export/dxf?revision=4'))
        m=dx.modelspace()
        projection,=[e for e in m.query('LWPOLYLINE') if e.dxf.layer==P+'WINDOW_ABOVE']
        self.assertEqual(v.bounds(list(projection.get_points('xy'))),(12158,5200,12340,6140))
        self.assertEqual(dx.layers.get(P+'WINDOW_ABOVE').dxf.linetype.upper(),'DASHED')
        dimensions=[round(e.get_measurement()) for e in m.query('DIMENSION') if e.dxf.layer==P+'DIM_OPENINGS']
        self.assertCountEqual(dimensions,[832]*5+[1100,940])
        now=self.signature(dx)

        def cut_only(rows):
            return [row for row in rows if row[0].startswith(P+'CUT_')]

        self.assertEqual(cut_only(now[0]),cut_only(prior_dxf[0]))
        self.assertEqual(self.signature(self.parse(self.call(at+'/export/dxf?revision=3'))),prior_dxf)

    def test_typed_second_window_does_not_retarget_first_frame(self):
        self.launch()
        project=self.create(base.CASES[0][1])
        at='/api/projects/'+project['id']
        chat=at+'/chat'
        first=self.apply(at,1,OLD)
        framed=self.apply(at,2,'Apply timber grid to W64')
        self.assertEqual(framed['revision'],3)
        s3=self.call(at+'/export/step?revision=3')
        pdf3=self.call(at+'/export/drawing-set?revision=3')
        dxf3=self.signature(self.parse(self.call(at+'/export/dxf?revision=3')))
        frozen=self.snapshot()
        for instruction in (CLOSE,NEW.replace('W21','W64'),NEW.replace('east wall','north wall').replace('567 cm','24 cm'),
                            NEW.replace('567 cm','4090 mm')):
            self.reject(chat+'/propose',{'revision':3,'instruction':instruction},422)
        req={'revision':3,'instruction':NEW}
        review=self.call(chat+'/propose',req)
        self.assertFalse(review['committed'])
        self.assertEqual((review['operation']['opening'],review['preview']['layer_id']),('W21',HOST))
        self.assertAlmostEqual(review['preview']['change']['removed_mm3'],172790800,delta=1)
        self.assertAlmostEqual(review['preview']['change']['added_mm3'],0,delta=1)
        self.assertEqual(self.snapshot(),frozen)
        token={**req,'proposal_token':review['proposal_token']}
        second=self.call(chat+'/apply',token)
        self.assertEqual((second['id'],second['revision']),(project['id'],4))
        model=second['model']
        self.assertEqual([w['id'] for w in model['windows']],['W21','W64'])
        self.assertEqual(model['windows'][1],first['model']['windows'][0])
        self.assertEqual(model['portals'],framed['model']['portals'])
        self.assertEqual(model['window_assemblies'],framed['model']['window_assemblies'])
        self.assertEqual(model['window_assemblies'][0]['opening'],'W64')
        self.reject(chat+'/apply',token,409)
        self.reject(chat+'/propose',{'revision':4,'instruction':'Apply timber grid to W21'},422)
        stable=self.snapshot()
        old=read_step(s3,self.folder)
        latest=read_step(self.call(at+'/export/step?revision=4'),self.folder)
        self.assertEqual((len(old),len(latest)),(21,21))
        host_extent=(12158,182,0,12340,7998,2920)
        old_wall,=[s for s in old if v.close(q.bounds(s),host_extent,.01)]
        wall,=[s for s in latest if v.close(q.bounds(s),host_extent,.01)]
        self.holes(old_wall,False)
        self.holes(wall)
        self.assertAlmostEqual(q.volume(old_wall)-q.volume(wall),172790800,delta=1)
        self.assertAlmostEqual(q.common_volume(old_wall,wall),q.volume(wall),delta=1)
        for obj in old:
            if v.close(q.bounds(obj),host_extent,.01):
                continue
            other,=[s for s in latest if v.close(q.bounds(s),q.bounds(obj),.01)]
            self.same(obj,other)
        frame,=read_step(self.call(at+'/export/step?revision=4&layers='+FRAME),self.folder)
        self.exact_solid(frame,0)
        self.check_formats(at,wall,frame,pdf3,dxf3)
        self.assertEqual(self.call(at+'/export/step?revision=3'),s3)
        self.assertEqual(self.snapshot(),stable)
