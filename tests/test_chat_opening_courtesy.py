"""Loopback chat tests for explicit single-opening phrasing and typed nouns."""
import json
import unittest
from urllib.error import HTTPError

import test_project_chat as harness

BRIEF=("Rectangular shell 9.34 m by 6.68 m; walls 184 mm thick and 3.18 m high; "
       "slab 176 mm thick; door D17 on south wall, center 2.76 m, width 914 mm, "
       "height 2110 mm, sill 0 mm; window W26 on east wall, center 3.61 m, "
       "width 1264 mm, height 1182 mm, sill 821 mm")


class ChatOpeningCourtesy(unittest.TestCase):
    setUp=harness.ProjectChatWorkflow.setUp
    launch=harness.ProjectChatWorkflow.launch
    stop=staticmethod(harness.ProjectChatWorkflow.stop)
    request=harness.ProjectChatWorkflow.request
    call=harness.ProjectChatWorkflow.call
    reject=harness.ProjectChatWorkflow.reject
    snapshot=harness.ProjectChatWorkflow.snapshot

    def test_courtesy_and_typed_nouns_preserve_signed_exact_review(self):
        self.launch()
        project=self.call('/api/projects/from-brief',{'brief':BRIEF})
        at='/api/projects/'+project['id']
        step=self.call(at+'/export/step?revision=1')
        before=self.snapshot()
        exact={'revision':1,'instruction':'Move D17 250 mm east'}
        plain=self.call(at+'/chat/propose',exact)
        for phrase in ('Could you move D17 250 mm east?',
                       'Would you please move the door D17 0.25 m to the east?',
                       'Move doorway D17 250 mm east',
                       'Move opening D17 250 mm east'):
            with self.subTest(phrase=phrase):
                cooked=self.call(at+'/chat/propose',{**exact,'instruction':phrase})
                self.assertEqual((cooked['operation'],cooked['preview']), (plain['operation'],plain['preview']))
                self.assertFalse(cooked['committed'])
                self.assertNotEqual(cooked['proposal_token'],plain['proposal_token'])
        window=self.call(at+'/chat/propose',{'revision':1,'instruction':'Can you shift the window W26 13 cm to the south?'})
        self.assertEqual((window['operation']['opening'],window['operation']['from_mm'],window['operation']['to_mm']),
                         ('W26',3610,3480))
        for phrase in ('Move doorway W26 190 mm north',
                       'Would you please move the door W26 190 mm to the north?',
                       'Could you move the window D17 250 mm east?',
                       'Move D17 250 mİllimetres east'):
            with self.subTest(phrase=phrase):
                with self.assertRaises(HTTPError) as err:
                    self.call(at+'/chat/propose',{'revision':1,'instruction':phrase})
                self.assertEqual(err.exception.code,422)
                reply=json.loads(err.exception.read())
                self.assertNotIn('proposal_token',reply)
                self.assertRegex(reply['error'],r'stated opening type|supported distance unit')
        incomplete=self.call(at+'/chat/propose',{'revision':1,'instruction':'Could you move D17 250 east?'})
        self.assertEqual((incomplete['kind'],incomplete['required'],incomplete['committed']),
                         ('opening_move_clarification',['unit'],False))
        self.assertNotIn('proposal_token',incomplete)
        for phrase in ('Could you not move D17 250 mm east?',
                       'Could you move D17 250 mm east and W26 30 mm north?',
                       'Would you please move D17 250 mm to the east or west?',
                       'Can you move D17 250 mm east? Then move W26 south.',
                       'Move D17 250 mm to the left'):
            self.reject(at+'/chat/propose',{'revision':1,'instruction':phrase},422)
        self.reject(at+'/chat/apply',{**exact,'instruction':'Could you move D17 250 mm east?',
                                     'proposal_token':plain['proposal_token']},422)
        self.reject(at+'/chat/apply',{'revision':1,'instruction':'Move doorway W26 190 mm north',
                                     'proposal_token':window['proposal_token']},422)
        self.assertEqual(self.snapshot(),before)
        same={'revision':1,'instruction':'Could you move D17 250 mm east?'}
        draft=self.call(at+'/chat/propose',same)
        saved=self.call(at+'/chat/apply',{**same,'proposal_token':draft['proposal_token']})
        self.assertEqual((saved['id'],saved['revision']),(project['id'],2))
        self.assertEqual(self.call(at+'/export/step?revision=1'),step)
        delta=self.call(at+'/compare?from_revision=1&to_revision=2')
        for quantity in ('added_mm3','removed_mm3'):
            self.assertAlmostEqual(delta['totals'][quantity],250*184*2110,delta=1)
        self.assertEqual([r['layer'] for r in delta['layers'] if r['status']!='unchanged'],['south'])
        locked=self.call(at+'/rules',{'revision':2,'exterior_locked':True})
        self.assertEqual(locked['revision'],3)
        before=self.snapshot()
        self.reject(at+'/chat/propose',{**same,'revision':3},422)
        self.assertEqual(self.snapshot(),before)

if __name__=='__main__':
    unittest.main(verbosity=2)
