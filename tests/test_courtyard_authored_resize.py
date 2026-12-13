"""Resize the authored void without changing original enclosure or provenance."""
import unittest
import test_courtyard_authoring_intake as src
import test_courtyard_layer_locks as locks
import test_courtyard_two_windows as pair
import test_courtyard_workflow as base
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

RESIZE='Resize the open court to 4.6 m east-west by 270 cm north-south'
NEAR='Resize the open court to 4.6 m east-west by 295 cm north-south'
CANDIDATE=[4600,2700]


class CourtyardAuthoredResize(unittest.TestCase):
    request=pair.CourtyardTwoWindows.request
    setUp=pair.CourtyardTwoWindows.setUp
    launch=pair.CourtyardTwoWindows.launch
    stop=staticmethod(pair.CourtyardTwoWindows.stop)
    call=pair.CourtyardTwoWindows.call
    reject=pair.CourtyardTwoWindows.reject
    snapshot=pair.CourtyardTwoWindows.snapshot
    apply=pair.CourtyardTwoWindows.apply
    create=pair.CourtyardTwoWindows.create
    same=pair.CourtyardTwoWindows.same
    lock=locks.CourtyardLayerLocks.lock

    def shape(self,at,r,layers):
        return read_step(self.call(at+f'/export/step?revision={r}&layers='+','.join(layers)),self.folder)

    def test_authored_signed_resize_native_same_enclosure_restore_and_limits(self):
        self.launch()
        body=src.request_for(src.DATA[0])
        offer=self.call(src.PREVIEW,body)
        p=self.call(src.CREATE,{**body,'review_token':offer['review_token']})
        pid=p['id']
        at='/api/projects/'+pid
        chat=at+'/chat'
        origin=p['authoring_provenance']
        self.assertTrue(p['policy']['exterior_locked'])
        probe={'revision':1,'instruction':RESIZE}
        before=self.snapshot()
        self.reject(chat+'/propose',probe,422)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.apply(at,1,src.ADD)['revision'],2)
        self.assertEqual(self.call(at+'/rules',{'revision':2,'exterior_locked':False})['revision'],3)
        self.assertEqual(self.lock(at,3,'enclosure',kind='group')['revision'],4)
        self.assertEqual(self.lock(at,4,'walk',kind='group')['revision'],5)
        before=self.snapshot()
        self.reject(chat+'/propose',{**probe,'revision':5},422)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.lock(at,5,'walk',False,kind='group')['revision'],6)
        old=self.call(at)
        step=self.call(at+'/export/step?revision=6')
        pdf=self.call(at+'/export/drawing-set?revision=6')
        before=self.snapshot()
        for cmd in (NEAR,'Resize the open court to 4 m east-west by 2.45 m north-south',
                     'Resize the open court to 11 m east-west by 4 m north-south'):
            self.reject(chat+'/propose',{'revision':6,'instruction':cmd},422)
        req={**probe,'revision':6}
        review=self.call(chat+'/propose',req)
        self.assertFalse(review['committed'])
        self.assertEqual(review['operation'],{'type':'courtyard_court_resize','from_mm':[4000,2450],'to_mm':CANDIDATE,'origin':'chat'})
        self.assertTrue(review['preview']['changes'])
        self.assertFalse(any(x['layer'].startswith('outside_') or x['layer']=='partition_p01'
                             for x in review['preview']['changes']))
        signed={**req,'proposal_token':review['proposal_token']}
        self.reject(chat+'/apply',{**signed,'instruction':RESIZE.replace('270 cm','269 cm')},422)
        self.assertEqual(self.snapshot(),before)
        saved=self.call(chat+'/apply',signed)
        self.assertEqual((saved['id'],saved['revision'],saved['model']),(pid,7,review['preview']['model']))
        self.assertEqual(saved['authoring_provenance'],origin)
        self.assertEqual(saved['policy']['layer_locks'],[{'kind':'group','id':'enclosure'}])
        for name in ('windows','interior_screen'):
            self.assertEqual(saved['model'][name],old['model'][name])
        self.assertEqual(saved['model']['input']['entry_side'],'east')
        a,b=(next(z for z in m['portals'] if z['id']=='portal_entry') for m in (old['model'],saved['model']))
        self.assertEqual(a,b)
        self.reject(chat+'/apply',signed,409)
        kept=['outside_'+s for s in ('north','east','south','west')]+['partition_p01']
        left,right=(self.shape(at,r,kept) for r in (6,7))
        self.assertEqual((len(left),len(right)),(5,5))
        for p in left:
            match,=[n for n in right if v.close(q.bounds(n),q.bounds(p),.01)]
            self.same(p,match)
        for family,want_change in (('floor',-479460000),('canopy',265837500)):
            layers=[family+'_'+side for side in ('north','east','south','west')]
            vol=[sum(map(q.volume,self.shape(at,r,layers))) for r in (6,7)]
            self.assertAlmostEqual(vol[1]-vol[0],want_change,delta=1)
        new_court=q.box(4250,2950,-183,8850,5650,2990)
        all_bodies=read_step(self.call(at+'/export/step?revision=7'),self.folder)
        self.assertEqual(len(all_bodies),21)
        self.assertAlmostEqual(sum(q.common_volume(n,new_court) for n in all_bodies),0,delta=1)
        inner,=self.shape(at,7,['walk_wall_south'])
        expected=q.cut(q.box(2949,1649,0,10151,1825,2990),q.box(6130,1649,0,6970,1825,2070))
        self.same(inner,expected)
        archived=self.call(at+'/restore/propose',{'revision':7,'restore_from':6})
        self.assertEqual(archived['model'],old['model'])
        reverse=self.call(at+'/restore/apply',{'revision':7,'restore_from':6,'proposal_token':archived['proposal_token']})
        self.assertEqual((reverse['revision'],reverse['model'],reverse['policy']),(8,old['model'],saved['policy']))
        self.assertEqual(reverse['authoring_provenance'],origin)
        self.assertEqual(self.call(at+'/export/step?revision=6'),step)
        self.assertEqual(self.call(at+'/export/drawing-set?revision=6'),pdf)
        self.assertEqual(self.apply(at,8,'Apply the concept room roof')['revision'],9)
        before=self.snapshot()
        self.reject(chat+'/propose',{**probe,'revision':9},422)
        self.assertEqual(self.snapshot(),before)
        created=self.create(base.CASES[0][1])
        self.reject('/api/projects/'+created['id']+'/chat/propose',probe,422)
