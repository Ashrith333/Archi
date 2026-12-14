"""Additional checks on already registry-verified records. Not an input parser."""
from itertools import combinations
from math import isclose, isfinite
from uuid import uuid5, NAMESPACE_URL
import re

FORMAT='archi-north-west-composite-save:v1'
PROFILE='courtyard-north-west-six-room.v1'
ROOMS=('east','south','north_west','north_east','west_south','west_north')
def require(condition,reason):
    if not condition:
        raise ValueError(reason)

def identity(pid,kind,tag):
    namespace=uuid5(NAMESPACE_URL,'archi-ifc-project:'+pid)
    return uuid5(namespace,f'{kind}:{tag}').hex

def dimensions(origin,extent):
    require(all(type(x) in (float,int) and isfinite(x) for x in (*origin,*extent))
            and min(extent)>0,'Invalid coordinates')
    return tuple(origin),tuple(extent)

def verified_contract(record,pid,n,checksum):
    require(type(pid) is str and re.fullmatch('[a-f0-9]{32}',pid) and type(n) is int and n>=2
            and record['id']==pid and type(record['revision']) is int and record['revision']==n
            and record['format']==FORMAT and record['policy']=={'exterior_locked':True}
            and record['assets']['model.step']==checksum and re.fullmatch('[a-f0-9]{64}',checksum),
            'Wrong project, revision, format, lock or asset')
    g=record['model']
    require(set(g)=={'schema','units','input','court','rooms','circulation','walls','portals','panels',
                     'base','retired','exterior_locked'} and g['schema']==PROFILE and g['units']=='mm'
            and g['exterior_locked'] is True and g['input']['entry_side']=='south'
            and 'court_center_mm' not in g['input'] and g['base']['revision']==n-1,
            'Not a terminal centred six-room graph')
    d=g['input']['dimensions_mm']
    h=d['wall_height']
    def rows(collection,count):
        lookup={r['id']:r for r in collection}
        require(len(collection)==len(lookup)==count,'Wrong count or repeated tag')
        return lookup
    rooms=rows(g['rooms'],6);walls=rows(g['walls'],14);panels=rows(g['panels'],8)
    portals=rows(g['portals'],7)
    require(len(set(walls)|set(panels))==22 and set(rooms)=={'room_'+s for s in ROOMS}
            and set(portals)=={'portal_'+s for s in (*ROOMS,'entry')},'Wrong semantic roles')
    require(len({r['name'].casefold() for r in rooms.values()})==6,'Ambiguous room names')
    spaces={}
    for tag,r in rooms.items():
        x,y,X,Y=r['rect_mm']
        require(isclose((X-x)*(Y-y),r['area_mm2'],abs_tol=.0001,rel_tol=0),'Space area drift')
        spaces[tag]=(r['name'],*dimensions((x,y,0),(X-x,Y-y,h)))
    for a,b in combinations(rooms.values(),2):
        x,y,X,Y=a['rect_mm'];u,v,U,V=b['rect_mm']
        require(min(X,U)<=max(x,u) or min(Y,V)<=max(y,v),'Space overlap')
    gaps={}
    for tag,p in portals.items():
        suffix=tag[len('portal_'):]
        side=suffix.split('_')[0]
        ext=side=='entry'
        host='outside_south' if ext else 'walk_wall_'+side
        target='room_south' if ext else 'room_'+suffix
        axis='x' if side in ('north','south','entry') else 'y'
        require(p['host']==host and p['axis']==axis and p['base_mm']==0 and 0<p['height_mm']<h
                and p['nodes']==[target,'outdoors' if ext else 'walk_'+side],'Wrong portal binding')
        x,y,X,Y=walls[host]['rect_mm']
        a,b=p['station_mm'];j=0 if axis=='x' else 1
        lo,hi=rooms[target]['rect_mm'][j::2]
        q,t=walls[host]['rect_mm'][j::2]
        require(max(lo,q)<a<b<min(hi,t),'Portal outside host or room')
        origin=(a,y,0) if j==0 else (x,a,0)
        size=(b-a,Y-y,p['height_mm']) if j==0 else (X-x,b-a,p['height_mm'])
        gaps[tag]=(host,*dimensions(origin,size))
    return {'revision_key':f'archi-six-r{n}-{checksum}','spaces':spaces,'gaps':gaps,
            'parts':set(walls)|set(panels)}
