"""Pure check of a three-bay corridor, NOT a V3/V4 partition operation."""
from itertools import permutations, combinations
from copy import deepcopy
from layout_v3_certificate import fields,sizes,need,validate_shell
import re

def _touch(a,b):
    return all(a[i]<=b[i+2] and b[i]<=a[i+2] for i in range(2))

def _overlap(a,b):
    n=len(a)//2
    return all(a[i]<b[i+n] and b[i]<a[i+n] for i in range(n))

def _box(rect,lo,hi):
    return [*rect[:2],lo,*rect[2:],hi]

def _frame(shell,side,right):
    L,D,t=shell['length'],shell['depth'],shell['thickness']
    W,H=(L,D) if side in ('north','south') else (D,L)
    def world(x,y):
        u,v=(W-t-x if right else t+x),t+y
        if side=='south':return u,v
        if side=='east':return L-v,u
        if side=='north':return L-u,D-v
        return v,D-u
    def rectangle(x,y,X,Y):
        a,b=world(x,y);c,d=world(X,Y)
        return [min(a,c),min(b,d),max(a,c),max(b,d)]
    return W-2*t,H-2*t,rectangle

def _opening_band(shell,aperture):
    t=shell['thickness'];L=shell['length'];D=shell['depth']
    lo=aperture['center']-aperture['width']/2
    hi=aperture['center']+aperture['width']/2
    return {'south':[lo,0,hi,t],'east':[L-t,lo,L,hi],'north':[lo,D-t,hi,D],
            'west':[0,lo,t,hi]}[aperture['wall']]

def _area(r):
    return (r[2]-r[0])*(r[3]-r[1])

