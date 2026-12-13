"""Project brief metadata is persistent, scoped and represented in drawings."""
import unittest

import fitz
import test_project_chat as chat_tests
import test_project_rules as rules_tests

DEFAULT={'approach_side':None,'approach_basis':'unknown','occupants':None,'measurement_basis':'concept'}
ASSUMED={'approach_side':'north','approach_basis':'assumed','occupants':4,'measurement_basis':'user_reference'}
CONFIRMED={'approach_side':'west','approach_basis':'user_confirmed','occupants':6,'measurement_basis':'concept'}


class DesignContext(unittest.TestCase):
    request=chat_tests.ProjectChatWorkflow.request
    setUp=chat_tests.ProjectChatWorkflow.setUp
    launch=chat_tests.ProjectChatWorkflow.launch
    stop=staticmethod(chat_tests.ProjectChatWorkflow.stop)
    call=chat_tests.ProjectChatWorkflow.call
    reject=chat_tests.ProjectChatWorkflow.reject
    snapshot=chat_tests.ProjectChatWorkflow.snapshot
    check_step=chat_tests.ProjectChatWorkflow.check_step
    exact_exterior=rules_tests.ProjectRules.exact_exterior

    def check_context(self,route,pid,revision,context):
        result=self.call(route)
        self.assertEqual((result['id'],result['revision']),(pid,revision))
        self.assertEqual(result['design_context'],context)
        checks=result['open_checks']
        self.assertTrue(all(r['status']=='needs_verification' and r['id'] and r['summary'] for r in checks))
        self.assertEqual(len({r['id'] for r in checks}),len(checks))
        return result

    def printed(self,at,revision):
        raw=self.call(at+f'/export/pdf?revision={revision}')
        with fitz.open(stream=raw,filetype='pdf') as pdf:
            self.assertEqual(len(pdf),2)
            page=pdf[0]
            text=' '.join(page.get_text().casefold().split())
            self.assertIn('1:50',text)
            self.assertIn('not construction documents',text)
            vectors=sorted(tuple(round(v,4) for v in d['rect']) for d in page.get_drawings()
                           if d['fill'] and all(abs(x-y)<.002 for x,y in zip(d['fill'],(.79,.84,.84))))
            self.assertGreaterEqual(len(vectors),5)
            self.assertAlmostEqual(max(v[2]-v[0] for v in vectors),8150*72/25.4/50,delta=.01)
            return text,vectors

    def test_context_roundtrip_isolation_revision_and_geometry_invariance(self):
        service=self.launch()
        pa=self.call('/api/projects/from-brief',{'brief':chat_tests.BRIEF})
        pb=self.call('/api/projects/from-brief',{'brief':chat_tests.BRIEF})
        pid,other=pa['id'],pb['id']
        at='/api/projects/'+pid
        alternate='/api/projects/'+other
        route=at+'/context'
        self.check_context(route,pid,1,DEFAULT)
        default_text,baseline_drawn=self.printed(at,1)
        original=self.snapshot()
        cases=(dict(ASSUMED,approach_side=None),dict(ASSUMED,approach_basis='unknown'),
               dict(ASSUMED,approach_side='north-east'),dict(ASSUMED,occupants=True),
               dict(ASSUMED,occupants=0),dict(ASSUMED,occupants=51),dict(ASSUMED,occupants=1.5),
               dict(ASSUMED,measurement_basis='survey certified'),dict(ASSUMED,raw_site_notes='PRIVATE-CONTROL'),
               {k:v for k,v in ASSUMED.items() if k!='occupants'},DEFAULT)
        for context in cases:
            with self.subTest(context=context):
                self.reject(route,{'revision':1,'context':context},422)
        self.reject(route,{'revision':1,'context':ASSUMED,'override':True},422)
        self.reject(route,{'revision':2,'context':ASSUMED},409)
        self.reject(route+'?revision=1&revision=1',None,422)
        self.reject(route+'?revision=2',None,404)
        self.assertEqual(self.snapshot(),original)
        result=self.call(route,{'revision':1,'context':ASSUMED})
        self.assertEqual((result['id'],result['revision']),(pid,2))
        self.assertEqual(result['operation']['type'],'design_context_update')
        self.assertEqual(result['design_context'],ASSUMED)
        self.assertEqual(result['model'],pa['model'])
        self.check_context(alternate+'/context',other,1,DEFAULT)
        self.check_context(route+'?revision=1',pid,1,DEFAULT)
        self.exact_exterior(at,1,2)
        assumed_text,assumed_drawn=self.printed(at,2)
        self.assertEqual(assumed_drawn,baseline_drawn)
        self.assertNotEqual(assumed_text,default_text)
        self.assertIn('assumed',assumed_text)
        self.assertIn('north',assumed_text)
        self.assertIn('user reference',assumed_text.replace('-',' '))
        self.assertIn('not independently verified',assumed_text)
        for item in ('setbacks','site levels','drainage'):self.assertIn(item,assumed_text)
        edited=self.call(at+'/edit',{'revision':2,'opening':'D31','delta_mm':237.5})
        self.assertEqual(edited['design_context'],ASSUMED)
        self.check_step(at,3,2417.5)
        self.stop(service)
        self.launch()
        self.check_context(route,pid,3,ASSUMED)
        self.check_context(at,pid,3,ASSUMED)
        result=self.call(route,{'revision':3,'context':CONFIRMED})
        self.assertEqual(result['design_context'],CONFIRMED)
        self.exact_exterior(at,3,4)
        restored=self.call(at+'/restore',{'revision':1})
        self.assertEqual((restored['id'],restored['revision']),(pid,5))
        self.assertEqual(restored['design_context'],CONFIRMED)
        self.check_step(at,5,2180)
        self.check_context(route+'?revision=2',pid,2,ASSUMED)
        self.check_context(route+'?revision=1',pid,1,DEFAULT)
        self.check_context(alternate+'/context',other,1,DEFAULT)
        before=self.snapshot()
        answer=self.call(at+'/chat/propose',{'revision':5,'instruction':'What assumptions are we using?'})
        self.assertEqual(set(answer),{'kind','id','revision','summary','committed'})
        self.assertEqual((answer['kind'],answer['id'],answer['revision'],answer['committed']),
                         ('context_answer',pid,5,False))
        self.assertIn('west',answer['summary'].casefold())
        self.assertIn('6',answer['summary'])
        self.assertIsNone(self.call(at+'/chat')['context'])
        self.reject(at+'/chat/apply',{'revision':5,'instruction':'What assumptions are we using?','proposal_token':'0'*64},422)
        restored_text,restored_drawn=self.printed(at,5)
        self.assertEqual(restored_drawn,baseline_drawn)
        self.assertIn('west',restored_text)
        self.assertIn('user confirmed',restored_text.replace('-',' '))
        self.assertEqual(self.printed(at,2),(assumed_text,assumed_drawn))
        self.assertEqual(self.snapshot(),before)
        self.assertNotIn('PRIVATE-CONTROL',''.join(p.read_text() for p in self.store.rglob('revision.json')))
