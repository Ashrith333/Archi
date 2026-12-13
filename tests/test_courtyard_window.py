"""Reviewed courtyard apertures preserve real geometry and pinned native outputs."""
import unittest

import fitz
import test_courtyard_workflow as base
import test_courtyard_rhino as rhino
import test_framed_pdf as vectors
import test_ifc as occ
from test_dxf import read_step

PT=72/25.4
WINDOWS=(
    ('east',2570,1100,1075,840,(12158,2020,840,12340,3120,1915),'C402'),
    ('north',5480,1240,1100,1225,(4860,7954,1225,6100,8120,2325),'C403'),
)


class CourtyardWindow(unittest.TestCase):
    request=base.CourtyardWorkflow.request
    setUp=base.CourtyardWorkflow.setUp
    launch=base.CourtyardWorkflow.launch
    stop=staticmethod(base.CourtyardWorkflow.stop)
    call=base.CourtyardWorkflow.call
    reject=base.CourtyardWorkflow.reject
    snapshot=base.CourtyardWorkflow.snapshot
    reconstruct=rhino.CourtyardRhino.reconstruct
    rhino_download=rhino.CourtyardRhino.download

    def create(self,brief):
        offer=self.call('/api/brief/preview',{'brief':brief})
        return self.call('/api/projects/from-brief',{'brief':brief,'review_token':offer['review_token']})

    def command(self,side,c,w,h,z):
        return f'Add window W58 to the {side} wall, station {c/10:g} cm, width {w} mm, height {h} mm, sill {z/1000:g} m'

    def fill(self,page,s=0):
        k=PT/50
        return [[((x-45*PT)/k,(page.rect.height-52*PT-y)/k-s) for x,y in path]
                for draw in page.get_drawings() if draw['fill'] and vectors.close(draw['fill'],(.22,.34,.38),.004)
                for path in vectors.contours(draw)]

    def occupied(self,polys,u,v):
        return bool(sum(vectors.contains(p,u,v) for p in polys)%2)

    def check_pdf(self,at,revision,d,window):
        L,D,_,_,_,t,_,s,*_=d
        side,c,w,h,z,_,sheet=window
        doc=self.call(at+f'/drawings?revision={revision}')
        self.assertEqual(doc['scale'],'1:50')
        index={row['id']:i for i,row in enumerate(doc['sheets'])}
        self.assertEqual('C403' in index,sheet=='C403')
        data=self.call(doc['download_url'])
        with fitz.open(stream=data,filetype='pdf') as pdf:
            p=self.fill(pdf[index['C101']])
            u,v=(L-t/2,c) if side=='east' else (c,D-t/2)
            self.assertEqual(self.occupied(p,u,v),not z<1000<z+h)
            if side=='north':
                paths=self.fill(pdf[index['C301']],s)
                self.assertFalse(self.occupied(paths,D-t/2,z+h/2))
                self.assertTrue(self.occupied(paths,D-t/2,z-40))
                self.assertTrue(self.occupied(paths,D-t/2,z+h+40))
            elev=pdf[index[sheet]]
            self.assertIn(side,elev.get_text().casefold())
            paths=self.fill(elev,s)
            x=c if side=='east' else L-c
            self.assertFalse(self.occupied(paths,x,z+h/2))
            for xx,zz in ((x,z-35),(x,z+h+35),(x-w/2-35,z+h/2),(x+w/2+35,z+h/2)):
                self.assertTrue(self.occupied(paths,xx,zz))
            hole=(x-w/2,z,x+w/2,z+h)
            self.assertEqual(sum(vectors.close(vectors.bounds(p),hole,.085) for p in paths),1)
            png=self.call(doc['sheets'][index[sheet]]['preview_url'])
            expected=elev.get_pixmap(dpi=144,colorspace=fitz.csRGB,alpha=False)
            self.assertEqual(fitz.Pixmap(png).samples,expected.samples)

    def check_native(self,at,d,item,before):
        side,_,w,h,_,box,_=item
        host='outside_'+side
        probe=occ.box(*box)
        expected=d[5]*w*h
        latest=read_step(self.call(at+'/export/step?revision=2'),self.folder)
        self.assertEqual((len(before),len(latest)),(20,20))
        self.assertTrue(all(occ.BRepCheck_Analyzer(s,True).IsValid() for s in latest))
        self.assertAlmostEqual(sum(occ.common_volume(q,probe) for q in before),expected,delta=1)
        self.assertAlmostEqual(sum(occ.common_volume(q,probe) for q in latest),0,delta=1)
        changes=[]
        for old in before:
            new,=[q for q in latest if vectors.close(occ.bounds(old),occ.bounds(q),.01)]
            shared=occ.common_volume(old,new)
            self.assertAlmostEqual(occ.volume(new),shared,delta=1)
            changes.append(occ.volume(old)-shared)
        self.assertEqual(sum(c>1 for c in changes),1)
        self.assertAlmostEqual(sum(changes),expected,delta=1)
        if rhino.rh is not None:
            for revision,want in ((1,expected),(2,0)):
                record=self.rhino_download(at,revision,{host})
                self.assertAlmostEqual(occ.common_volume(record[host],probe),want,delta=1)
        if occ.ifcopenshell is not None:
            for revision,count in ((1,5),(2,6)):
                f=occ.ifcopenshell.file.from_string(self.call(at+f'/export/ifc?revision={revision}').decode('ascii'))
                rels=f.by_type('IfcRelVoidsElement')
                self.assertEqual(len(rels),count)
                self.assertFalse(f.by_type('IfcWindow'))
                self.assertFalse(f.by_type('IfcRelFillsElement'))
                wall,=[q for q in f.by_type('IfcWall') if q.Tag==host]
                native=occ.read_brep(wall,occ.settings())
                self.assertAlmostEqual(occ.common_volume(native,probe),expected if revision==1 else 0,delta=1)
                if revision==2:
                    wrel,=[r for r in rels if r.RelatedOpeningElement.Tag=='W58']
                    self.assertEqual(wrel.RelatingBuildingElement.id(),wall.id())
                    self.assertEqual(wrel.RelatedOpeningElement.ObjectPlacement.PlacementRelTo.id(),wall.ObjectPlacement.id())
                    cutter=occ.read_brep(wrel.RelatedOpeningElement,occ.settings())
                    self.assertAlmostEqual(occ.common_volume(cutter,probe),expected,delta=1)
                    host_step,=[q for q in latest if vectors.close(occ.bounds(q),occ.bounds(native),.01)]
                    self.assertAlmostEqual(occ.common_volume(native,host_step),occ.volume(host_step),delta=1)

    def test_approved_apertures_exact_native_and_drawing_handoff(self):
        self.launch()
        projects=[self.create(b) for _,b in base.CASES]
        for i,((d,_),item,p) in enumerate(zip(base.CASES,WINDOWS,projects)):
            side,c,w,h,z,*_=item
            at='/api/projects/'+p['id']
            chat=at+'/chat'
            baseline_step=self.call(at+'/export/step')
            baseline_pdf=self.call(at+'/export/drawing-set')
            frozen=self.snapshot()
            self.reject(chat+'/propose',{'revision':1,'instruction':'Add a window where there is light'},422)
            self.reject(chat+'/propose',{'revision':1,'instruction':self.command(side,c,w,h,1000)},422)
            if side=='east':
                self.reject(chat+'/propose',{'revision':1,'instruction':self.command(side,4090,w,h,z)},422)
            else:
                self.reject(chat+'/propose',{'revision':1,'instruction':self.command(side,5010,w,h,z)},422)
            req={'revision':1,'instruction':self.command(side,c,w,h,z)}
            review=self.call(chat+'/propose',req)
            self.assertFalse(review['committed'])
            self.assertEqual(review['operation']['type'],'courtyard_window_add')
            self.assertEqual(review['operation']['opening'],'W58')
            self.assertEqual(review['preview']['layer_id'],'outside_'+side)
            diff=review['preview']['change']
            self.assertAlmostEqual(diff['removed_mm3'],d[5]*w*h,delta=1)
            self.assertAlmostEqual(diff['added_mm3'],0,delta=1)
            body={**req,'proposal_token':review['proposal_token']}
            self.reject(chat+'/apply',{**body,'instruction':req['instruction']+' '},422)
            if i==0:
                self.reject('/api/projects/'+projects[1]['id']+'/chat/apply',body,422)
            self.assertEqual(self.call(at+'/export/step'),baseline_step)
            self.assertEqual(self.call(at+'/export/drawing-set'),baseline_pdf)
            self.assertEqual(self.snapshot(),frozen)
            saved=self.call(chat+'/apply',body)
            self.assertEqual((saved['id'],saved['revision']),(p['id'],2))
            self.assertEqual(saved['model']['portals'],p['model']['portals'])
            self.assertEqual(saved['model']['windows'],[review['operation']['window']])
            self.assertEqual(saved['model'],review['preview']['model'])
            self.reject(chat+'/apply',body,409)
            self.reject(chat+'/propose',{**req,'revision':2},422)
            stable=self.snapshot()
            self.check_native(at,d,item,read_step(baseline_step,self.folder))
            self.check_pdf(at,2,d,item)
            if side=='north':
                self.reject(chat+'/propose',{'revision':2,'instruction':'Move the entrance to the north side'},422)
            self.reject(at+'/drawings/C403?revision=1',None,404)
            self.assertEqual(self.call(at+'/export/drawing-set?revision=1'),baseline_pdf)
            self.assertEqual(self.snapshot(),stable)
        locked=self.create(base.CASES[0][1])
        at='/api/projects/'+locked['id']
        self.call(at+'/rules',{'revision':1,'exterior_locked':True})
        frozen=self.snapshot()
        self.reject(at+'/chat/propose',{'revision':2,'instruction':self.command(*WINDOWS[0][:5])},422)
        self.assertEqual(self.snapshot(),frozen)
