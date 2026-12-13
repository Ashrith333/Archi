"""Explicit missing fields are read-only on the actual project chat route."""
import json
import unittest
from urllib.error import HTTPError

import test_project_chat as harness
from test_chat_opening_courtesy import BRIEF


class OpeningMoveClarification(unittest.TestCase):
    setUp=harness.ProjectChatWorkflow.setUp
    launch=harness.ProjectChatWorkflow.launch
    stop=staticmethod(harness.ProjectChatWorkflow.stop)
    request=harness.ProjectChatWorkflow.request
    call=harness.ProjectChatWorkflow.call
    reject=harness.ProjectChatWorkflow.reject
    snapshot=harness.ProjectChatWorkflow.snapshot

    def test_scoped_chats_ask_for_only_missing_fields_without_writing(self):
        self.launch()
        item=self.call('/api/projects/from-brief',{'brief':BRIEF})
        twin=self.call('/api/projects/from-brief',{'brief':BRIEF.replace('D17','D18')})
        at='/api/projects/'+item['id']
        other='/api/projects/'+twin['id']
        part=dict(id='P58',axis='y',start=1150,end=4790,centerline=4610,thickness=127,
                  height=2750,doorway=dict(id='D43',center=2622,width=901,height=2129))
        self.assertEqual(self.call(at+'/partitions',{'revision':1,'partition':part})['revision'],2)
        history=self.call(at+'/history')
        chat_state=self.call(at+'/chat')
        old_step=self.call(at+'/export/step?revision=2')
        frozen=self.snapshot()
        exact={'revision':2,'instruction':'Could you move the door D17 150 mm east?'}
        draft=self.call(at+'/chat/propose',exact)
        for phrase,mark,required,dirs,words in (
            ('Move D17 east a little','D17',['distance','unit'],['east','west'],'a distance with its unit'),
            ('Move D17 150 east','D17',['unit'],['east','west'],'the distance unit'),
            ('Move D17 150 mm left','D17',['direction'],['east','west'],'a direction'),
            ('Move W26 150 mm toward the courtyard.','W26',['direction'],['north','south'],'a direction'),
            ('Would you please move the doorway D43?','D43',['distance','unit','direction'],['north','south'],'a distance with its unit and a direction'),
            ('Could you move the window W26 25?','W26',['unit','direction'],['north','south'],'the distance unit and a direction'),
            ('Can you shift the window W26 2.75 inches?','W26',['direction'],['north','south'],'a direction'),
        ):
            with self.subTest(phrase=phrase):
                body={'revision':2,'instruction':phrase}
                reply=self.call(at+'/chat/propose',body)
                self.assertEqual(set(reply),{'kind','id','revision','committed','opening','required','allowed_directions','summary'})
                self.assertEqual((reply['kind'],reply['id'],reply['revision'],reply['committed'],reply['opening'],
                                  reply['required'],reply['allowed_directions']),
                                 ('opening_move_clarification',item['id'],2,False,mark,required,dirs))
                self.assertIn(words,reply['summary'])
                self.assertIn('Nothing has changed.',reply['summary'])
                self.reject(at+'/chat/apply',{**body,'proposal_token':'0'*64},422)
                self.reject(at+'/chat/apply',{**body,'proposal_token':draft['proposal_token']},422)
        for bad in ('Move the door 100 mm west.',
                    'Could we make the house breezier without touching the exterior?',
                    'Do not move D17 150 east',
                    'Move D17 150 east or 250 west',
                    'Move D17 150 mm left; move W26 north',
                    'Move D17 north a little',
                    'Move D17 150 south',
                    'Move D17 -150 east',
                    'Move D17 0 east',
                    'Move D17 500 m left and rotate W26',
                    'Move W26 900000 m',
                    'Move W26 150 bananas left',
                    'Move W26 150 În left',
                    'Move doorway W26 north',
                    'Move window D17 west',
                    'Move D99 west a little',
                    'Move it 150 east'):
            self.reject(at+'/chat/propose',{'revision':2,'instruction':bad},422)
        self.reject(at+'/chat/propose',{'revision':1,'instruction':'Move D17 150 east'},409)
        self.reject(other+'/chat/propose',{'revision':1,'instruction':'Move D17 150 east'},422)
        self.assertEqual(self.snapshot(),frozen)
        self.assertEqual(self.call(at+'/history'),history)
        self.assertEqual(self.call(at+'/chat'),chat_state)
        applied=self.call(at+'/chat/apply',{**exact,'proposal_token':draft['proposal_token']})
        self.assertEqual((applied['id'],applied['revision']),(item['id'],3))
        openings={x['id']:x for x in applied['model']['openings']}
        self.assertEqual((openings['D17']['center'],openings['W26']['center']),(2910,3610))
        self.assertEqual(self.call(at+'/export/step?revision=2'),old_step)
        diff=self.call(at+'/compare?from_revision=2&to_revision=3')
        self.assertEqual([row['layer'] for row in diff['layers'] if row['status']!='unchanged'],['south'])
        for key in ('added_mm3','removed_mm3'):
            self.assertAlmostEqual(diff['totals'][key],150*184*2110,delta=1)
        self.assertEqual(self.call(at+'/rules',{'revision':3,'exterior_locked':True})['revision'],4)
        frozen=self.snapshot()
        with self.assertRaises(HTTPError) as err:
            self.call(at+'/chat/propose',{'revision':4,'instruction':'Move D17 150 east'})
        self.assertEqual(err.exception.code,422)
        self.assertIn('locked',json.loads(err.exception.read())['error'])
        interior=self.call(at+'/chat/propose',{'revision':4,'instruction':'Move D43 150 north'})
        self.assertEqual((interior['opening'],interior['required']),('D43',['unit']))
        self.assertEqual(self.snapshot(),frozen)
