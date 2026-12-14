"""Clarify precisely grounded relative requests before native signed reviews."""
import unittest

import test_project_chat as harness


BRIEF=('Rectangular shell 8.71 m by 5.81 m; walls 193 mm thick and 3.08 m high; '
       'slab 165 mm thick; door D55 on south wall, center 3.44 m, width 940 mm, '
       'height 2120 mm, sill 0 mm; window W19 on east wall, center 3.50 m, '
       'width 1080 mm, height 1000 mm, sill 865 mm')


class OpeningFollowupClarification(unittest.TestCase):
    h=harness.ProjectChatWorkflow
    setUp=h.setUp
    launch=h.launch
    stop=staticmethod(h.stop)
    request=h.request
    call=h.call
    reject=h.reject
    snapshot=h.snapshot

    def test_grounded_singular_followup_is_read_only_until_exact_signed_review(self):
        self.launch()
        one=self.call('/api/projects/from-brief',{'brief':BRIEF})
        twin=self.call('/api/projects/from-brief',{'brief':BRIEF})
        at='/api/projects/'+one['id']; chat=at+'/chat'
        part=dict(id='P74',axis='x',start=840,end=7260,centerline=3890,thickness=122,
                  height=2690,doorway=dict(id='D76',center=4110,width=906,height=2135))
        self.call(at+'/partitions',{'revision':1,'partition':part})
        self.call(at+'/rules',{'revision':2,'exterior_locked':True})
        body={'revision':3,'instruction':'Could you move doorway D76 180 mm east?'}
        prepared=self.call(chat+'/propose',body)
        self.call(chat+'/apply',{**body,'proposal_token':prepared['proposal_token']})
        history=self.call(at+'/history')
        saved_chat=self.call(chat)
        archived=self.call(at+'/export/step?revision=4')
        frozen=self.snapshot()
        body={'revision':4,'instruction':'Move it another 75 mm west'}
        prepared=self.call(chat+'/propose',body)
        self.assertEqual((prepared['operation']['opening'],prepared['operation']['from_mm'],
                          prepared['operation']['to_mm']),('D76',4290,4215))
        for phrase,missing in (
            ('Move it another 160 west.',['unit']),
            ('Could you shift it another 95 east?',['unit']),
            ('Move it another 16 cm.',['direction']),
            ('Shift it another 1.5 inches left.',['direction']),
        ):
            with self.subTest(phrase=phrase):
                req={'revision':4,'instruction':phrase}
                reply=self.call(chat+'/propose',req)
                self.assertEqual((reply['kind'],reply['id'],reply['revision'],reply['committed'],
                                  reply['opening'],reply['required'],reply['allowed_directions']),
                                 ('opening_move_clarification',one['id'],4,False,'D76',missing,['east','west']))
                self.assertNotIn('proposal_token',reply)
                self.assertNotIn('preview',reply)
                self.reject(chat+'/apply',{**req,'proposal_token':prepared['proposal_token']},422)
        for phrase in ('Shift it another 90 north.', 'Move it another 15 west or 10 east.',
                       'Do not move it another 120 west.', 'Could you move D55 90 east?',
                       'Move it another 900000 cm.', 'Move them another 120 west.'):
            self.reject(chat+'/propose',{'revision':4,'instruction':phrase},422)
        req={'revision':4,'instruction':'Move it another 160 west.'}
        self.reject(chat+'/propose',{**req,'revision':3},409)
        self.reject('/api/projects/'+twin['id']+'/chat/propose',{**req,'revision':1},422)
        self.assertEqual(self.snapshot(),frozen)
        self.assertEqual(self.call(at+'/history'),history)
        self.assertEqual(self.call(chat),saved_chat)
        self.assertEqual(self.call(at+'/export/step?revision=4'),archived)
        result=self.call(chat+'/apply',{**body,'proposal_token':prepared['proposal_token']})
        self.assertEqual((result['id'],result['revision'],result['policy']['exterior_locked']),
                         (one['id'],5,True))
        diff=self.call(at+'/compare?from_revision=4&to_revision=5')
        self.assertEqual([r['layer'] for r in diff['layers'] if r['status']!='unchanged'],
                         ['partition_p74'])
        for key in ('added_mm3','removed_mm3'):
            self.assertAlmostEqual(diff['totals'][key],75*122*2135,delta=1)
        self.assertEqual(self.call(at+'/export/step?revision=4'),archived)
        extra=dict(id='P75',axis='x',start=905,end=2030,centerline=2010,thickness=100,height=2630)
        self.call(at+'/partitions',{'revision':5,'partition':extra})
        self.assertIsNone(self.call(chat)['context'])
        self.reject(chat+'/propose',{**req,'revision':6},422)
        explicit=self.call(chat+'/propose',{'revision':6,'instruction':'Move D76 75 west.'})
        self.assertEqual((explicit['opening'],explicit['required']),('D76',['unit']))
