"""Exact divider translation derived from a previously validated saved North split."""
from copy import deepcopy
DIVIDER="room_divider_north_split"
MAX_DIVIDER_MOVES=8
HOST="walk_wall_north"
ROOMS=("room_north_west","room_north_east")
DOORS=("portal_north_west","portal_north_east")

def require(ok,message):
    if not ok:raise ValueError(message)

def shift(graph,*,side,mm):
    """Input is the verified saved five-room graph; no fallback or re-split."""
    require(side in ("east","west") and type(mm) is int and 1<=mm<=30000,"Use a nonzero whole-mm east or west shift.")
    require(graph["retired"]=={"room":"room_north","portal":"portal_north"}
            and graph["exterior_locked"] is True and len(graph["rooms"])==5,"Requires locked five-room ancestry.")
    c=deepcopy(graph)
    rect,=(w["rect_mm"] for w in c["walls"] if w["id"]==DIVIDER)
    left,right=(next(r for r in c["rooms"] if r["id"]==mark) for mark in ROOMS)
    a,y,b,Y=rect
    x,ly,la,lY=left["rect_mm"]
    rb,ry,X,rY=right["rect_mm"]
    require((ly,la,lY,rb,ry,rY)==(y,a,Y,b,y,Y),"Existing rooms must share only their divider, without a gap.")
    require(left["id"]!=right["id"] and a<b,"Expected a distinct measured divider.")
    t=c["source_input"]["dimensions_mm"]["wall"]
    walk=next(r["rect_mm"] for r in c["circulation"]["bands"] if r["id"]=="walk_north")
    host=next(w["rect_mm"] for w in c["walls"] if w["id"]==HOST)
    require(host[3]==y and host[1]==walk[3] and y<Y,"The actual host must face both rooms and their walk.")
    delta=mm if side=="east" else -mm
    A,B=a+delta,b+delta
    require(walk[0]+t<A<B<walk[2]-t and min(A-x,X-B,Y-y)>=1200,
            "Divider would leave the walk-connected room envelope or minimum clear span.")
    newrooms=([x,y,A,Y],[B,y,X,Y])
    split_doors=[p for p in c["portals"] if p["host"]==HOST]
    require({p["id"] for p in split_doors}==set(DOORS) and len(split_doors)==2,"Requires the two original walk doors.")
    for p,mark,span in zip(sorted(split_doors,key=lambda p:p["id"],reverse=True),ROOMS,newrooms):
        lo,hi=p["station_mm"]
        require(p["nodes"]==[mark,"walk_north"] and p["axis"]=="x" and p["base_mm"]==0,
                "A saved walk door must lead to its original room.")
        require(max(span[0],walk[0])+t<=lo<hi<=min(span[2],walk[2])-t,
                "Divider would cross a walk door or its fixed jamb clearance.")
    rect[:]=[A,y,B,Y]
    for row,span in zip((left,right),newrooms):
        row["rect_mm"]=span
        row["area_mm2"]=(span[2]-span[0])*(span[3]-span[1])
    return c

