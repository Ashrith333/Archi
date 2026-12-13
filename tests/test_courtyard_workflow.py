"""Independent approval, storage and CAD handoff for the courtyard schema."""
from itertools import combinations
import unittest

import test_ifc as occ
import test_partitions as parts
import test_project_chat as chats
from test_dxf import read_step
from test_layer_exports import rhino3dm
from test_ifc import ifcopenshell

CASES=(
    ((12340,8180,3840,2380,1120,182,2920,166,127,2700,832,2070,'east'),
     'Courtyard concept 12.34 m east-west by 818 cm north-south; open court 3.84 m by 2380 mm; '
     'covered walk 112 cm clear; walls 182 mm thick and 2.92 m high; floor slab 166 mm thick; '
     'canopy 127 mm thick, underside 2.7 m; rooms north Loom Studio, east Morning Table, '
     'south Music Room, west Print Archive; entrance east; doors 832 mm wide and 207 cm high.'),
    ((11260,8120,3060,2880,930,166,2810,151,133,2570,796,2025,'west'),
     'Courtyard concept 1126 cm east-west by 8.12 m north-south; open court 306 cm by 2.88 m; '
     'covered walk 930 mm clear; walls 16.6 cm thick and 281 cm high; floor slab 151 mm thick; '
     'canopy 13.3 cm thick, underside 2570 mm; rooms north North Workshop, east Shared Table, '
     'south Everyday Room, west Entry Gallery; entrance west; doors 796 mm wide and 202.5 cm high.'),
)
SIDES={'north','south','east','west'}


