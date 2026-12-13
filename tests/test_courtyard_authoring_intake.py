"""Independently authored CAD plans survive signed and native readback."""
import base64
import io
import unittest
import ezdxf
import test_courtyard_two_windows as helper
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

PREVIEW='/api/courtyard-dxf/preview'
CREATE='/api/projects/from-courtyard-dxf'
SIDES=('north','east','south','west')
DATA=(
    ((13100,8600,4000,2450,1125,176,2990,183,139,2670,840,2070),'east',5,10,(-6340,2870),
     (('W48','east',2640,913,1070,1015),('W73','west',4460,998,860,1085))),
    ((11720,8960,3278,3030,1015,164,3050,165,138,2815,802,2090),'north',6,1000,(17250,-4450),
     (('W21','north',3260,925,1210,1090),('W83','south',7750,1110,870,1060))),
)
ADD=('Add an interior screen in the north room, axis x, from 2000 mm to 4550 mm, centerline 7620 mm, '
     'thickness 116 mm, height 2490 mm, with passage at 3220 mm, width 870 mm, height 2075 mm')


def authored(case,bad=None,author='ORIGINAL-SYNTHETIC-AUTHOR'):
    d,entry,code,factor,origin,windows=case
    L,D,C,E,w,t,h,s,roof,head,dw,dh=d
    c0,c1=((L-C)/2,(D-E)/2),((L+C)/2,(D+E)/2)
    x,y,X,Y=c0[0]-w,c0[1]-w,c1[0]+w,c1[1]+w
    f=ezdxf.new('R2010')
    f.units=code if bad!='units' else 0
    f.header['$LASTSAVEDBY']=author
    m=f.modelspace()
    def pos(a,b):
        return ((a+origin[0])/factor,(b+origin[1])/factor)
    def rect(layer,bounds):
        a,b,A,B=bounds
        if bad==layer:
            if layer.startswith('ARCHI_WINDOW_') and next(k[1] for k in windows if layer.endswith(k[0])) in ('north','south'):
                b+=3
            else:
                a+=3
        pts=[pos(a,b),pos(A,b),pos(A,B),pos(a,B)]
        if code==6:
            pts=[pts[i] for i in (2,1,0,3)]
        if layer not in f.layers:
            f.layers.new(layer)
        m.add_lwpolyline(pts,close=True,dxfattribs={'layer':layer})
    rect('ARCHI_ENVELOPE',(0,0,L,D))
    rect('ARCHI_COURT',(*c0,*c1))
    rect('ARCHI_WALK_OUTER',(x,y,X,Y))
    rooms={'north':(t,Y+t,L-t,D-t),'east':(X+t,y,L-t,Y),'south':(t,t,L-t,y-t),'west':(t,y,x-t,Y)}
    for side,foot in rooms.items():
        rect('ARCHI_ROOM_'+side.upper(),foot)
    outer={'south':(0,0,L,t),'north':(0,D-t,L,D),'east':(L-t,t,L,D-t),'west':(0,t,t,D-t)}
    inner={'south':(x-t,y-t,X+t,y),'north':(x-t,Y,X+t,Y+t),'east':(X,y,X+t,Y),'west':(x-t,y,x,Y)}
    crosses={'southwest':(t,y-t,x-t,y),'southeast':(X+t,y-t,L-t,y),
             'northwest':(t,Y,x-t,Y+t),'northeast':(X+t,Y,L-t,Y+t)}
    for group,entries in (('OUTSIDE',outer),('WALK_WALL',inner),('ROOM_DIVIDER',crosses)):
        for side,bo in entries.items():
            rect(f'ARCHI_WALL_{group}_{side.upper()}',bo)
    def aperture(host,side,station,width):
        a,b,A,B=host
        lo,hi=station-width/2,station+width/2
        return (lo,b,hi,B) if side in ('north','south') else (a,lo,A,hi)
    for side,bo in inner.items():
        rect('ARCHI_PORTAL_'+side.upper(),aperture(bo,side,(L if side in ('north','south') else D)/2,dw))
    rect('ARCHI_PORTAL_ENTRY',aperture(outer[entry],entry,(L if entry in ('north','south') else D)/2,dw))
    f.layers.new('ARCHI_NOTES')
    lines=['ARCHI COURTYARD AUTHORING V1','FFL=0',f'WALL_HEIGHT={h/factor:.10f}',
           f'SLAB_THICKNESS={s/factor:.10f}',f'CANOPY_DEPTH={roof/factor:.10f}',
           f'CANOPY_UNDERSIDE={head/factor:.10f}',f'DOOR_HEIGHT={dh/factor:.10f}']
    if bad=='datum':
        lines.remove('FFL=0')
    for side,room in zip(SIDES,('North Studio','Dining Workshop','Quiet Salon','Private Archive')):
        lines.append(f'ROOM {side.upper()}={room}')
    for mark,side,center,width,sill,height in windows:
        rect(f'ARCHI_WINDOW_{mark}',aperture(outer[side],side,center,width))
        lines.append(f'WINDOW {mark} SILL={sill/factor:.10f} HEIGHT={height/factor:.10f}')
    for i,line in enumerate(lines):
        m.add_text(line,dxfattribs={'layer':'ARCHI_NOTES','insert':pos(100,D+100*i)})
    if bad=='extra':
        m.add_line(pos(0,0),pos(250,27))
    o=io.StringIO()
    f.write(o)
    return o.getvalue().encode('ascii')


