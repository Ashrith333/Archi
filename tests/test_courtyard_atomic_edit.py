"""An ordered two-step edit saves once, with no exposed intermediate revision."""
import unittest
import test_courtyard_authoring_intake as A
import test_courtyard_two_windows as H
import test_ifc as q
from test_dxf import read_step

SINGLE='Add window W62 to the east wall, station 434 cm, width 970 mm, height 1.15 m, sill 880 mm'
CMD='Move the entrance to the north side; then '+SINGLE[0].lower()+SINGLE[1:]


class CourtyardAtomicEdit(unittest.TestCase):
    h=H.CourtyardTwoWindows
    setUp=h.setUp
    launch=h.launch
    stop=staticmethod(h.stop)
    request=h.request
    call=h.call
    reject=h.reject
    snapshot=h.snapshot
    same=h.same

    def test_ordered_move_and_aperture_once_without_partial_write(self):
        self.launch()
        data=A.request_for(A.DATA[0]); token=self.call(A.PREVIEW,data)['review_token']
        p=self.call(A.CREATE,{**data,'review_token':token}); at='/api/projects/'+p['id']; chat=at+'/chat'
        archive={k:self.call(at+'/export/'+k+'?revision=1') for k in ('step','drawing-set')}
        initial=self.snapshot()
        self.reject(chat+'/propose',{'instruction':CMD,'revision':1},422)
        self.assertEqual(self.snapshot(),initial)
        r=self.call(at+'/rules',{'revision':1,'exterior_locked':False})['revision']
        for lock in ('outside_north','outside_east'):
            target={'kind':'layer','id':lock}
            r=self.call(at+'/layer-locks',{'revision':r,'target':target,'locked':True})['revision']
            frozen=self.snapshot()
            self.reject(chat+'/propose',{'instruction':CMD,'revision':r},422)
            self.assertEqual(self.snapshot(),frozen)
            r=self.call(at+'/layer-locks',{'revision':r,'target':target,'locked':False})['revision']
        base=self.call(at); frozen=self.snapshot(); req={'instruction':CMD,'revision':r}
        for bad in (SINGLE,CMD.replace('W62','W48'),CMD.replace('970 mm','299 mm')):
            self.reject(chat+'/propose',{**req,'instruction':bad},422)
        self.assertEqual(self.snapshot(),frozen)
        offer=self.call(chat+'/propose',req); op=offer['operation']; preview=offer['preview']
        self.assertEqual(op['type'],'courtyard_entry_window_batch')
        self.assertEqual([item['type'] for item in op['steps']],['courtyard_entry_relocate','courtyard_window_add'])
        entry,opening=op['steps']
        self.assertEqual((entry['from_side'],entry['to_side'],opening['opening'],opening['host']),
                         ('east','north','W62','outside_east'))
        self.assertEqual({m['layer'] for m in preview['meshes']},{'outside_east','outside_north'})
        rows={x['layer']:x for x in preview['changes']}; self.assertEqual(set(rows),{'outside_east','outside_north'})
        for layer,a,b in (('outside_east',136012800,26312000),('outside_north',0,306028800)):
            self.assertAlmostEqual(rows[layer]['added_mm3'],a,delta=.01)
            self.assertAlmostEqual(rows[layer]['removed_mm3'],b,delta=.01)
        signed={**req,'proposal_token':offer['proposal_token']}
        self.reject(chat+'/apply',{**signed,'instruction':CMD.replace('970 mm','980 mm')},422)
        self.assertEqual(self.snapshot(),frozen)
        saved=self.call(chat+'/apply',signed); self.reject(chat+'/apply',signed,409)
        self.assertEqual((saved['id'],saved['revision'],saved['policy'],saved['authoring_provenance']),
                         (p['id'],r+1,base['policy'],p['authoring_provenance']))
        self.assertEqual(saved['model']['input']['entry_side'],'north')
        self.assertEqual(saved['model']['portals'][:-1],base['model']['portals'][:-1])
        old_by={w['id']:w for w in base['model']['windows']}; new_by={w['id']:w for w in saved['model']['windows']}
        self.assertEqual(set(new_by)-set(old_by),{'W62'})
        self.assertTrue(all(new_by[k]==v for k,v in old_by.items()))
        step=self.call(at+f'/export/step?revision={r+1}')
        key=lambda s:tuple(round(x,3) for x in q.bounds(s))
        old,new=({key(s):s for s in read_step(data,self.folder)} for data in (archive['step'],step))
        self.assertEqual(old.keys(),new.keys()); self.assertEqual(len(new),20)
        east=(12924,176,0,13100,8424,2990); north=(0,8424,0,13100,8600,2990)
        e=q.cut(q.box(*east),q.box(12924,2183.5,1070,13100,3096.5,2085))
        e=q.cut(e,q.box(12924,3855,880,13100,4825,2030))
        n=q.cut(q.box(*north),q.box(6130,8424,0,6970,8600,2070))
        for k,s in old.items():
            self.same({east:e,north:n}.get(k,s),new[k])
        for fmt,b in archive.items():
            self.assertEqual(self.call(at+'/export/'+fmt+'?revision=1'),b)
        history=self.call(at+'/history')['revisions']
        self.assertEqual([x['revision'] for x in history if x['revision']>r],[r+1])
