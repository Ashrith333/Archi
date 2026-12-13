"""Measured off-center rooms keep the independently drawn original opening stations."""
import base64
import io
import unittest
import ezdxf
import fitz

from test_courtyard_authoring_intake import DATA, PREVIEW, CREATE, authored
import test_courtyard_two_windows as helper
import test_ifc as q
from test_dxf import read_step

RECT={
 'COURT':(4900,2875,8900,5325),'WALK_OUTER':(3775,1750,10025,6450),
 'ROOM_NORTH':(176,6626,12924,8424),'ROOM_EAST':(10201,1750,12924,6450),
 'ROOM_SOUTH':(176,176,12924,1574),'ROOM_WEST':(176,1750,3599,6450),
 'WALL_WALK_WALL_NORTH':(3599,6450,10201,6626),'WALL_WALK_WALL_EAST':(10025,1750,10201,6450),
 'WALL_WALK_WALL_SOUTH':(3599,1574,10201,1750),'WALL_WALK_WALL_WEST':(3599,1750,3775,6450),
 'WALL_ROOM_DIVIDER_NORTHEAST':(10201,6450,12924,6626),
 'WALL_ROOM_DIVIDER_NORTHWEST':(176,6450,3599,6626),
 'WALL_ROOM_DIVIDER_SOUTHEAST':(10201,1574,12924,1750),
 'WALL_ROOM_DIVIDER_SOUTHWEST':(176,1574,3599,1750),
 'PORTAL_NORTH':(6130,6450,6970,6626),'PORTAL_EAST':(10025,3880,10201,4720),
 'PORTAL_SOUTH':(6130,1574,6970,1750),'PORTAL_WEST':(3599,3880,3775,4720),
}
LINK='Add a passage between the north and east rooms, station 11.23 m, width 91 cm, height 2185 mm'


def measured(bad=None):
    doc=ezdxf.read(io.StringIO(authored(DATA[0]).decode('ascii')))
    for ent in doc.modelspace():
        if ent.dxftype()=='TEXT' and ent.dxf.text=='ARCHI COURTYARD AUTHORING V1' and bad!='legacy_marker':
            ent.dxf.text='ARCHI COURTYARD AUTHORING V2'
        tag=ent.dxf.layer.removeprefix('ARCHI_')
        if ent.dxftype()!='LWPOLYLINE' or tag not in RECT or bad=='centered':
            continue
        a,b,c,d=RECT[tag]
        if tag==bad:
            a+=4; c+=4
        ent.set_points([((x-6340)/10,(y+2870)/10) for x,y in ((a,b),(c,b),(c,d),(a,d))],format='xy')
    buf=io.StringIO();doc.write(buf)
    return {'dxf_base64':base64.b64encode(buf.getvalue().encode('ascii')).decode('ascii')}


class CourtyardOffset(unittest.TestCase):
    H=helper.CourtyardTwoWindows
    request=H.request
    setUp=H.setUp
    launch=H.launch
    stop=staticmethod(H.stop)
    call=H.call
    reject=H.reject
    snapshot=H.snapshot
    same=H.same

    def test_measured_offset_survives_review_and_native_internal_edit(self):
        self.launch(); clean=self.snapshot()
        for defect in ('centered','legacy_marker','ROOM_EAST','PORTAL_NORTH','WALL_WALK_WALL_WEST'):
            self.reject(PREVIEW,measured(defect),422)
        body=measured(); offer=self.call(PREVIEW,body)
        graph=offer['model']
        self.assertEqual(graph['input']['court_center_mm'],[6900,4100])
        self.assertEqual(graph['court']['rect_mm'],list(RECT['COURT']))
        self.assertEqual({r['id']:r['area_mm2'] for r in graph['rooms']},
          {'room_north':22920904,'room_east':12798100,'room_south':17821704,'room_west':16088100})
        self.assertEqual({p['id']:p['station_mm'] for p in graph['portals']},
          {'portal_north':[6130,6970],'portal_east':[3880,4720],'portal_south':[6130,6970],
           'portal_west':[3880,4720],'portal_entry':[3880,4720]})
        self.reject(CREATE,body,422)
        self.reject(CREATE,{**measured('ROOM_EAST'),'review_token':offer['review_token']},422)
        self.assertEqual(self.snapshot(),clean)
        p=self.call(CREATE,{**body,'review_token':offer['review_token']}); at='/api/projects/'+p['id']
        self.assertTrue(p['policy']['exterior_locked'])
        evidence=p['authoring_provenance']; self.assertEqual(evidence['profile'],'ARCHI COURTYARD AUTHORING V2')
        self.assertEqual(evidence['source_origin_mm'],[-6340,2870])
        self.assertEqual(evidence['mm_per_source_unit'],10)
        def native(revision):
            return read_step(self.call(at+f'/export/step?revision={revision}'),self.folder)
        archived=self.call(at+'/export/step?revision=1'); old=native(1)
        with fitz.open(stream=self.call(at+'/export/drawing-set?revision=1'),filetype='pdf') as pdf:
            text=' '.join(page.get_text() for page in pdf)
            self.assertIn('Cut X = 6900 mm',text)
            self.assertIn('Cut Y = 4100 mm',text)
        if q.ifcopenshell is not None:
            self.assertIn('ifc',p['export_formats'])
            xml=q.ifcopenshell.file.from_string(self.call(at+'/export/ifc?revision=1').decode('ascii'))
            self.assertEqual(len(xml.by_type('IfcRelVoidsElement')),7)
        for probe,want in (((4640,4090,-50,4660,4110,-40),4000),
                           ((8740,4090,-50,8760,4110,-40),0),
                           ((8740,4090,2680,8760,4110,2690),0)):
            self.assertAlmostEqual(sum(q.common_volume(s,q.box(*probe)) for s in old),want,delta=.01)
        self.reject(at+'/chat/propose',{'revision':1,'instruction':'Move the entrance to the north side'},422)
        state=self.snapshot(); ask={'revision':1,'instruction':LINK}
        proposal=self.call(at+'/chat/propose',ask)
        self.assertEqual(state,self.snapshot())
        current=self.call(at+'/chat/apply',{**ask,'proposal_token':proposal['proposal_token']})
        self.assertEqual(current['authoring_provenance'],evidence)
        self.assertTrue(current['policy']['exterior_locked'])
        self.assertEqual(current['model']['input'],graph['input'])
        self.assertEqual(self.call(at+'/export/step?revision=1'),archived)
        key=lambda s: tuple(round(x,3) for x in q.bounds(s))
        prior,later=({key(s):s for s in archive} for archive in (old,native(2)))
        self.assertEqual(prior.keys(),later.keys()); self.assertEqual(len(prior),20)
        divider=(10201,6450,0,12924,6626,2990)
        aperture=q.box(10775,6450,0,11685,6626,2185)
        for k,s in prior.items():
            self.same(q.cut(q.box(*divider),aperture) if k==divider else s,later[k])
