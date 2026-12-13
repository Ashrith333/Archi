"""Courtyard timber frames are a partial frame solid, not a filled window."""
import unittest

import fitz
import test_courtyard_workflow as base
import test_courtyard_window as windows
import test_courtyard_rhino as rhino
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

LAYER='assembly_w58'
SPEC=(
    ((12235,2040,860,12295,3100,1895),2100,290,920,437.5),
    ((4880,8015,1245,6080,8075,2305),4940,1010/3,1305,450),
)


class CourtyardWindowFrame(unittest.TestCase):
    request=base.CourtyardWorkflow.request
    setUp=base.CourtyardWorkflow.setUp
    launch=base.CourtyardWorkflow.launch
    stop=staticmethod(base.CourtyardWorkflow.stop)
    call=base.CourtyardWorkflow.call
    reject=base.CourtyardWorkflow.reject
    snapshot=base.CourtyardWorkflow.snapshot
    create=windows.CourtyardWindow.create
    command=windows.CourtyardWindow.command
    reconstruct=rhino.CourtyardRhino.reconstruct
    rhino_download=rhino.CourtyardRhino.download

    def apply(self,at,revision,instruction):
        request={'revision':revision,'instruction':instruction}
        plan=self.call(at+'/chat/propose',request)
        return self.call(at+'/chat/apply',{**request,'proposal_token':plan['proposal_token']})

    def exact_solid(self,solid,i):
        ext,u,w,z,h=SPEC[i]
        x0,y0,_,x1,y1,_=ext
        expected=q.box(*ext)
        pane_boxes=[]
        for row in range(2):
            for col in range(3):
                a,b=u+col*(w+35),z+row*(h+40)
                pane=q.box(x0,a,b,x1,a+w,b+h) if i==0 else q.box(a,y0,b,a+w,y1,b+h)
                pane_boxes.append((a,b,a+w,b+h))
                expected=q.cut(expected,pane)
                self.assertAlmostEqual(q.common_volume(pane,solid),0,delta=1)
        self.assertTrue(v.close(q.bounds(solid),ext,.01))
        self.assertTrue(q.BRepCheck_Analyzer(solid,True).IsValid())
        exact=q.volume(expected)
        self.assertAlmostEqual(exact,(20151000,21780000)[i],delta=1)
        self.assertAlmostEqual(q.common_volume(expected,solid),exact,delta=1)
        self.assertAlmostEqual(abs(q.volume(solid)),exact,delta=1)
        return pane_boxes

    def ink(self,page,slab=0):
        pt=72/25.4
        k=pt/50
        return [[((x-45*pt)/k,(page.rect.height-52*pt-y)/k-slab) for x,y in path]
                for d in page.get_drawings() if d['fill'] and v.close(d['fill'],(.78,.59,.4),.004)
                for path in v.contours(d)]

    def check_pdf(self,at,i,d,panes):
        ext,*_=SPEC[i]
        x0,y0,z0,x1,y1,z1=ext
        catalog=self.call(at+'/drawings?revision=3')
        index={s['id']:j for j,s in enumerate(catalog['sheets'])}
        host='C402' if i==0 else 'C403'
        with fitz.open(stream=self.call(catalog['download_url']),filetype='pdf') as pdf:
            actual=[v.bounds(p) for p in self.ink(pdf[index['C101']])]
            plan=[(x0,a,x1,b) for a,b in ((2040,2100),(2390,2425),(2715,2750),(3040,3100))] if i==0 else []
            self.assertEqual(len(actual),len(plan))
            for box in plan:
                self.assertEqual(sum(v.close(a,box,.09) for a in actual),1)
            cut=[v.bounds(p) for p in self.ink(pdf[index['C301']],d[7])]
            expected=[(y0,a,y1,b) for a,b in ((1245,1305),(1755,1795),(2245,2305))] if i==1 else []
            self.assertEqual(len(cut),len(expected))
            for box in expected:
                self.assertEqual(sum(v.close(a,box,.09) for a in cut),1)
            page=pdf[index[host]]
            poly=self.ink(page,d[7])
            if i:
                panes=[(d[0]-b,z,d[0]-a,h) for a,z,b,h in panes]
            outer=(y0,z0,y1,z1) if not i else (d[0]-x1,z0,d[0]-x0,z1)
            for rect in (outer,*panes):
                self.assertEqual(sum(v.close(v.bounds(p),rect,.09) for p in poly),1)
            for a,b,c,e in panes:
                self.assertEqual(sum(v.contains(s,(a+c)/2,(b+e)/2) for s in poly)%2,0)
            self.assertEqual(sum(v.contains(s,outer[0]+30,outer[1]+30) for s in poly)%2,1)
            self.assertIn('no glazing',page.get_text().casefold())
            png=self.call(catalog['sheets'][index[host]]['preview_url'])
            self.assertEqual(fitz.Pixmap(png).samples,
                             page.get_pixmap(dpi=144,colorspace=fitz.csRGB,alpha=False).samples)

    def check_ifc(self,at,i):
        older,later=(q.ifcopenshell.file.from_string(self.call(at+f'/export/ifc?revision={rev}').decode('ascii')) for rev in (2,3))

        def tags(file):
            return {e.Tag:e.GlobalId for kind in ('IfcWall','IfcSlab','IfcOpeningElement') for e in file.by_type(kind)}

        self.assertEqual(tags(older),tags(later))
        self.assertEqual(len(later.by_type('IfcRelVoidsElement')),6)
        self.assertFalse(older.by_type('IfcRelFillsElement'))
        self.assertFalse(later.by_type('IfcWindow'))
        fill,=later.by_type('IfcRelFillsElement')
        proxy,=later.by_type('IfcBuildingElementProxy')
        self.assertEqual((proxy.Tag,proxy.PredefinedType),(LAYER,'USERDEFINED'))
        self.assertIn('no glazing',proxy.ObjectType.casefold())
        self.assertEqual((fill.RelatingOpeningElement.Tag,fill.RelatedBuildingElement.id()),('W58',proxy.id()))
        self.assertNotIn(proxy.GlobalId,tags(later).values())
        self.assertEqual(proxy.ObjectPlacement.PlacementRelTo.id(),fill.RelatingOpeningElement.ObjectPlacement.id())
        profile=proxy.Representation.Representations[0].Items[0].SweptArea
        self.assertEqual(len(profile.InnerCurves),6)
        self.exact_solid(q.read_brep(proxy,q.settings()),i)

    def test_frame_review_native_panes_and_cut_truth(self):
        self.launch()
        for i,((d,brief),w) in enumerate(zip(base.CASES,windows.WINDOWS)):
            p=self.create(brief)
            at='/api/projects/'+p['id']
            route=at+'/chat'
            aperture=self.apply(at,1,self.command(*w[:5]))
            prior=self.call(at+'/export/step')
            drawings=self.call(at+'/export/drawing-set')
            frozen=self.snapshot()
            req={'revision':2,'instruction':('Apply timber grid to W58' if i==0 else 'Give W58 a traditional timber grid')}
            offer=self.call(route+'/propose',req)
            self.assertFalse(offer['committed'])
            self.assertEqual((offer['operation']['type'],offer['preview']['layer_id']),('courtyard_window_frame_apply',LAYER))
            self.assertAlmostEqual(offer['preview']['change']['added_mm3'],(20151000,21780000)[i],delta=1)
            self.assertAlmostEqual(offer['preview']['change']['removed_mm3'],0,delta=1)
            apply={**req,'proposal_token':offer['proposal_token']}
            self.reject(route+'/apply',{**apply,'instruction':req['instruction']+' '},422)
            self.assertEqual(self.call(at+'/export/step'),prior)
            self.assertEqual(self.snapshot(),frozen)
            approved=self.call(route+'/apply',apply)
            self.assertEqual((approved['id'],approved['revision']),(p['id'],3))
            self.assertEqual(approved['model'],offer['preview']['model'])
            self.assertEqual(approved['model']['windows'],aperture['model']['windows'])
            self.reject(route+'/apply',apply,409)
            frozen=self.snapshot()
            before=read_step(prior,self.folder)
            after=read_step(self.call(at+'/export/step?revision=3'),self.folder)
            frame,=read_step(self.call(at+'/export/step?revision=3&layers='+LAYER),self.folder)
            panes=self.exact_solid(frame,i)
            self.assertEqual((len(before),len(after)),(20,21))
            for source in before:
                current,=[a for a in after if v.close(q.bounds(a),q.bounds(source),.01)]
                shared=q.common_volume(current,source)
                self.assertAlmostEqual(shared,q.volume(source),delta=1)
                self.assertAlmostEqual(shared,q.volume(current),delta=1)
                self.assertAlmostEqual(q.common_volume(frame,source),0,delta=1)
            if rhino.rh is not None:
                self.exact_solid(self.rhino_download(at,3,{LAYER})[LAYER],i)
            if q.ifcopenshell is not None:
                self.check_ifc(at,i)
            self.check_pdf(at,i,d,panes)
            self.assertEqual(self.call(at+'/export/drawing-set?revision=2'),drawings)
            self.assertEqual(self.call(at+'/export/step?revision=2'),prior)
            self.assertEqual(self.snapshot(),frozen)
            moved=self.apply(at,3,'Move the entrance to the '+('south' if i==0 else 'east')+' side')
            self.assertEqual(moved['revision'],4)
            self.assertEqual(moved['model']['window_assemblies'],approved['model']['window_assemblies'])
            reread,=read_step(self.call(at+'/export/step?revision=4&layers='+LAYER),self.folder)
            self.exact_solid(reread,i)
            if q.ifcopenshell is not None:
                records=[]
                for rev in (3,4):
                    file=q.ifcopenshell.file.from_string(self.call(at+f'/export/ifc?revision={rev}').decode('ascii'))
                    relation,=file.by_type('IfcRelFillsElement')
                    records.append((relation.GlobalId,relation.RelatedBuildingElement.GlobalId,
                                    relation.RelatingOpeningElement.GlobalId))
                self.assertEqual(records[0],records[1])
        p=self.create(base.CASES[0][1])
        at='/api/projects/'+p['id']
        self.apply(at,1,self.command(*windows.WINDOWS[0][:5]))
        self.call(at+'/rules',{'revision':2,'exterior_locked':True})
        frozen=self.snapshot()
        self.reject(at+'/chat/propose',{'revision':3,'instruction':'Apply timber grid to W58'},422)
        self.assertEqual(self.snapshot(),frozen)
