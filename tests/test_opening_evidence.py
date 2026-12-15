"""Unfilled opening evidence against original native synthetic models, not CFD."""
import io
import unittest
from urllib.error import HTTPError

import ezdxf
import test_courtyard_workflow as courtyard
import test_dxf_spanning_divider as authored
import test_dxf_tee_divider as tee
import test_orthogonal_dxf as dxf
import test_framed_pdf as vv
import test_project_chat as workflow


class OpeningEvidence(unittest.TestCase):
    request=workflow.ProjectChatWorkflow.request
    setUp=workflow.ProjectChatWorkflow.setUp
    launch=workflow.ProjectChatWorkflow.launch
    stop=staticmethod(workflow.ProjectChatWorkflow.stop)
    call=workflow.ProjectChatWorkflow.call
    reject=workflow.ProjectChatWorkflow.reject
    snapshot=workflow.ProjectChatWorkflow.snapshot
    upload_dxf=dxf.SectionDxf.upload_dxf

    def evidence(self,route,revision=1):
        answer,headers=self.request(route+f'/opening-evidence?revision={revision}')
        self.assertEqual(headers.get('Cache-Control'),'no-store')
        self.assertEqual((answer['kind'],answer['id'],answer['revision'],answer['committed'],answer['slice_z_mm']),
                         ('opening_evidence',route.rsplit('/',1)[1],revision,False,1000))
        self.assertNotIn('proposal_token',answer)
        self.assertNotIn('operation',answer)
        self.assertTrue(any("not usable open area" in item for item in answer["limitations"]))
        self.assertIn('not verified',answer['summary'])
        return answer

    def apply(self,route,revision,instruction):
        change={'revision':revision,'instruction':instruction}
        proposed=self.call(route+'/chat/propose',change)
        updated=self.call(route+'/chat/apply',{**change,'proposal_token':proposed['proposal_token']})
        self.assertEqual(updated['revision'],revision+1)
        return updated

    def test_measured_open_link_vs_door_below_shared_cut_and_unsupported_closed_span(self):
        self.launch()
        original=authored.original_drawing()
        high=self.upload_dxf(original)
        low=self.upload_dxf(original.replace(b'INTERIOR_DOOR D57 HOST=P17 HEIGHT=210',
                                            b'INTERIOR_DOOR D57 HOST=P17 HEIGHT=70'))
        before=self.snapshot()
        for row,good,area_value in ((high,True,804000.),(low,False,912000.)):
            route='/api/projects/'+row['id']
            frozen=self.call(route+'/export/step')
            report=self.evidence(route)
            ext=report['facade_apertures']
            self.assertEqual([(x['id'],x['gross_aperture_mm2'],x['unfilled_at_slice']) for x in ext],
                             [('W27',1000000.,True),('D31',2016000.,True)])
            self.assertEqual(report['shared_slice_pairs'],[{'openings':['W27','D31']}] if good else [])
            section=self.call(route+'/section?axis=z&coordinate_mm=1000')
            self.assertAlmostEqual(section['layer_area_mm2']['partition_p17'],area_value)
            material=[p['points_mm'] for p in section['paths'] if p['layer']=='partition_p17']
            self.assertEqual(any(vv.contains(loop,3600,2600) for loop in material),not good)
            dig={k:v for k,v in report.items() if k != 'summary'}
            self.assertEqual(self.call(route+'/chat/propose',{'revision':1,'instruction':'Check crossflow potential'}),
                             {**dig,'summary':report['summary']})
            self.reject(route+'/chat/apply',{'revision':1,'instruction':'Check opening exposure',
                        'proposal_token':'0'*64},422)
            self.reject(route+'/opening-evidence?revision=2',None,404)
            self.reject(route+'/opening-evidence?z=700',None,422)
            self.reject(route+'/chat/propose',{'revision':1,
                        'instruction':'Show opening evidence then move D31 50 mm east'},422)
            self.assertEqual(self.call(route+'/export/step'),frozen)
        doc=ezdxf.read(io.StringIO(original.decode('ascii')))
        msp=doc.modelspace()
        for e in list(msp):
            if e.dxf.layer=='ARCHI_PARTITION_OPENING_D57' or (
                    e.dxftype()=='TEXT' and e.dxf.text.startswith('INTERIOR_DOOR D57')):
                msp.delete_entity(e)
        out=io.StringIO()
        doc.write(out)
        with self.assertRaises(HTTPError) as fail:
            self.upload_dxf(out.getvalue().encode('ascii'))
        self.assertEqual(fail.exception.code,422)  # No invented closed/wall structural classification.
        self.assertEqual(self.snapshot(),before)

    def test_three_pockets_with_different_side_apertures_not_all_connected(self):
        self.launch()
        original=tee.original_tee('outer_aperture')
        doc=ezdxf.read(io.StringIO(original.decode('ascii')))
        msp=doc.modelspace()
        for e in msp:
            if e.dxf.layer=='ARCHI_OPENING_W28':
                e.dxf.start=(230,600,0)
                e.dxf.end=(150,600,0)
            if e.dxftype()=='TEXT' and e.dxf.text=='INTERIOR_DOOR D58 HOST=P18 HEIGHT=200':
                e.dxf.text='INTERIOR_DOOR D58 HOST=P18 HEIGHT=80'
        out=io.StringIO()
        doc.write(out)
        row=self.upload_dxf(out.getvalue().encode('ascii'))
        route='/api/projects/'+row['id']
        before=self.snapshot()
        result=self.evidence(route)
        self.assertEqual(sorted(o['id'] for o in result['facade_apertures'] if o['unfilled_at_slice']),
                         ['D31','W27','W28'])
        self.assertEqual(result['shared_slice_pairs'],[{'openings':['W28','D31']}])
        section=self.call(route+'/section?axis=z&coordinate_mm=1000')
        self.assertAlmostEqual(section['layer_area_mm2']['partition_p18'],314000.)
        branch,=[p['points_mm'] for p in section['paths'] if p['layer']=='partition_p18']
        self.assertTrue(vv.contains(branch,5500,4200))
        self.assertEqual(self.snapshot(),before)

    def test_court_is_not_a_facade_and_modeled_frames_glazing_are_excluded(self):
        self.launch()
        req={'brief':courtyard.CASES[0][1]}
        review=self.call('/api/brief/preview',req)
        row=self.call('/api/projects/from-brief',{**req,'review_token':review['review_token']})
        route='/api/projects/'+row['id']
        first=self.evidence(route)
        self.assertEqual(first['shared_slice_pairs'],[])
        self.assertEqual(first['facade_apertures'][0]['room_name'],'Morning Table')
        self.assertCountEqual([p['room_name'] for p in first['open_court_exposures']],
                              ['Loom Studio','Morning Table','Music Room','Print Archive'])
        self.apply(route,1,'Add window W73 to the west wall, station 4480 mm, width 1010 mm, height 1040 mm, sill 800 mm')
        self.apply(route,2,'Add window W62 to the east wall, station 2800 mm, width 600 mm, height 900 mm, sill 650 mm')
        snapshot=self.snapshot()
        unfilled=self.evidence(route,3)
        self.assertEqual([x['openings'] for x in unfilled['shared_slice_pairs']],
                         [['W62','W73'],['portal_entry','W73']])
        path=unfilled['shared_slice_pairs'][0]['interior_path']
        self.assertEqual((path[0]['node'],path[-1]['node']),('room_east','room_west'))
        self.assertEqual([x['via'] for x in path if x['via']],['portal_east','portal_west'])
        self.assertNotIn('outdoors',[x['node'] for x in path])
        self.assertEqual(self.snapshot(),snapshot)
        self.apply(route,3,'Apply timber grid to W73')
        framed=self.evidence(route,4)
        self.assertEqual(framed['shared_slice_pairs'],[])
        self.assertEqual(framed['facade_apertures'][-1]['model_fill'],'modeled_frame')
        self.apply(route,4,'Glaze W73')
        native=self.call(route+'/section?axis=z&coordinate_mm=1000')
        self.assertEqual(sum(k.startswith('glazing_w73') for k in native['layer_area_mm2']),3)
        before=self.snapshot()
        glazed=self.evidence(route,5)
        self.assertEqual(glazed['facade_apertures'][-1]['model_fill'],'modeled_glazing')
        self.assertEqual(glazed["facade_apertures"][-1]["real_operability"],"unknown")
        self.assertEqual(glazed['facade_apertures'][-1]['gross_aperture_mm2'],1050400.)
        self.assertEqual(glazed['shared_slice_pairs'],[])
        self.assertEqual(glazed['open_court_exposures'],first['open_court_exposures'])
        self.assertEqual(self.evidence(route,3),unfilled)
        delta=self.call(route+'/chat/propose',{'revision':5,
            'instruction':'Compare opening exposure from revision 3 to revision 4'})
        self.assertIn('removed: W62 ↔ W73, Entrance ↔ W73',delta['summary'])
        comparison=delta['comparison']
        self.assertEqual(comparison['shared_slice_pairs']['removed'],unfilled['shared_slice_pairs'])
        self.assertFalse(comparison['shared_slice_pairs']['added'])
        only,=comparison['facade_apertures']['changed']
        self.assertEqual((only['from']['id'],only['from']['model_fill'],only['to']['model_fill']),
                         ('W73','unfilled_geometry','modeled_frame'))
        self.assertFalse(any(comparison['open_court_exposures'].values()))
        self.assertEqual(self.snapshot(),before)

    def test_same_saved_locked_villa_compares_after_plain_english_edit_and_cold_reopen(self):
        from v4_midpoint_http import drawing,DOORS,MOVE,PAIR,CENTER

        server=self.launch()
        project=self.upload_dxf(drawing())
        route='/api/projects/'+project['id']
        for i,line in enumerate((*DOORS,MOVE,PAIR,CENTER,
                                  "Move the door on the longer divider 5 cm west"),1):
            self.apply(route,i,line)
        from rules import exterior_signature
        locked,updated=(self.call(route+f'?revision={i}') for i in (7,8))
        self.assertTrue(locked['policy']['exterior_locked'])
        self.assertTrue(updated['policy']['exterior_locked'])
        self.assertEqual(exterior_signature(locked['model']),exterior_signature(updated['model']))
        anchored=self.evidence(route,7)
        current=self.evidence(route,8)
        self.assertTrue(anchored['shared_slice_pairs'])
        self.assertEqual(anchored['shared_slice_pairs'],current['shared_slice_pairs'])
        self.assertEqual(anchored['facade_apertures'],current['facade_apertures'])
        first_step=self.call(route+'/export/step?revision=7')
        current_step=self.call(route+'/export/step?revision=8')
        self.assertNotEqual(first_step,current_step)
        foreign='/api/projects/'+self.upload_dxf(drawing())['id']
        before=self.snapshot()
        question='Compare opening exposure from revision 7 to revision 8'
        def check():
            result=self.call(route+'/chat/propose',{'revision':8,'instruction':question})
            self.assertEqual((result['kind'],result['revision'],result['id'],result['committed']),
                             ('opening_evidence',8,project['id'],False))
            comparison=result['comparison']
            self.assertEqual((comparison['from_revision'],comparison['to_revision'],comparison['slice_z_mm']),
                             (7,8,1000))
            self.assertEqual(comparison['from_slice_status'],'evaluated')
            self.assertTrue(all(not rows for rows in comparison['facade_apertures'].values()))
            self.assertTrue(all(not rows for rows in comparison['shared_slice_pairs'].values()))
            self.assertIn('airflow are not verified',result['summary'])
            self.assertNotIn('proposal_token',result)
            self.assertNotIn('operation',result)
            self.assertEqual(result,self.call(route+'/chat/propose',
                {'revision':8,'instruction':'What changed in opening exposure since revision 7?'}))
        check()
        for line in (question+' and unlock',question.replace('8','9'),
                     question.replace('8','7'),question.replace('7','08'),
                     question+' from another project'):
            self.reject(route+'/chat/propose',{'revision':8,'instruction':line},422)
        self.reject(foreign+'/chat/propose',{'revision':1,'instruction':question},422)
        self.reject(route+'/chat/propose',{'revision':7,'instruction':question},409)
        self.reject(route+'/chat/apply',{'revision':8,'instruction':question,'proposal_token':'0'*64},422)
        self.assertEqual(self.snapshot(),before)
        self.stop(server)
        self.launch()
        check()
        self.assertEqual(first_step,self.call(route+'/export/step?revision=7'))
        self.assertEqual(current_step,self.call(route+'/export/step?revision=8'))
        self.assertEqual(self.snapshot(),before)

    def test_slice_boundary_abstention_and_same_facade_exclusion(self):
        self.launch()
        original=authored.original_drawing()
        source=original.replace(b'PARTITION P17 THICKNESS=12 HEIGHT=270',b'PARTITION P17 THICKNESS=12 HEIGHT=100')
        source=source.replace(b'INTERIOR_DOOR D57 HOST=P17 HEIGHT=210',b'INTERIOR_DOOR D57 HOST=P17 HEIGHT=70')
        row=self.upload_dxf(source)
        route='/api/projects/'+row['id']
        evidence=self.evidence(route)
        self.assertEqual(evidence['slice_status'],'coincident_partition_top')
        self.assertEqual(evidence['shared_slice_pairs'],[])
        self.reject(route+'/section?axis=z&coordinate_mm=1000',None,422)
        context=dict(self.call(route+'/context')['design_context'],occupants=6)
        self.call(route+'/context',{'revision':1,'context':context})
        before=self.snapshot()
        answer=self.call(route+'/chat/propose',{'revision':2,
            'instruction':'Compare opening exposure from revision 1 to revision 2'})
        delta=answer['comparison']
        self.assertIsNone(delta['shared_slice_pairs'])
        self.assertIsNone(delta['open_court_exposures'])
        self.assertIn('Connection changes not assessed',answer['summary'])
        self.assertFalse(any(delta['facade_apertures'].values()))
        self.assertEqual(self.snapshot(),before)
        brief=('Rectangular shell 8000 mm by 6000 mm; walls 200 mm thick and 3000 mm high; '
               'slab 180 mm thick; Window W01 on south wall, center 1500 mm, width 900 mm, '
               'height 900 mm, sill 700 mm; Window W02 on south wall, center 5000 mm, width 950 mm, '
               'height 850 mm, sill 750 mm; Window W03 on north wall, center 3000 mm, width 1200 mm, '
               'height 900 mm, sill 1600 mm')
        row=self.call('/api/projects/from-brief',{'brief':brief})
        route='/api/projects/'+row['id']
        before=self.snapshot()
        result=self.evidence(route)
        self.assertEqual([o['id'] for o in result['facade_apertures'] if o['unfilled_at_slice']],['W01','W02'])
        self.assertEqual(result['shared_slice_pairs'],[])
        self.assertEqual(self.snapshot(),before)
