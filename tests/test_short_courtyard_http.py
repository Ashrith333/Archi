"""A bounded short brief never silently turns a requirement into a room name."""
import unittest

import test_courtyard_workflow as long_tests
import test_ifc as geom
from test_dxf import read_step

BASE='Design a single-storey courtyard house with four rooms and covered walk'
EXPLICIT=('Create me a single storey courtyard house with 4 rooms and a covered walkway; '
          'the footprint is 13.06 m east–west by 856 cm north–south; open court 4080 mm × 8.75 ft; '
          'plot 1620 cm by 13.25 m; the entrance is on the north side; rooms north "Atelier 2", '
          'east "Breakfast", south "Common Room", west "Reading".')
PLOT=BASE+'; plot 1420 cm × 10.20 m; front entrance east'
ROOMS='; rooms north "North Studio", east "Dining", south "Entry Hall", west "Archive"'
REVIEW_FIELDS=('mode','choices','assumptions','plot_bound_mm','constraints','notes')


class ShortCourtyardHttp(unittest.TestCase):
    request=long_tests.CourtyardWorkflow.request
    setUp=long_tests.CourtyardWorkflow.setUp
    launch=long_tests.CourtyardWorkflow.launch
    stop=staticmethod(long_tests.CourtyardWorkflow.stop)
    call=long_tests.CourtyardWorkflow.call
    reject=long_tests.CourtyardWorkflow.reject
    snapshot=long_tests.CourtyardWorkflow.snapshot

    def review(self,text,overrides=None):
        body={'brief':text}
        if overrides is not None:
            body['overrides']=overrides
        return self.call('/api/brief/preview',body)

    def check_entry(self,at,revision,side):
        # Complete portal prism, not a decorative plan marker.
        north=(6080,8380,0,6980,8560,2169)
        south=(6080,0,0,6980,180,2169)
        solids=read_step(self.call(at+f'/export/step?revision={revision}'),self.folder)
        self.assertEqual(len(solids),20)
        for label,rect in (('north',north),('south',south)):
            probe=geom.box(*rect)
            expected=0 if side==label else 180*900*2169
            self.assertAlmostEqual(sum(geom.common_volume(s,probe) for s in solids),expected,delta=1)
        y0,y1=(8380,8560) if side=='north' else (0,180)
        lintel=geom.box(6420,y0,2210,6520,y1,2230)
        self.assertAlmostEqual(sum(geom.common_volume(s,lintel) for s in solids),100*180*20,delta=1)

    def test_typed_and_derived_sources_reviewer_token_and_durable_entry_history(self):
        server=self.launch()
        frozen=self.snapshot()
        bad=[BASE.replace('four rooms','5 rooms'),BASE.replace('single-storey','two-storey'),
             BASE+'; plot 9 m by 9 m; footprint 14 m by 9 m',BASE+'; open court 4 by 3 m',
             BASE+'; plot 16 yards by 10 m',BASE+'; entrance east; entrance west',
             BASE+ROOMS.replace('"Archive"','"NORTH STUDIO"'),
             BASE+ROOMS+'; site levels are confirmed',BASE+ROOMS+'; certified for construction']
        for extra in (' and add a second storey',' plus a fifth room',' approved by planning',' and entrance north'):
            bad.extend((BASE+ROOMS+extra,BASE+ROOMS.replace('"','')+extra))
        for text in bad:
            with self.subTest(text=text):
                self.reject('/api/brief/preview',{'brief':text},422)
                self.reject('/api/projects/from-brief',{'brief':text,'review_token':'invalid'},422)
        first=self.review(EXPLICIT)
        plot=self.review(PLOT)
        self.assertEqual((first['kind'],first['mode']),('courtyard_review','short'))
        self.assertEqual(first['plot_bound_mm'],[16200,13250])
        self.assertEqual(first['model']['input']['entry_side'],'north')
        self.assertEqual(first['model']['input']['room_names']['north'],'Atelier 2')
        rows={r['field']:r for r in first['choices']}
        for name,mm in (('length',13060),('depth',8560),('court_length',4080),('court_depth',2667)):
            self.assertEqual((rows[name]['value'],rows[name]['source']),(mm,'user_supplied'))
        self.assertEqual(rows['entry_side']['source'],'user_supplied')
        self.assertTrue(all(rows['room_'+s]['source']=='user_supplied' for s in ('north','south','east','west')))
        derived={r['field']:r for r in plot['choices']}
        self.assertEqual((derived['length']['value'],derived['length']['source']),(12200,'preset_constrained_by_plot'))
        self.assertEqual((derived['depth']['value'],derived['depth']['source']),(8200,'concept_preset'))
        self.assertIn('not verified setbacks',derived['length']['note'])
        self.assertEqual(plot['plot_bound_mm'],[14200,10200])
        self.reject('/api/brief/preview',{'brief':PLOT,'overrides':{'length':14201}},422)
        self.reject('/api/brief/preview',{'brief':PLOT,'overrides':{'setbacks_verified':True}},422)
        self.reject('/api/brief/preview',{'brief':PLOT,'overrides':{'door_height':True}},422)
        self.reject('/api/projects/from-brief',{'brief':EXPLICIT},422)
        override={'door_height':2169,'entry_side':'south'}
        revised=self.review(EXPLICIT,override)
        values={r['field']:r for r in revised['choices']}
        self.assertEqual({k for k,r in values.items() if r['source']=='review_override'},set(override))
        self.assertEqual({k:values[k] for k in rows.keys()-override.keys()},
                         {k:rows[k] for k in rows.keys()-override.keys()})
        self.assertEqual(revised['constraints'],first['constraints'])
        original={'brief':EXPLICIT,'review_token':revised['review_token'],'overrides':override}
        for body in ({**original,'overrides':{'door_height':2168,'entry_side':'south'}},
                     {**original,'brief':EXPLICIT+' '},
                     {**original,'review_token':first['review_token']},
                     {**original,'review_token':plot['review_token']},
                     {k:v for k,v in original.items() if k!='overrides'},
                     {**original,'model':revised['model']}):
            self.reject('/api/projects/from-brief',body,422)
        self.assertEqual(self.snapshot(),frozen)
        approved=self.call('/api/projects/from-brief',original)
        at='/api/projects/'+approved['id']
        self.assertEqual(approved['model'],revised['model'])
        record=self.call(at)['courtyard_review']
        self.assertEqual({k:record[k] for k in REVIEW_FIELDS},{k:revised[k] for k in REVIEW_FIELDS})
        self.assertEqual(record['current_entry'],{'side':'south','source':'reviewed_initial'})
        self.check_entry(at,1,'south')
        move={'revision':1,'instruction':'Move the entrance to the north side'}
        proposal=self.call(at+'/chat/propose',move)
        current=self.call(at+'/chat/apply',{**move,'proposal_token':proposal['proposal_token']})
        self.assertEqual((current['id'],current['revision']),(approved['id'],2))
        self.check_entry(at,2,'north')
        self.assertEqual(self.call('/api/projects/from-brief',original)['revision'],2)
        # Explicit full courtyard briefs still use their original review API.
        long=long_tests.CASES[0][1]
        exact=self.review(long)
        full=self.call('/api/projects/from-brief',{'brief':long,'review_token':exact['review_token']})
        self.assertEqual(full['model']['input']['entry_side'],'east')
        self.assertEqual(full['model']['input']['dimensions_mm']['length'],12340)
        self.stop(server)
        self.launch()
        frozen=self.snapshot()
        self.reject('/api/projects/from-brief',original,422)
        now=self.call(at)['courtyard_review']
        was=self.call(at+'?revision=1')['courtyard_review']
        self.assertEqual(was,record)
        self.assertEqual({k:now[k] for k in REVIEW_FIELDS},{k:record[k] for k in REVIEW_FIELDS})
        self.assertEqual(now['current_entry'],{'side':'north','source':'explicit_edit'})
        self.assertEqual(self.snapshot(),frozen)
        raw=''.join(p.read_text() for p in self.store.rglob('revision.json'))
        for secret in (EXPLICIT,revised['review_token'],first['review_token']):
            self.assertNotIn(secret,raw)
