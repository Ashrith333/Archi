"""Multitarget chat moves are previewed precisely and committed atomically."""
import unittest
import fitz
import test_project_chat as chat_tests
import test_dimensioned_drawing_set as drawings
import test_ifc as geom
from test_dxf import read_step

BRIEF=('Rectangular shell 8.63 m by 5.70 m; walls 203 mm thick and 3.07 m high; slab 181 mm thick; '
       'Door D35 on north wall, center 5.59 m, width 920 mm, height 2140 mm, sill 0 mm; '
       'Window W13 on north wall, center 1.51 m, width 800 mm, height 1190 mm, sill 820 mm; '
       'Window W24 on north wall, center 3.87 m, width 1120 mm, height 1050 mm, sill 920 mm; '
       'Window W36 on east wall, center 3.20 m, width 1010 mm, height 1088 mm, sill 810 mm')
CONTEXT=dict(approach_side='north',approach_basis='user_confirmed',occupants=4,measurement_basis='concept')


class GroupedChatWindows(unittest.TestCase):
    request=chat_tests.ProjectChatWorkflow.request
    setUp=chat_tests.ProjectChatWorkflow.setUp
    launch=chat_tests.ProjectChatWorkflow.launch
    stop=staticmethod(chat_tests.ProjectChatWorkflow.stop)
    call=chat_tests.ProjectChatWorkflow.call
    reject=chat_tests.ProjectChatWorkflow.reject
    snapshot=chat_tests.ProjectChatWorkflow.snapshot

    def window_truth(self,d):
        return ((1110+d,1910+d,820,2010),(3310+d,4430+d,920,1970),(5130,6050,0,2140))

    def exact_north(self,at,r,d):
        raw=self.call(at+f'/export/step?revision={r}&layers=north')
        wall,=read_step(raw,self.folder)
        target=geom.box(0,5497,0,8630,5700,3070)
        for lo,hi,z0,z1 in self.window_truth(d):
            aperture=geom.box(lo,5497,z0,hi,5700,z1)
            target=geom.cut(target,aperture)
            self.assertAlmostEqual(geom.common_volume(wall,aperture),0,delta=1)
        shared=geom.common_volume(wall,target)
        self.assertAlmostEqual(shared,geom.volume(wall),delta=1)
        self.assertAlmostEqual(shared,geom.volume(target),delta=1)

    def drawn_north(self,at,r,d):
        raw=self.call(at+f'/export/drawing-set?revision={r}')
        with fitz.open(stream=raw,filetype='pdf') as pdf:
            page=pdf[2]
            self.assertIn('North elevation',page.get_text())
            k=drawings.K
            rects=[]
            for p in page.get_drawings():
                if p['fill'] is not None: continue
                for item in p['items']:
                    if item[0]!='re': continue
                    q=item[1]
                    rects.append(((q.x0-112)/k,(page.rect.height-230-q.y1)/k,
                                  (q.x1-112)/k,(page.rect.height-230-q.y0)/k))
            for lo,hi,z0,z1 in self.window_truth(d):
                target=(8630-hi,z0,8630-lo,z1)
                self.assertEqual(sum(all(abs(x-y)<.02 for x,y in zip(rect,target)) for rect in rects),1)

    def test_move_as_single_exact_operation_and_followup(self):
        self.launch()
        first=self.call('/api/projects/from-brief',{'brief':BRIEF})
        twin=self.call('/api/projects/from-brief',{'brief':BRIEF})
        pid=first['id'];at='/api/projects/'+pid;other='/api/projects/'+twin['id']
        for project in (at,other):
            self.assertEqual(self.call(project+'/context',{'revision':1,'context':CONTEXT})['revision'],2)
        chat=at+'/chat'
        initial=self.snapshot()
        initial_pdf=self.call(at+'/export/drawing-set')
        initial_step=self.call(at+'/export/step')
        initial_history=self.call(at+'/history')
        for bad in ('Move the windows on the north wall 800 mm east',
                    'Move the windows on the north wall 1150 mm west',
                    'Move the windows on the north wall 150 mm north',
                    'Move the windows on the south wall 150 mm east',
                    'Move them another 50 mm east'):
            self.reject(chat+'/propose',{'revision':2,'instruction':bad},422)
        request={'revision':2,'instruction':'Move the windows on the north wall 150 mm east'}
        proposed=self.call(chat+'/propose',request)
        self.assertFalse(proposed['committed'])
        self.assertEqual(proposed['operation']['type'],'window_group_shift')
        self.assertEqual(proposed['operation']['wall'],'north')
        self.assertEqual(proposed['operation']['members'],[
            {'opening':'W13','from_mm':1510,'to_mm':1660},
            {'opening':'W24','from_mm':3870,'to_mm':4020}])
        self.assertEqual(proposed['preview']['layer_id'],'north')
        for word in ('added_mm3','removed_mm3'):
            self.assertAlmostEqual(proposed['preview']['change'][word],150*203*(1190+1050),delta=1)
        token={**request,'proposal_token':proposed['proposal_token']}
        self.reject(other+'/chat/apply',token,422)
        self.assertEqual(self.call(at+'/history'),initial_history)
        self.assertEqual(self.call(at+'/export/drawing-set'),initial_pdf)
        self.assertEqual(self.call(at+'/export/step'),initial_step)
        self.assertEqual(self.snapshot(),initial)
        approved=self.call(chat+'/apply',token)
        self.assertEqual((approved['id'],approved['revision']),(pid,3))
        self.reject(chat+'/apply',token,409)
        old_mesh=self.call(at+'/export/mesh?revision=2')
        new_mesh=self.call(at+'/export/mesh?revision=3')
        self.assertCountEqual([x for x in old_mesh if x['layer']!='north'],[x for x in new_mesh if x['layer']!='north'])
        self.assertEqual(next(x for x in new_mesh if x['layer']=='north'),proposed['preview']['mesh'])
        self.assertEqual(self.call(chat)['context'],{'kind':'window_group','wall':'north','axis':'x',
                                                     'openings':['W13','W24'],'source_revision':3})
        diff=self.call(at+'/compare?from_revision=2&to_revision=3')
        self.assertEqual([x['layer'] for x in diff['layers'] if x['status']=='modified'],['north'])
        for key in ('added_mm3','removed_mm3'):
            self.assertAlmostEqual(diff['totals'][key],150*203*(1190+1050),delta=1)
        follow={'revision':3,'instruction':'Move them another 50 mm east'}
        p2=self.call(chat+'/propose',follow)
        self.assertEqual(self.call(chat+'/apply',{**follow,'proposal_token':p2['proposal_token']})['revision'],4)
        for r,d in ((2,0),(3,150),(4,200)):
            self.exact_north(at,r,d)
            self.drawn_north(at,r,d)
        locked=self.call(at+'/rules',{'revision':4,'exterior_locked':True})
        self.assertEqual(locked['revision'],5)
        before=self.snapshot()
        self.reject(chat+'/propose',{**request,'revision':5},422)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.call(other)['revision'],2)
