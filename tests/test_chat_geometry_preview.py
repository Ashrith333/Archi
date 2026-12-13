"""Read-only native chat preview is the one changed layer and matches approval."""
import math
import unittest

import test_project_chat as chat_tests


class ChatGeometryPreview(unittest.TestCase):
    request=chat_tests.ProjectChatWorkflow.request
    setUp=chat_tests.ProjectChatWorkflow.setUp
    launch=chat_tests.ProjectChatWorkflow.launch
    stop=staticmethod(chat_tests.ProjectChatWorkflow.stop)
    call=chat_tests.ProjectChatWorkflow.call
    reject=chat_tests.ProjectChatWorkflow.reject
    snapshot=chat_tests.ProjectChatWorkflow.snapshot

    def layer(self,mesh,layer):
        row,=[r for r in mesh if r['layer']==layer]
        return row

    def check_preview(self,payload,revision,layer,lo,hi,z,jamb,t,h,delta):
        self.assertFalse(payload['committed'])
        p=payload['preview']
        self.assertEqual((p['base_revision'],p['layer_id'],p['units']),(revision,layer,'mm'))
        m=p['mesh']
        self.assertEqual((m['layer'],m['name']),(layer,layer))
        vertices,faces=m['vertices'],m['triangles']
        self.assertTrue(vertices and faces)
        self.assertTrue(all(len(v)==3 and all(math.isfinite(n) for n in v) for v in vertices))
        self.assertTrue(all(len(f)==len(set(f))==3 and all(type(i) is int and 0<=i<len(vertices) for i in f)
                            for f in faces))
        axis,normal=(0,1) if layer=='south' else (1,0)
        xs={round(v[axis],6) for v in vertices if abs(v[2]-z)<1e-6}
        self.assertEqual(xs,{lo,hi})
        for station in (lo,hi):
            self.assertEqual({round(v[normal],6) for v in vertices
                              if abs(v[axis]-station)<1e-6 and abs(v[2]-z)<1e-6},set(jamb))
        c=p['change']
        self.assertEqual((c['status'],c['method']),('modified','occt_symmetric_boolean_difference'))
        self.assertGreater(c['tolerance_mm3'],0)
        for key in ('added_mm3','removed_mm3'):
            self.assertAlmostEqual(c[key],abs(delta)*t*h,delta=1)
        self.assertAlmostEqual(c['net_mm3'],0,delta=1)
        self.assertAlmostEqual(c['before_mm3'],c['after_mm3'],delta=1)
        return m

    def test_native_layer_preview_before_approval_for_exterior_and_partition(self):
        self.launch()
        project=self.call('/api/projects/from-brief',{'brief':chat_tests.BRIEF})
        at='/api/projects/'+project['id']
        route=at+'/chat'
        for i,(layer,mark,mm,direction,center,width,thickness,height,span) in enumerate((
                ('south','D31',263.5,'east',2180,912,217,2065,(0,217)),
                ('partition_p51','D52',183.25,'north',2165,874,132,2112,(4834,4966))),1):
            if i==2:
                part={'id':'P51','axis':'y','start':1034,'end':3975,'centerline':4900,
                      'thickness':132,'height':2704,'doorway':{'id':'D52','center':2165,'width':874,'height':2112}}
                self.call(at+'/partitions',{'revision':2,'partition':part})
            rev=2*i-1
            old=self.snapshot()
            old_mesh=self.call(at+'/export/mesh')
            old_step=self.call(at+'/export/step')
            old_history=self.call(at+'/history')
            old_chat=self.call(route)
            dropped={'revision':rev,'instruction':f'Move {mark} 91 mm {direction}'}
            discarded=self.call(route+'/propose',dropped)
            request={'revision':rev,'instruction':f'Move {mark} {mm} mm {direction}'}
            intended=self.call(route+'/propose',request)
            current=center+mm
            candidate=self.check_preview(intended,rev,layer,current-width/2,current+width/2,
                                         height,span,thickness,height,mm)
            self.assertNotEqual(candidate,self.layer(old_mesh,layer))
            self.reject(route+'/apply',{**request,'proposal_token':discarded['proposal_token']},422)
            self.assertEqual(self.call(at+'/export/mesh'),old_mesh)
            self.assertEqual(self.call(at+'/export/step'),old_step)
            self.assertEqual(self.call(at+'/history'),old_history)
            self.assertEqual(self.call(route),old_chat)
            self.assertEqual(self.snapshot(),old)
            approved=self.call(route+'/apply',{**request,'proposal_token':intended['proposal_token']})
            self.assertEqual(approved['revision'],rev+1)
            new_mesh=self.call(at+'/export/mesh')
            self.assertEqual(self.layer(new_mesh,layer),candidate)
            self.assertCountEqual([r for r in old_mesh if r['layer']!=layer],
                                  [r for r in new_mesh if r['layer']!=layer])
            self.assertEqual(self.call(at+f'/export/mesh?revision={rev}'),old_mesh)
            self.assertEqual(self.call(at+f'/export/step?revision={rev}'),old_step)
            now=self.snapshot()
            self.reject(route+'/apply',{**dropped,'proposal_token':discarded['proposal_token']},409)
            self.reject(route+'/propose',dropped,409)
            self.reject(route+'/propose',{'revision':rev+1,
                        'instruction':f'Move {mark} 99 m {direction}'},422)
            self.assertEqual(self.snapshot(),now)
