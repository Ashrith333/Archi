"""Read-only archived schedule agrees with actual native B-rep changes."""
import json
import unittest
import test_courtyard_authoring_intake as V1
import test_courtyard_offset as V2
import test_courtyard_two_windows as helper
import test_ifc as q
from test_dxf import read_step


class CourtyardCompareSchedule(unittest.TestCase):
    h=helper.CourtyardTwoWindows
    setUp=h.setUp
    launch=h.launch
    stop=staticmethod(h.stop)
    request=h.request
    call=h.call
    reject=h.reject
    apply=h.apply
    snapshot=h.snapshot
    same=h.same

    def test_archived_schedule_reports_native_changes_without_writes(self):
        self.launch()
        for offset,body in ((False,V1.request_for(V1.DATA[0])),(True,V2.measured())):
            token=self.call(V1.PREVIEW,body)['review_token']
            p=self.call(V1.CREATE,{**body,'review_token':token})
            at='/api/projects/'+p['id']
            step=lambda r: self.call(at+f'/export/step?revision={r}')
            pdf=lambda r: self.call(at+f'/export/drawing-set?revision={r}')
            old_step,old_pdf=step(1),pdf(1)
            if not offset:
                self.call(at+'/rules',{'revision':1,'exterior_locked':False})
            latest=self.apply(at,1 if offset else 2,V2.LINK if offset else
                              'Resize the open court to 4.6 m east-west by 270 cm north-south')
            n=latest['revision']; state=self.snapshot()
            compare=lambda a,b:self.call(at+f'/compare?from_revision={a}&to_revision={b}')
            result=compare(1,n); s=result['schedule']; rev=compare(n,1)['schedule']; same=compare(1,1)['schedule']
            by=lambda key,rows:{x[key]:x for x in rows}
            room=by('id',s['rooms']); opening=by('id',s['openings']); layers=by('layer',result['layers'])
            self.assertEqual(s['locks']['active_revision'],n)
            self.assertEqual((s['locks']['before']['exterior_locked'],s['locks']['after']['exterior_locked']),(True,offset))
            self.assertEqual(rev['court']['delta_mm2'],-s['court']['delta_mm2'])
            self.assertTrue(all(x['status']=='unchanged' for x in same['rooms']+same['openings']))
            self.assertEqual(s['walk']['delta_clear_width_mm'],0)
            self.assertTrue(all(layers['outside_'+a]['status']=='unchanged' for a in ('north','south','east','west')))
            expected_profile='ARCHI COURTYARD AUTHORING V'+('2' if offset else '1')
            for evidence in s['provenance'].values():
                self.assertEqual((evidence['source_profile'],evidence['geometry_basis']),(expected_profile,'derived_from_saved_plan'))
                self.assertNotIn('source_sha256',evidence)
            self.assertNotIn('dxf_base64',json.dumps(result))
            if offset:
                self.assertEqual(s['court']['before']['center_mm'],[6900,4100])
                self.assertEqual(s['court']['status'],'unchanged')
                self.assertTrue(all(x['status']=='unchanged' for x in room.values()))
                mark='portal_room_link'; host='room_divider_northeast'
                r=opening[mark]
                self.assertEqual((r['status'],r['before']),('added',None))
                self.assertEqual(r['after'],{'kind':'room_to_room','host':host,'axis':'x','station_mm':[10775,11685],
                    'host_span_mm':[6450,6626],'width_mm':910,'height_mm':2185,'sill_mm':0,'nodes':['room_north','room_east']})
                self.assertEqual(by('id',s['hosts'])[host]['after'],[mark])
                self.assertEqual(by('id',s['adjacency'])[mark]['after']['nodes'],['room_east','room_north'])
                self.assertEqual(by('id',rev['openings'])[mark]['status'],'removed')
                self.assertAlmostEqual(layers[host]['removed_mm3'],349949600,delta=.01)
                def divider(r):
                    solid,=read_step(self.call(at+f'/export/step?revision={r}&layers='+host),self.folder)
                    return solid
                gross=q.box(10201,6450,0,12924,6626,2990); void=q.box(10775,6450,0,11685,6626,2185)
                self.same(divider(1),gross);self.same(divider(n),q.cut(gross,void))
            else:
                for k,values in {'room_north':(20371304,18777804),'room_east':(14443100,13726350)}.items():
                    self.assertEqual(tuple(room[k][a]['area_mm2'] for a in ('before','after')),values)
                self.assertEqual(s['court']['delta_mm2'],2620000)
                self.assertEqual(s['walk']['delta_mm2'],1912500)
                self.assertEqual(opening['portal_entry']['status'],'unchanged')
                for family,expected in (('floor_',-479460000),('canopy_',265837500)):
                    tags=','.join(family+a for a in ('north','south','east','west'))
                    measured=lambda r: sum(map(q.volume,read_step(self.call(at+f'/export/step?revision={r}&layers='+tags),self.folder)))
                    self.assertAlmostEqual(measured(n)-measured(1),expected,delta=1)
                    self.assertAlmostEqual(sum(v['net_mm3'] for k,v in layers.items() if k.startswith(family)),expected,delta=1)
            for query,status in (('from_revision=1&to_revision=999',404),('from_revision=1&to_revision=1&to_revision=2',422),
                ('from_revision=1&to_revision=2&project_id=elsewhere',422)):
                self.reject(at+'/compare?'+query,None,status)
            self.assertEqual((step(1),pdf(1)),(old_step,old_pdf))
            self.assertEqual(self.snapshot(),state)
