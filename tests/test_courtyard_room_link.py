"""An internal link removes material from only its actual adjacent-room host."""
import unittest
import fitz

import test_courtyard_authoring_intake as A
import test_courtyard_two_windows as H
import test_courtyard_rhino as R
import test_ifc as q
from test_dxf import read_step

CASES=(
 ('north and east','11.23 m','91 cm','2185 mm','northeast',('north','east'),
  (9851,6650,0,12924,6826,2990),(10775,6650,0,11685,6826,2185),349949600),
 ('west and south','157 cm','0.825 m','2135 mm','southwest',('south','west'),
  (164,1786,0,3042,1950,3050),(1157.5,1786,0,1982.5,1950,2135),288865500),
)
SCREEN=('Add an interior screen in the north room, axis x, from 10500 mm to 12050 mm, '
        'centerline 7500 mm, thickness 100 mm, height 2200 mm')


class CourtyardRoomLink(unittest.TestCase):
    h=H.CourtyardTwoWindows
    request=h.request
    setUp=h.setUp
    launch=h.launch
    stop=staticmethod(h.stop)
    call=h.call
    reject=h.reject
    snapshot=h.snapshot
    same=h.same
    reconstruct=h.reconstruct
    rhino_download=h.rhino_download
    parse=h.parse

    def source(self,case):
        body=A.request_for(case)
        token=self.call(A.PREVIEW,body)['review_token']
        return self.call(A.CREATE,{**body,'review_token':token})

    def test_native_internal_passage_signed_and_restored(self):
        self.launch()
        for cad,(pair,station,width,height,corner,sides,wall,void,removed) in zip(A.DATA,CASES):
            project=self.source(cad); at='/api/projects/'+project['id']
            host='room_divider_'+corner
            cmd=f'Add a passage between the {pair} rooms, station {station}, width {width}, height {height}'
            historical=self.call(at+'/export/step?revision=1'); state=self.snapshot()
            for bad in (cmd.replace(pair,'north and south'),cmd.replace(width,'59 cm'),
                        cmd.replace(station,'30000 mm'),cmd.replace(height,'3000 mm')):
                self.reject(at+'/chat/propose',{'revision':1,'instruction':bad},422)
            self.assertEqual(state,self.snapshot())
            self.call(at+'/layer-locks',{'revision':1,'target':{'kind':'layer','id':host},'locked':True})
            frozen=self.snapshot()
            self.reject(at+'/chat/propose',{'revision':2,'instruction':cmd},422)
            self.assertEqual(frozen,self.snapshot())
            self.call(at+'/layer-locks',{'revision':2,'target':{'kind':'layer','id':host},'locked':False})
            body={'revision':3,'instruction':cmd}; state=self.snapshot()
            offer=self.call(at+'/chat/propose',body); view=offer['preview']; link=view['room_link']
            self.assertEqual((link['id'],link['host'],link['nodes'],link['station_mm'],link['height_mm']),
                ('portal_room_link',host,['room_'+s for s in sides],[void[0],void[3]],void[5]))
            self.assertEqual([x['layer'] for x in view['meshes']],[host])
            self.assertAlmostEqual(view['change']['removed_mm3'],removed,delta=.01)
            self.assertEqual(view['change']['added_mm3'],0)
            self.assertEqual(state,self.snapshot())
            packet={**body,'proposal_token':offer['proposal_token']}
            self.reject(at+'/chat/apply',{**packet,'instruction':cmd+' .'},422)
            self.assertEqual(state,self.snapshot())
            current=self.call(at+'/chat/apply',packet)
            self.assertEqual((current['id'],current['revision'],current['policy']['exterior_locked']),
                             (project['id'],4,True))
            self.assertEqual(current['authoring_provenance'],project['authoring_provenance'])
            self.assertEqual([p for p in current['model']['portals'] if p['id']!='portal_room_link'],
                             project['model']['portals'])
            self.reject(at+'/chat/apply',packet,409)
            self.reject(at+'/chat/propose',{'revision':4,'instruction':cmd},422)
            if corner=='northeast':
                self.reject(at+'/chat/propose',{'revision':4,'instruction':SCREEN},422)
            before=read_step(historical,self.folder)
            after=read_step(self.call(at+'/export/step?revision=4'),self.folder)
            exact=q.cut(q.box(*wall),q.box(*void))
            key=lambda solid: tuple(round(x,3) for x in q.bounds(solid))
            old={key(s):s for s in before}; new={key(s):s for s in after}
            self.assertEqual(len(old),20)
            self.assertEqual(old.keys(),new.keys())
            for k in old:
                self.same(q.box(*wall) if k==wall else old[k],old[k])
                self.same(exact if k==wall else old[k],new[k])
            self.assertAlmostEqual(q.common_volume(new[wall],q.box(*void)),0,delta=.01)
            if q.ifcopenshell is not None:
                self.assertIn('ifc',current['export_formats'])
                files=[q.ifcopenshell.file.from_string(self.call(at+f'/export/ifc?revision={rev}').decode('ascii')) for rev in (1,4)]
                index=[{r.RelatedOpeningElement.Tag:r for r in f.by_type('IfcRelVoidsElement')} for f in files]
                self.assertEqual(set(index[1])-set(index[0]),{'portal_room_link'})
                for mark,row in index[0].items():
                    self.assertEqual(row.RelatedOpeningElement.GlobalId,index[1][mark].RelatedOpeningElement.GlobalId)
                rel=index[1]['portal_room_link']; self.assertEqual(rel.RelatingBuildingElement.Tag,host)
                self.assertEqual(rel.RelatedOpeningElement.ObjectType,'Unfilled room-to-room passage')
                self.assertFalse(rel.RelatedOpeningElement.HasFillings)
                self.same(q.read_brep(rel.RelatingBuildingElement,q.settings()),exact)
            if R.rh is not None:
                self.assertIn('3dm',current['export_formats'])
                self.same(self.rhino_download(at,4,{host})[host],exact)
            dx=self.parse(self.call(at+'/export/dxf?revision=4'))
            self.assertTrue(any(e.dxftype()=='TEXT' and 'UNFILLED ROOM-TO-ROOM PASSAGE' in e.dxf.text for e in dx.modelspace()))
            with fitz.open(stream=self.call(at+'/export/drawing-set?revision=4'),filetype='pdf') as pdf:
                self.assertIn('Unfilled room-to-room passage',pdf[0].get_text())
            for fmt in ('dxf-model','pdf'):
                self.reject(at+f'/export/{fmt}?revision=4',None,422)
            self.assertEqual(self.call(at+'/export/step?revision=1'),historical)
            body={'revision':4,'restore_from':1}; state=self.snapshot()
            restore=self.call(at+'/restore/propose',body)
            self.assertEqual([x['layer'] for x in restore['changed_layers']],[host])
            self.assertEqual(state,self.snapshot())
            restored=self.call(at+'/restore/apply',{**body,'proposal_token':restore['proposal_token']})
            self.assertTrue(restored['policy']['exterior_locked'])
            self.assertEqual((restored['revision'],restored['model']),(5,project['model']))
            for solid in read_step(self.call(at+'/export/step?revision=5'),self.folder):
                self.same(old[key(solid)],solid)
