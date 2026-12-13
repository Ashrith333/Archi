"""Measure both real candidates and commit only the independently chosen one."""
import unittest
import test_courtyard_authoring_intake as A
import test_courtyard_two_windows as H
import test_ifc as q
from test_dxf import read_step


class CourtyardAlternatives(unittest.TestCase):
    h=H.CourtyardTwoWindows
    request=h.request
    setUp=h.setUp
    launch=h.launch
    stop=staticmethod(h.stop)
    call=h.call
    apply=h.apply
    reject=h.reject
    snapshot=h.snapshot
    same=h.same

    def test_read_only_alternatives_one_signed_save(self):
        self.launch()
        body=A.request_for(A.DATA[0]); offer=self.call(A.PREVIEW,body)
        p=self.call(A.CREATE,{**body,'review_token':offer['review_token']}); at='/api/projects/'+p['id']
        act=at+'/chat'; evidence=p['authoring_provenance']
        compare=lambda a,b:f'Compare court widths of {a} and {b} east-west, keeping the footprint'
        cmd=compare('4.6 m','360 cm'); initial=self.snapshot()
        self.reject(act+'/propose',{'revision':1,'instruction':cmd},422)
        self.assertEqual(self.snapshot(),initial)
        self.apply(at,1,A.ADD)
        self.call(at+'/rules',{'revision':2,'exterior_locked':False})
        base=self.call(at+'/layer-locks',{'revision':3,'target':{'kind':'group','id':'enclosure'},'locked':True})
        self.assertEqual(base['revision'],4)
        export=lambda format,revision:self.call(at+f'/export/{format}?revision={revision}')
        archive={r:tuple(export(f,r) for f in ('step','drawing-set')) for r in (1,4)}
        frozen=self.snapshot(); req={'revision':4,'instruction':cmd}
        report=self.call(act+'/propose',req)
        self.assertEqual((report['kind'],report['id'],report['revision'],report['committed']),
                         ('court_alternatives',p['id'],4,False))
        self.assertNotIn('proposal_token',report)
        self.assertNotIn('preview',report)
        for option,(width,court,delta,east) in zip(report['options'],
             ((4600,11270000,1470000,13033100),(3600,8820000,-980000,15383100))):
            self.assertEqual((option['width_mm'],option['status']),(width,'available'))
            m=option['metrics']
            self.assertEqual((m['court_area_mm2'],m['court_delta_mm2']),(court,delta))
            rooms={x['room']:(x['from_area_mm2'],x['to_area_mm2']) for x in m['room_changes']}
            self.assertEqual(rooms['room_east'],(14443100,east))
            self.assertEqual(rooms['room_north'],(20371304,20371304))
            self.assertFalse(any(k.startswith(('outside_','partition_')) for k in m['changed_layers']))
        self.assertEqual(len(report['options']),2)
        for values,statuses in ((('4.6 m','10500 mm'),['available','unavailable']),
                                (('400 cm','10500 mm'),['unavailable','unavailable'])):
            blocked=self.call(act+'/propose',{**req,'instruction':compare(*values)})
            self.assertEqual([o['status'] for o in blocked['options']],statuses)
            self.assertTrue(all('instruction' not in o and 'reason' in o for o in blocked['options'] if o['status']=='unavailable'))
        self.reject(act+'/apply',{**req,'proposal_token':'not-a-token'},422)
        self.reject(act+'/propose',{**req,'instruction':compare('4.6 m','460 cm')},422)
        selected=[]
        for option,(floor,canopy) in zip(report['options'],((-269010000,187650000),(179340000,-125100000))):
            body={**req,'instruction':option['instruction']}; draft=self.call(act+'/propose',body)
            changes=draft['preview']['changes']
            self.assertEqual(sorted(x['layer'] for x in changes),option['metrics']['changed_layers'])
            self.assertAlmostEqual(sum(x['net_mm3'] for x in changes if x['layer'].startswith('floor_')),floor,delta=1)
            self.assertAlmostEqual(sum(x['net_mm3'] for x in changes if x['layer'].startswith('canopy_')),canopy,delta=1)
            selected.append({**body,'proposal_token':draft['proposal_token']})
        self.reject(act+'/apply',{**selected[0],'proposal_token':selected[1]['proposal_token']},422)
        self.assertEqual(self.snapshot(),frozen)
        saved=self.call(act+'/apply',selected[1]); self.reject(act+'/apply',selected[0],409)
        self.assertEqual((saved['revision'],saved['id'],saved['policy'],saved['authoring_provenance']),
                         (5,p['id'],base['policy'],evidence))
        self.assertEqual(saved['model']['court']['rect_mm'],[4750,3075,8350,5525])
        for key in ('windows','interior_screen','portals'):
            self.assertEqual(saved['model'][key],base['model'][key])
        for r,blob in archive.items():
            self.assertEqual(tuple(export(f,r) for f in ('step','drawing-set')),blob)
        for family,expected in (('floor_',179340000),('canopy_',-125100000)):
            scope=','.join(family+k for k in ('north','south','east','west'))
            vol=lambda r: sum(map(q.volume,read_step(self.call(at+f'/export/step?revision={r}&layers='+scope),self.folder)))
            self.assertAlmostEqual(vol(5)-vol(4),expected,delta=1)
        unchanged=['outside_north','outside_south','outside_east','outside_west','partition_p01']
        for layer in unchanged:
            x,y=(read_step(self.call(at+f'/export/step?revision={r}&layers='+layer),self.folder)[0] for r in (4,5))
            self.same(x,y)
