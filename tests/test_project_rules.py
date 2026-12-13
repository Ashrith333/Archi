"""Persisted rules keep exact exterior geometry unchanged across actions."""
import unittest

import test_project_chat as chat_tests
import test_ifc as cad
from test_dxf import read_step


class ProjectRules(unittest.TestCase):
    request=chat_tests.ProjectChatWorkflow.request
    setUp=chat_tests.ProjectChatWorkflow.setUp
    launch=chat_tests.ProjectChatWorkflow.launch
    stop=staticmethod(chat_tests.ProjectChatWorkflow.stop)
    call=chat_tests.ProjectChatWorkflow.call
    reject=chat_tests.ProjectChatWorkflow.reject
    snapshot=chat_tests.ProjectChatWorkflow.snapshot
    check_step=chat_tests.ProjectChatWorkflow.check_step

    def exact_exterior(self,at,a,b):
        suffix='&layers=south,north,east,west,slab'
        left=read_step(self.call(at+f'/export/step?revision={a}'+suffix),self.folder)
        right=read_step(self.call(at+f'/export/step?revision={b}'+suffix),self.folder)
        self.assertEqual(len(left),5)
        self.assertEqual(len(right),5)
        for old in left:
            twin,=[s for s in right if all(abs(x-y)<.01 for x,y in zip(cad.bounds(old),cad.bounds(s)))]
            shared=cad.common_volume(old,twin)
            self.assertAlmostEqual(cad.volume(old),shared,delta=1)
            self.assertAlmostEqual(cad.volume(twin),shared,delta=1)

    def check_rule(self,project,pid,revision,locked):
        self.assertEqual((project['id'],project['revision']),(pid,revision))
        self.assertIs(project['policy']['exterior_locked'],locked)

    def test_locked_exterior_survives_chat_restart_and_matching_restore(self):
        server=self.launch()
        project=self.call('/api/projects/from-brief',{'brief':chat_tests.BRIEF})
        pid=project['id']
        at='/api/projects/'+pid
        chat=at+'/chat'
        exterior={'opening':'D31','delta_mm':231.25,'revision':1}
        self.assertEqual(self.call(at+'/edit',exterior)['revision'],2)
        pre_lock={'revision':2,'instruction':'Move D31 99 mm east'}
        pending=self.call(chat+'/propose',pre_lock)
        before_lock=self.call(at)
        locked=self.call(at+'/rules',{'revision':2,'exterior_locked':True})
        self.check_rule(locked,pid,3,True)
        self.assertEqual(locked['model'],before_lock['model'])
        self.exact_exterior(at,2,3)
        self.check_rule(self.call(at+'?revision=2'),pid,2,False)
        saved=self.snapshot()
        self.reject(chat+'/apply',{**pre_lock,'proposal_token':pending['proposal_token']},409)
        self.reject(at+'/rules',{'revision':2,'exterior_locked':False},409)
        self.reject(at+'/rules',{'revision':3,'exterior_locked':'false'},422)
        self.reject(at+'/rules',{'revision':3,'exterior_locked':False,'extra':True},422)
        self.reject(at+'/rules',{'revision':3,'exterior_locked':True},422)
        self.reject(at+'/edit',{**exterior,'delta_mm':99,'revision':3},422)
        self.reject(at+'/plan',{**pre_lock,'revision':3},422)
        self.reject(chat+'/propose',{**pre_lock,'revision':3},422)
        self.reject(chat+'/apply',{**pre_lock,'revision':3,'proposal_token':pending['proposal_token']},422)
        self.reject(at+'/restore',{'revision':1},422)
        self.assertEqual(self.snapshot(),saved)

        partition={'id':'P76','axis':'y','start':914,'end':4087,'centerline':4712,
                   'thickness':149,'height':2719,'doorway':{'id':'D77','center':2134,'width':846,'height':2117}}
        added=self.call(at+'/partitions',{'revision':3,'partition':partition})
        self.check_rule(added,pid,4,True)
        move={'revision':4,'instruction':'Move D77 318.5 mm north'}
        review=self.call(chat+'/propose',move)
        self.assertEqual(review['preview']['layer_id'],'partition_p76')
        accepted=self.call(chat+'/apply',{**move,'proposal_token':review['proposal_token']})
        self.check_rule(accepted,pid,5,True)
        self.exact_exterior(at,3,5)
        diff=self.call(at+'/compare?from_revision=4&to_revision=5')
        row,=[r for r in diff['layers'] if r['status']=='modified']
        self.assertEqual(row['layer'],'partition_p76')
        for key in ('added_mm3','removed_mm3'):
            self.assertAlmostEqual(row[key],318.5*149*2117,delta=1)

        self.stop(server)
        self.launch()
        self.check_rule(self.call(at),pid,5,True)
        ctx=self.call(chat)['context']
        self.assertEqual((ctx['opening'],ctx['partition_id']),('D77','P76'))
        saved=self.snapshot()
        follow=self.call(chat+'/propose',{'revision':5,'instruction':'Move it another 45.5 mm north'})
        self.assertEqual(follow['operation']['to_mm'],2498)
        self.assertEqual(self.snapshot(),saved)
        self.reject(chat+'/propose',{**pre_lock,'revision':5},422)
        self.reject(at+'/restore',{'revision':1},422)
        self.assertEqual(self.snapshot(),saved)

        restored=self.call(at+'/restore',{'revision':2})
        self.check_rule(restored,pid,6,True)
        self.assertFalse(restored['model'].get('partitions'))
        self.assertIsNone(self.call(chat)['context'])
        self.check_step(at,6,2411.25)
        self.check_rule(self.call(at+'/rules',{'revision':6,'exterior_locked':False}),pid,7,False)
        self.exact_exterior(at,6,7)
        unlocked={'revision':7,'instruction':'Move D31 170 mm west'}
        new=self.call(chat+'/propose',unlocked)
        self.check_rule(self.call(chat+'/apply',{**unlocked,'proposal_token':new['proposal_token']}),pid,8,False)
        self.check_step(at,8,2241.25)
        self.check_step(at,1,2180)
        self.assertEqual(len(self.call('/api/projects')['projects']),1)

    def test_natural_language_rule_requires_a_review(self):
        self.launch()
        project=self.call('/api/projects/from-brief',{'brief':chat_tests.BRIEF})
        pid=project['id']
        route='/api/projects/'+pid+'/chat'
        request={'revision':1,'instruction':'Please keep the exterior unchanged.'}
        before=self.snapshot()
        self.reject(route+'/propose',{'revision':1,'instruction':'Maybe lock exterior or move D31'},422)
        proposal=self.call(route+'/propose',request)
        self.assertFalse(proposal['committed'])
        self.assertIsNone(proposal['preview'])
        self.assertEqual(proposal['operation']['type'],'rules_update')
        self.assertEqual(self.snapshot(),before)
        signed={**request,'proposal_token':proposal['proposal_token']}
        self.reject(route+'/apply',{**signed,'instruction':'Keep the exterior unchanged'},422)
        self.check_rule(self.call(route+'/apply',signed),pid,2,True)
        self.assertIsNone(self.call(route)['context'])
        self.reject(route+'/propose',{'revision':2,'instruction':'Unlock the exterior'},422)
        self.exact_exterior('/api/projects/'+pid,1,2)
