"""Independently reopen true courtyard vector plans, sections and elevations."""
import unittest

import fitz
import test_courtyard_workflow as forms
import test_framed_pdf as paths
import test_ifc as occ
from test_dxf import read_step

PT=72/25.4
WALL=(.22,.34,.38)
SLAB=(.84,.88,.9)
CANOPY=(.34,.52,.66)


class CourtyardDrawings(unittest.TestCase):
    request=forms.CourtyardWorkflow.request
    setUp=forms.CourtyardWorkflow.setUp
    launch=forms.CourtyardWorkflow.launch
    stop=staticmethod(forms.CourtyardWorkflow.stop)
    call=forms.CourtyardWorkflow.call
    reject=forms.CourtyardWorkflow.reject
    snapshot=forms.CourtyardWorkflow.snapshot

    def ink(self,page,color,n,z_floor=0):
        k=PT/n
        return [[((x-45*PT)/k,(page.rect.height-52*PT-y)/k+z_floor)
                 for x,y in ring] for d in page.get_drawings() if d['fill'] is not None
                and paths.close(d['fill'],color,.004) for ring in paths.contours(d)]

    def polygons_match(self,have,want):
        self.assertEqual(len(have),len(want))
        for target in want:
            x0,y0,x1,y1=paths.bounds(target)
            matches=[a for a in have if paths.close(paths.bounds(a),(x0,y0,x1,y1),.13)]
            self.assertEqual(len(matches),1,(paths.bounds(target),list(map(paths.bounds,have))))
            self.assertAlmostEqual(paths.area(matches[0]),paths.area(target),
                                   delta=max(40,.012*((x1-x0)+(y1-y0))))

    def occupied(self,loops,u,v):
        return any(paths.contains(r,u,v) for r in loops)

    def render(self,at,pid,revision,d,n,entry):
        L,D,C,E,w,t,h,s,rt,rh,dw,dh,_=d
        rev=f'?revision={revision}'
        catalog=self.call(at+'/drawings'+rev)
        ids=['C101','C301','C302','C401']+(['C402'] if entry!='south' else [])
        self.assertEqual((catalog['paper'],catalog['scale'],catalog['revision']),('A3',f'1:{n}',revision))
        self.assertEqual([q['id'] for q in catalog['sheets']],ids)
        self.assertEqual(catalog['download_url'],at+'/export/drawing-set'+rev)
        result=self.call(at+'/chat/propose',{'revision':revision,'instruction':'Create dimensioned drawings'})
        self.assertEqual((result['kind'],result['id'],result['committed']),('drawing_set',pid,False))
        self.assertEqual(result['artifact']['sheet_count'],len(ids))
        self.assertEqual(result['artifact']['url'],catalog['download_url'])
        self.assertNotIn('proposal_token',result)
        raw=self.call(catalog['download_url'])
        with fitz.open(stream=raw,filetype='pdf') as pdf:
            self.assertEqual(len(pdf),len(ids))
            for ident,page in zip(ids,pdf):
                self.assertIn(ident,page.get_text())
                self.assertIn(f'1:{n}',page.get_text())
                self.assertAlmostEqual(page.rect.width/PT,420,delta=.01)
                self.assertAlmostEqual(page.rect.height/PT,297,delta=.01)
                self.assertEqual(page.get_images(),[])
            plan=pdf[0]
            wall=self.ink(plan,WALL,n)
            P,Q=C+2*w,E+2*w
            expected=2*t*(L+D)-4*t*t+(P+2*t)*(Q+2*t)-P*Q+2*(L-P-4*t)*t-5*dw*t
            self.assertAlmostEqual(sum(map(paths.area,wall)),expected,delta=700 if n==200 else 350)
            self.assertAlmostEqual(max(x for p in wall for x,_ in p)-min(x for p in wall for x,_ in p),L,delta=.13)
            self.assertAlmostEqual(max(y for p in wall for _,y in p)-min(y for p in wall for _,y in p),D,delta=.13)
            zcut=self.call(at+f'/section?axis=z&coordinate_mm=1000&revision={revision}')
            self.polygons_match(wall,[q['points_mm'] for q in zcut['paths'] if q['role']=='outer'])
            self.assertFalse(self.occupied(wall,L/2,D/2))
            canopy_projection=[q for q in plan.get_drawings() if q['fill'] is None and q.get('color')
                               and paths.close(q['color'],CANOPY,.004)
                               and (q.get('dashes') or '').partition('[')[2].partition(']')[0].strip()]
            self.assertTrue(canopy_projection)
            for page,axis,center,extent,court in ((pdf[1],'x',L/2,D,E),(pdf[2],'y',D/2,L,C)):
                native=self.call(at+f'/section?axis={axis}&coordinate_mm={center}&revision={revision}')
                grouped=(('floor_',SLAB),('canopy_',CANOPY),('wall',WALL))
                for category,color in grouped:
                    true=[q['points_mm'] for q in native['paths'] if q['role']=='outer' and
                          (q['layer'].startswith(category) if category!='wall' else
                           not q['layer'].startswith(('floor_','canopy_')))]
                    self.polygons_match(self.ink(page,color,n,-s),true)
                for color,level,area in ((SLAB,-s/2,(extent-court)*s),(CANOPY,rh+rt/2,2*w*rt)):
                    loops=self.ink(page,color,n,-s)
                    self.assertAlmostEqual(sum(map(paths.area,loops)),area,delta=220 if n==200 else 90)
                    self.assertFalse(self.occupied(loops,extent/2,level))
                    self.assertTrue(self.occupied(loops,(extent-court)/2-w/2,level))
                    self.assertTrue(self.occupied(loops,(extent+court)/2+w/2,level))
            for index,side in enumerate(['south']+([entry] if entry!='south' else []),3):
                elevation=self.ink(pdf[index],WALL,n,-s)
                span=L if side in ('north','south') else D
                self.assertAlmostEqual(sum(map(paths.area,elevation)),span*h-(dw*dh if side==entry else 0),delta=300)
                self.assertEqual(self.occupied(elevation,span/2,dh/2),side!=entry)
                self.assertTrue(self.occupied(elevation,span/2,(dh+h)/2))
            png=self.call(catalog['sheets'][-1]['preview_url'])
            expected=pdf[-1].get_pixmap(dpi=144,colorspace=fitz.csRGB,alpha=False)
            self.assertEqual(fitz.Pixmap(png).samples,expected.samples)
        return raw

    def test_scaled_true_plan_sections_and_actual_entrance_move(self):
        self.launch()
        for index,((d,brief),new,n) in enumerate(zip(forms.CASES,('north','south'),(50,100))):
            if index:
                d=(19000,13700,*d[2:])
                brief=brief.replace('1126 cm east-west by 8.12 m north-south','19 m east-west by 13.7 m north-south')
            offer=self.call('/api/brief/preview',{'brief':brief})
            p=self.call('/api/projects/from-brief',{'brief':brief,'review_token':offer['review_token']})
            at='/api/projects/'+p['id']
            before=self.snapshot()
            original=self.render(at,p['id'],1,d,n,d[-1])
            for fmt in ('pdf','ifc','3dm','dxf','dxf-model'):
                self.reject(at+'/export/'+fmt,None,422)
            self.assertEqual(self.snapshot(),before)

            edit={'revision':1,'instruction':f'Move the entrance to the {new} side'}
            proposal=self.call(at+'/chat/propose',edit)
            self.assertEqual(self.call(at+'/chat/apply',{**edit,'proposal_token':proposal['proposal_token']})['revision'],2)
            before=self.snapshot()
            self.render(at,p['id'],2,d,n,new)
            self.assertEqual(self.call(at+'/export/drawing-set?revision=1'),original)
            if new=='south':
                self.reject(at+'/drawings/C402?revision=2',None,404)
            self.reject(at+'/export/drawing-set?revision=2&layers=outside_south',None,422)
            L,D,_,_,_,t,_,_,_,_,dw,dh,_=d
            for revision in (1,2):
                body=read_step(self.call(at+f'/export/step?revision={revision}&layers=outside_{new}'),self.folder)
                wall,=body
                y0,y1=(D-t,D) if new=='north' else (0,t)
                aperture=occ.box((L-dw)/2,y0,0,(L+dw)/2,y1,dh)
                self.assertAlmostEqual(occ.common_volume(wall,aperture),dw*t*dh if revision==1 else 0,delta=1)
            self.assertEqual(self.snapshot(),before)

    def test_large_model_uses_real_one_to_two_hundred_scale(self):
        self.launch()
        d,brief=forms.CASES[1]
        d=(27000,25000,*d[2:])
        brief=brief.replace('1126 cm east-west by 8.12 m north-south','27 m east-west by 25 m north-south')
        offer=self.call('/api/brief/preview',{'brief':brief})
        p=self.call('/api/projects/from-brief',{'brief':brief,'review_token':offer['review_token']})
        at='/api/projects/'+p['id']
        before=self.snapshot()
        self.render(at,p['id'],1,d,200,'west')
        self.assertEqual(self.snapshot(),before)