class CourtyardWorkflow(unittest.TestCase):
    request=chats.ProjectChatWorkflow.request
    setUp=chats.ProjectChatWorkflow.setUp
    launch=chats.ProjectChatWorkflow.launch
    stop=staticmethod(chats.ProjectChatWorkflow.stop)
    call=chats.ProjectChatWorkflow.call
    reject=chats.ProjectChatWorkflow.reject
    snapshot=chats.ProjectChatWorkflow.snapshot
    glb_vertices=parts.PartitionQA.glb_vertices

    def exact_cad(self,at,dims):
        L,D,C,E,w,t,h,s,rt,rh,dw,dh,entry=dims
        bodies=read_step(self.call(at+'/export/step?revision=1'),self.folder)
        self.assertEqual(len(bodies),20)
        self.assertTrue(all(occ.BRepCheck_Analyzer(p,True).IsValid() and occ.volume(p)>0 for p in bodies))
        self.assertTrue(all(occ.common_volume(p,q)<1e-4 for p,q in combinations(bodies,2)))
        x,y,X,Y=(L-C)/2,(D-E)/2,(L+C)/2,(D+E)/2
        floor=[p for p in bodies if abs(occ.bounds(p)[2]+s)<.01]
        roof=[p for p in bodies if abs(occ.bounds(p)[2]-rh)<.01]
        plan=occ.box(x,y,-s,X,Y,h)
        self.assertTrue(all(occ.common_volume(p,plan)<1e-4 for p in bodies))
        for found,prism,void,v in (
                (floor,occ.box(0,0,-s,L,D,0),occ.box(x,y,-s-1,X,Y,1),(L*D-C*E)*s),
                (roof,occ.box(x-w,y-w,rh,X+w,Y+w,rh+rt),occ.box(x,y,rh-1,X,Y,rh+rt+1),
                 ((C+2*w)*(E+2*w)-C*E)*rt)):
            expected=occ.cut(prism,void)
            self.assertEqual(len(found),4)
            self.assertAlmostEqual(sum(map(occ.volume,found)),v,delta=1)
            self.assertAlmostEqual(sum(occ.common_volume(a,expected) for a in found),v,delta=1)

        def clear(a,b):
            self.assertTrue(a[0]==b[0] or a[1]==b[1])
            sweep=occ.box(min(a[0],b[0])-180,min(a[1],b[1])-180,10,
                          max(a[0],b[0])+180,max(a[1],b[1])+180,1810)
            self.assertAlmostEqual(sum(occ.common_volume(p,sweep) for p in bodies),0,delta=.01)

        def solid(p):
            u,v,z=p
            cube=occ.box(u-10,v-10,z-10,u+10,v+10,z+10)
            self.assertAlmostEqual(sum(occ.common_volume(q,cube) for q in bodies),8000,delta=1)

        a,b,A,B=x-w/2,y-w/2,X+w/2,Y+w/2
        loop=((a,b),(A,b),(A,B),(a,B),(a,b))
        for p,q in zip(loop,loop[1:]):
            clear(p,q)
        for r,sign,horiz in ((B,1,True),(b,-1,True),(A,1,False),(a,-1,False)):
            c=L/2 if horiz else D/2
            axis=(lambda u,n:(u,n)) if horiz else (lambda u,n:(n,u))
            middle=r+sign*(w/2+t/2)
            clear(axis(c,r),axis(c,middle+sign*(t/2+280)))
            solid((*axis(c+dw/2+31,middle),1000))
            solid((*axis(c,middle),dh+80))
        ext=L if entry=='east' else 0
        sign=1 if entry=='east' else -1
        clear((A if entry=='east' else a,D/2),(ext+sign*260,D/2))
        solid((ext-sign*t/2,D/2+dw/2+31,1000))
        for side,p in {'north':(L/2,D-t/2),'south':(L/2,t/2),'east':(L-t/2,D/2),'west':(t/2,D/2)}.items():
            if side!=entry:
                solid((*p,1000))
        glb=self.glb_vertices(self.call(at+'/export/glb?revision=1'))
        self.assertEqual(len(glb),20)
        self.assertTrue({f'{family}_{side}' for family in ('floor','canopy') for side in SIDES}<=set(glb))
        actual=[tuple(fn(p[i] for p in vect) for fn in (min,max) for i in range(3)) for vect in glb.values()]
        for cad in bodies:
            self.assertEqual(sum(all(abs(x-y)<.02 for x,y in zip(occ.bounds(cad),z)) for z in actual),1)
        for axis,dimension,court,center in (('x',D,E,L/2),('y',L,C,D/2)):
            section=self.call(at+f'/section?axis={axis}&coordinate_mm={center}&revision=1')
            self.assertEqual(section['source_revision'],1)
            area=section['layer_area_mm2']
            self.assertAlmostEqual(sum(v for k,v in area.items() if k.startswith('floor_')),(dimension-court)*s,delta=.01)
            self.assertAlmostEqual(sum(v for k,v in area.items() if k.startswith('canopy_')),2*w*rt,delta=.01)
            for path in section['paths']:
                if not path['layer'].startswith(('floor_','canopy_')):
                    continue
                values=[p[0] for p in path['points_mm']]
                self.assertTrue(max(values)<=(dimension-court)/2+.01 or min(values)>=(dimension+court)/2-.01)

    def test_review_reopen_and_unsupported_routes_on_two_metric_cases(self):
        server=self.launch()
        pending=[]
        projects=[]
        for dims,brief in CASES:
            before=self.snapshot()
            bad=(brief.replace('covered walk','open walk'),brief+' second storey',brief.replace('doors ','windows '))
            for b in bad:
                self.reject('/api/brief/preview',{'brief':b},422)
                self.reject('/api/projects/from-brief',{'brief':b},422)
            self.reject('/api/projects/from-brief',{'brief':brief},422)
            review=self.call('/api/brief/preview',{'brief':brief})
            self.assertEqual(review['kind'],'courtyard_review')
            self.assertEqual(review['model']['schema'],'courtyard-ring-v1')
            self.assertEqual(review['model']['input']['entry_side'],dims[-1])
            self.assertEqual(len(review['model']['rooms']),4)
            self.assertEqual(len(review['model']['portals']),5)
            self.assertTrue(review['model']['court']['open_to_sky'])
            self.assertFalse(review['model']['court']['has_floor_slab'])
            self.assertEqual(len(review['model']['circulation']['bands']),4)
            approval={'brief':brief,'review_token':review['review_token']}
            self.reject('/api/projects/from-brief',{**approval,'brief':' '+brief},422)
            self.assertEqual(self.snapshot(),before)
            created=self.call('/api/projects/from-brief',approval)
            self.assertEqual(created['revision'],1)
            self.assertEqual(created['model'],review['model'])
            expected_formats=['step','glb','drawing-set','dxf','archi-snapshot']+(['3dm'] if rhino3dm else [])+(['ifc'] if ifcopenshell else [])
            self.assertCountEqual(created['export_formats'],expected_formats)
            saved=self.snapshot()
            self.assertEqual(self.call('/api/projects/from-brief',approval)['id'],created['id'])
            self.assertEqual(self.snapshot(),saved)
            at='/api/projects/'+created['id']
            for fmt in ('pdf','dxf-model'):
                self.reject(at+'/export/'+fmt,None,422)
            self.assertEqual(self.call(at+'/drawings?revision=1')['revision'],1)
            for suffix,data in (('/edit',{'revision':1,'opening':'D01','delta_mm':120}),
                                ('/plan',{'revision':1,'instruction':'Move D01 120 mm east'}),
                                ('/chat/propose',{'revision':1,'instruction':'Move D01 120 mm east'}),
                                ('/restore',{'revision':1}),
                                ('/partitions',{'revision':1,'partition':{}})):
                self.reject(at+suffix,data,422)
            self.assertEqual(self.snapshot(),saved)
            projects.append((created,at,dims))
            pending.append(approval)
        legacy=self.call('/api/projects/from-brief',{'brief':chats.BRIEF})
        old_at='/api/projects/'+legacy['id']
        self.assertTrue(self.call(old_at+'/export/pdf').startswith(b'%PDF-'))
        self.assertEqual(len(read_step(self.call(old_at+'/export/step'),self.folder)),5)
        self.stop(server)
        self.launch()
        saved=self.snapshot()
        for approval in pending:
            self.reject('/api/projects/from-brief',approval,422)
        for record,at,dims in projects:
            reopened=self.call(at+'?revision=1')
            self.assertEqual((reopened['id'],reopened['revision'],reopened['model']),
                             (record['id'],1,record['model']))
            self.assertEqual(self.call(at+'/history')['current_revision'],1)
            self.exact_cad(at,dims)
        self.assertEqual(len(self.call('/api/projects')['projects']),3)
        self.assertEqual(self.snapshot(),saved)
        combined=''.join(p.read_text() for p in self.store.rglob('revision.json'))
        for approval in pending:
            for private in approval.values():
                self.assertNotIn(private,combined)