def request_for(case,bad=None,author='ORIGINAL-SYNTHETIC-AUTHOR'):
    return {'dxf_base64':base64.b64encode(authored(case,bad,author)).decode('ascii')}


class CourtyardAuthoringIntake(unittest.TestCase):
    request=helper.CourtyardTwoWindows.request
    setUp=helper.CourtyardTwoWindows.setUp
    launch=helper.CourtyardTwoWindows.launch
    stop=staticmethod(helper.CourtyardTwoWindows.stop)
    call=helper.CourtyardTwoWindows.call
    reject=helper.CourtyardTwoWindows.reject
    snapshot=helper.CourtyardTwoWindows.snapshot
    apply=helper.CourtyardTwoWindows.apply
    same=helper.CourtyardTwoWindows.same

    def physical(self,bodies,case):
        d,entry,_,_,_,windows=case
        L,D,C,E,w,t,h,s,roof,head,dw,dh=d
        self.assertEqual(len(bodies),20)
        self.assertTrue(all(q.BRepCheck_Analyzer(s,True).IsValid() for s in bodies))
        court=q.box((L-C)/2,(D-E)/2,-s,(L+C)/2,(D+E)/2,h)
        self.assertAlmostEqual(sum(q.common_volume(s,court) for s in bodies),0,delta=1)
        self.assertAlmostEqual(sum(q.volume(x) for x in bodies if abs(q.bounds(x)[2]+s)<.01),(L*D-C*E)*s,delta=1)
        for mark,side,station,width,sill,height in windows:
            a,b=station-width/2,station+width/2
            prism=lambda lo,hi:{'north':(lo,D-t,sill,hi,D,sill+height),
                'south':(lo,0,sill,hi,t,sill+height),'east':(L-t,lo,sill,L,hi,sill+height),
                'west':(0,lo,sill,t,hi,sill+height)}[side]
            hole=q.box(*prism(a,b))
            jamb=q.box(*prism(a-30,a-10))
            self.assertAlmostEqual(sum(q.common_volume(x,hole) for x in bodies),0,delta=1)
            self.assertAlmostEqual(sum(q.common_volume(x,jamb) for x in bodies),t*20*height,delta=1)

    def test_original_two_unit_authoring_signed_and_exterior_stays_exact(self):
        self.launch()
        for idx,case in enumerate(DATA):
            initial=self.snapshot()
            body=request_for(case)
            self.reject(CREATE,body,422)
            for defect in ('ARCHI_ROOM_NORTH','ARCHI_WALL_OUTSIDE_EAST','ARCHI_PORTAL_EAST',
                           f'ARCHI_WINDOW_{case[-1][0][0]}','datum','units','extra'):
                self.reject(PREVIEW,request_for(case,defect),422)
            offer=self.call(PREVIEW,body)
            self.assertFalse(offer['committed'])
            self.assertEqual(offer['kind'],'courtyard_authoring_review')
            self.assertEqual(offer['provenance'],{'profile':'ARCHI COURTYARD AUTHORING V1','source_unit':('cm','m')[idx],
                'mm_per_source_unit':case[3],'source_origin_mm':list(case[4]),'measured_entities':26})
            self.assertEqual(offer['model']['input']['entry_side'],case[1])
            self.assertEqual(offer['model']['input']['dimensions_mm']['length'],case[0][0])
            signed={**body,'review_token':offer['review_token']}
            self.reject(CREATE,{**request_for(case,author='SYNTHETIC-CHANGED-AUTHOR'),'review_token':offer['review_token']},422)
            self.assertEqual(self.snapshot(),initial)
            p=self.call(CREATE,signed)
            at='/api/projects/'+p['id']
            self.assertEqual((p['revision'],p['model']),(1,offer['model']))
            self.assertTrue(p['policy']['exterior_locked'])
            self.assertEqual(p['authoring_provenance'],offer['provenance'])
            self.assertEqual(self.call(CREATE,signed)['id'],p['id'])
            before=self.call(at+'/export/step?revision=1')
            old=read_step(before,self.folder)
            self.physical(old,case)
            with_import=self.snapshot()
            self.reject(at+'/chat/propose',{'revision':1,'instruction':f'Move the entrance to the {"north" if idx==0 else "east"} side'},422)
            self.assertEqual(self.snapshot(),with_import)
            if idx==0:
                self.assertEqual(self.apply(at,1,ADD)['revision'],2)
                latest=self.apply(at,2,'Move passage D01 to station 3360 mm')
                self.assertTrue(latest['policy']['exterior_locked'])
                after=read_step(self.call(at+'/export/step?revision=3'),self.folder)
                self.assertEqual(len(after),21)
                for original in old:
                    same,=[s for s in after if v.close(q.bounds(s),q.bounds(original),.01)]
                    self.same(original,same)
                part,=read_step(self.call(at+'/export/step?revision=3&layers=partition_p01'),self.folder)
                expected=q.cut(q.box(2000,7562,0,4550,7678,2490),q.box(2925,7562,0,3795,7678,2075))
                self.same(part,expected)
                self.assertEqual(self.call(at+'/export/step?revision=1'),before)
            self.assertNotIn('ORIGINAL-SYNTHETIC-AUTHOR',''.join(f.read_text() for f in self.store.rglob('revision.json')))