def preview(req):
    fields(req,'unit revision exterior_locked model entry corridor rooms doors access locked_solids')
    need(req['unit']=='mm' and req['exterior_locked'] is True and type(req['revision']) is int
         and req['revision']>0,'Require locked rectangular source revision in mm.')
    shell=req['model']; t=shell.get('thickness') if type(shell) is dict else None
    entry,_=validate_shell(shell,req['entry'])
    height=shell['height']
    lane=req['corridor'];access=req['access']
    fields(lane,'side width spine split jamb')
    sizes(lane,'width spine split jamb')
    fields(access,'width height');sizes(access,'width height')
    need(lane['side'] in ('left','right'),'Choose corridor side facing inward from the entry.')
    W,H,rect=_frame(shell,entry['wall'],lane['side']=='right')
    C=lane['width'];B=C+lane['spine'];S=lane['split'];j=lane['jamb']
    p,h=access['width'],access['height']
    need(C>=p and W-B>=p and h<=entry['height'],'Insufficient clear width or entry height.')
    entry_band=_opening_band(shell,entry)
    expected=rect((C-entry['width'])/2,-t,(C+entry['width'])/2,0)
    need(entry['width']<=C and expected==entry_band,'Entry must center on the corridor without moving it.')
    openings=[_opening_band(shell,o) for o in shell['openings']]
    rooms=req['rooms'];doors=req['doors']
    need(type(rooms) is list and type(doors) is list and len(rooms)==len(doors)==3,
         'Exactly three full-depth room bays and three measured spine openings.')
    ids=set()
    def mark(name):
        need(type(name) is str and re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,31}',name)
             and name.lower() not in ids,'Use unique short identifiers.')
        ids.add(name.lower())
    for a in shell['openings']:mark(a['id'])
    for r in rooms:
        fields(r,'id width run');sizes(r,'width run');mark(r['id'])
        need(r['width']==W-B,'Room width and reserved wall must match the protected envelope.')
    need(sum(r['run'] for r in rooms)+2*S==H,'Room runs plus two dividers must exactly fill the interior.')
    for d in doors:
        fields(d,'id station width height');sizes(d,'station width height');mark(d['id'])
        need(re.fullmatch('D[0-9]{1,4}',d['id']) and p<=d['width'] and h<=d['height']<height,
             'Each aperture must admit the specified width and height and preserve a lintel.')
    doors=sorted(doors,key=lambda d:d['station'])
    locks=req['locked_solids']
    need(type(locks) is list and len(locks)<=8,'Up to eight fixed, full-height rectangular room obstructions.')
    locked={}
    for block in locks:
        fields(block,'id room x y width depth');sizes(block,'x y width depth');mark(block['id'])
        need(block['room'] in [r['id'] for r in rooms],'Explicitly name the obstructed room.')
        x,y=block['x'],block['y']
        locked[block['id']]=[x,y,x+block['width'],y+block['depth']]
    need(not any(_touch(a,b) for a,b in combinations(locked.values(),2)),'Locked obstructions touch or overlap.')
    wall=rect(C,0,B,H)
    need(not any(_touch(wall,o) for o in openings),'Spine touches a projected exterior aperture.')
    lane_rect=rect(0,0,C,H)
    trunk=_box(rect((C-p)/2,-t,(C+p)/2,H),0,h)
    def arrange(order):
        bays={};dividers=[];branches={};apertures=[];materials=[];y=0;last=0
        for i,(r,d) in enumerate(zip(order,doors)):
            k=r['id'];end=y+r['run'];z=d['station']
            low=z-d['width']/2;high=z+d['width']/2
            if low<y+j or high>end-j:return 'opening invades required jamb or divider'
            bays[k]=rect(B,y,W,end)
            branches[k]=_box(rect((C-p)/2,z-p/2,B+p,z+p/2),0,h)
            opening=rect(C,low,B,high)
            apertures.append(dict(id=d['id'],room=k,void=_box(opening,0,d['height'])))
            materials.extend([_box(rect(C,last,B,low),0,height),_box(opening,d['height'],height)])
            last=high
            if i<2:
                separator=rect(B,end,W,end+S)
                if any(_touch(separator,o) for o in openings):return 'divider touches projected exterior aperture'
                dividers.append(separator)
                materials.append(_box(separator,0,height))
            y=end+S
        materials.append(_box(rect(C,last,B,H),0,height))
        regions=[lane_rect,wall,*dividers,*bays.values()]
        need(sum(map(_area,regions))==W*H and not any(_overlap(a,b) for a,b in combinations(regions,2)),
             'Coverage check failed.')
        usable={k:_area(v) for k,v in bays.items()}
        for solid in locks:
            room=solid['room'];boundary=bays[room];obstacle=locked[solid['id']]
            if not all(boundary[i]<obstacle[i]<obstacle[i+2]<boundary[i+2] for i in (0,1)):
                return 'locked solid outside declared room or on wall'
            usable[room]-=_area(obstacle)
            materials.append(_box(obstacle,0,height))
        if any(_overlap(a,b) for a,b in combinations(materials,2)):
            return 'material clash'
        if any(_overlap(m,v['void']) for m in materials for v in apertures):
            return 'aperture occupied'
        if any(_overlap(m,r) for m in materials for r in [trunk,*branches.values()]):
            return 'locked material interrupts access'
        for k,branch in branches.items():
            need(_overlap(trunk,branch) and _overlap(branch,_box(bays[k],0,h)),
                 'Branch must connect its room to the unbroken entry prism.')
        return dict(entry_order=list(bays),rooms=bays,unobstructed_area_mm2=usable,
                    corridor=lane_rect,spine=wall,dividers=dividers,openings=apertures,
                    occupied_boxes=materials,trunk=trunk,branches=branches)
    candidates=[];refused=[]
    for order in permutations(sorted(rooms,key=lambda r:r['id'])):
        result=arrange(order)
        if isinstance(result,str):refused.append(dict(order=[r['id'] for r in order],reason=result))
        else:candidates.append(result)
    return dict(scope='analytic_corridor_only',unit='mm',revision=req['revision'],shell=deepcopy(shell),
                locked_footprints=locked,preview_only=True,native_verified=False,committed=False,
                status='feasible' if candidates else 'no_fit',candidates=candidates,refused=refused)
