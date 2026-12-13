"""Named passage clarification stays read-only until review and signing."""
import unittest
import test_courtyard_authoring_intake as A
import test_courtyard_offset as O
import test_courtyard_two_windows as H
import test_ifc as q
from test_dxf import read_step


class CourtyardNamedLinkReview(unittest.TestCase):
    h=H.CourtyardTwoWindows
    request=h.request
    setUp=h.setUp
    launch=h.launch
    stop=staticmethod(h.stop)
    call=h.call
    reject=h.reject
    snapshot=h.snapshot
    same=h.same

    def test_names_clarify_then_signed_dimensions_change_only_measured_host(self):
        self.launch()
        cases=((A.request_for(A.DATA[1]),'Private Archive and Quiet Salon',{'room_west','room_south'},
                'southwest',(164,1786,0,3042,1950,3050),(1157.5,1786,0,1982.5,1950,2135),
                '157 cm','0.825 m','2135 mm',288865500),
               (O.measured(),'North Studio and Dining Workshop',{'room_north','room_east'},
                'northeast',(10201,6450,0,12924,6626,2990),(10775,6450,0,11685,6626,2185),
                '11.23 m','91 cm','2185 mm',349949600))
        for body,names,rooms,corner,wall,void,station,width,height,volume in cases:
            token=self.call(A.PREVIEW,body)['review_token']; p=self.call(A.CREATE,{**body,'review_token':token})
            at='/api/projects/'+p['id']; chat=at+'/chat'; host='room_divider_'+corner
            base={s:self.call(at+'/export/'+s+'?revision=1') for s in ('step','drawing-set')}
            self.call(at+'/layer-locks',{'revision':1,'target':{'kind':'layer','id':host},'locked':True})
            named='Add a passage between '+names
            frozen=self.snapshot()
            self.reject(chat+'/propose',{'revision':2,'instruction':named},422)
            self.assertEqual(self.snapshot(),frozen)
            self.call(at+'/layer-locks',{'revision':2,'target':{'kind':'layer','id':host},'locked':False})
            frozen=self.snapshot(); req={'revision':3,'instruction':named}
            c=self.call(chat+'/propose',req)
            self.assertEqual((c['kind'],c['id'],c['revision'],c['committed']),
                ('courtyard_room_link_clarification',p['id'],3,False))
            for key in ('proposal_token','preview','choices','default'):
                self.assertNotIn(key,c)
            self.assertEqual({x['id'] for x in c['rooms']},rooms)
            self.assertEqual(set(c['required']),{'station_mm','width_mm','height_mm'})
            geom=c['host']; self.assertEqual((geom['id'],geom['axis'],geom['span_mm'],geom['thickness_mm'],geom['clear_edges_mm']),
                (host,'x',[wall[0],wall[3]],wall[4]-wall[1],[wall[0]+150,wall[3]-150]))
            self.assertEqual(geom['approach_depth_mm'],900)
            self.reject(chat+'/apply',{**req,'proposal_token':'not-a-real-review'},422)
            self.reject(chat+'/propose',{'revision':2,'instruction':named},409)
            self.reject(chat+'/propose',{**req,'instruction':'Add a passage between North Studio and Quiet Salon'},422)
            self.reject(chat+'/propose',{**req,'instruction':'Add a passage between North Studio and Unknown Alias'},422)
            dims=f', station {station}, width {width}, height {height}'
            self.reject(chat+'/propose',{**req,'instruction':c['command_prefix']+dims.replace(width,'59 cm')},422)
            reviewed={**req,'instruction':c['command_prefix']+dims}; proof=self.call(chat+'/propose',reviewed)
            self.assertEqual(proof['preview']['layer_id'],host)
            self.assertAlmostEqual(proof['preview']['change']['removed_mm3'],volume,delta=.01)
            self.assertEqual(self.snapshot(),frozen)
            signed={**reviewed,'proposal_token':proof['proposal_token']}
            self.reject(chat+'/apply',{**signed,'instruction':named},422)
            current=self.call(chat+'/apply',signed); self.reject(chat+'/apply',signed,409)
            self.assertEqual((current['id'],current['revision'],current['policy']['exterior_locked']), (p['id'],4,True))
            self.assertEqual(current['authoring_provenance'],p['authoring_provenance'])
            old=read_step(base['step'],self.folder)
            new=read_step(self.call(at+'/export/step?revision=4'),self.folder)
            key=lambda part:tuple(round(x,3) for x in q.bounds(part))
            before,after=({key(x):x for x in shapes} for shapes in (old,new))
            self.assertEqual(before.keys(),after.keys()); self.assertEqual(len(after),20)
            for k,x in before.items():
                self.same(q.cut(q.box(*wall),q.box(*void)) if k==wall else x,after[k])
            for fmt,data in base.items():
                self.assertEqual(self.call(at+'/export/'+fmt+'?revision=1'),data)
