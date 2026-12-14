"""Exact single-translation proof for separately consented six-room sources."""
from copy import deepcopy
from courtyard_ring import _solid
from north_divider_move import DIVIDER, HOST, ROOMS, DOORS
from section_view import cut_section
from six_room_preview import audit, common, match

WEST_DOORS = {"portal_west_south", "portal_west_north"}

def require(ok, msg):
    if not ok:raise ValueError(msg)

def one(records, mark):
    rows = [row for row in records if row["id"]==mark]
    require(len(rows)==1,"Expected exactly one measured identity.")
    return rows[0]


def move(source, base_graph, before, baseline, request, revision):
    require(type(request) is dict and set(request)=={"base_revision","divider","delta_x_mm"}
            and type(request["base_revision"]) is int and request["base_revision"]==revision
            and request["divider"]==DIVIDER,"Select only the named North divider on the current revision.")
    dx=request["delta_x_mm"]
    require(type(dx) is int and 1<=abs(dx)<=30000,"Use signed whole millimetres, not zero.")
    audit(base_graph,before,baseline,source["model"])
    new=deepcopy(base_graph)
    wall=one(new["walls"],DIVIDER)
    a,y,b,Y=wall["rect_mm"]
    left,right=[one(new["rooms"],mark) for mark in ROOMS]
    x,ly,la,lY=left["rect_mm"]
    rb,ry,X,rY=right["rect_mm"]
    require((ly,la,lY,rb,ry,rY)==(y,a,Y,b,y,Y) and a<b,"The two North rooms must exactly share this divider.")
    t=source["model"]["input"]["dimensions_mm"]["wall"]
    walk=one(new["circulation"]["bands"],"walk_north")["rect_mm"]
    host=one(new["walls"],HOST)["rect_mm"]
    require(host[3]==y and host[1]==walk[3] and y<Y,"The wall and walk must meet the two North rooms.")
    A,B=a+dx,b+dx
    require(walk[0]+t<A<B<walk[2]-t and min(A-x,X-B,Y-y)>=1200,
            "The divider would leave its eligible room or minimum clear span.")
    stations=tuple((r,span) for r,span in zip((left,right),([x,y,A,Y],[B,y,X,Y])))
    for (room,rect), mark in zip(stations,DOORS):
        door=one(new["portals"],mark)
        lo,hi=door["station_mm"]
        require(door["host"]==HOST and door["nodes"]==[room["id"],"walk_north"] and door["axis"]=="x" and
                door["base_mm"]==0 and max(rect[0],walk[0])+t<=lo<hi<=min(rect[2],walk[2])-t,
                "The divider would violate fixed North doorway geometry or jamb clearance.")
        room["rect_mm"]=rect
        room["area_mm2"]=(rect[2]-rect[0])*(rect[3]-rect[1])
    wall["rect_mm"]=[A,y,B,Y]
    shapes=dict(before)
    old=before[DIVIDER]
    moved=old.translate((dx,0,0))
    require(match(moved,_solid(wall["rect_mm"],0,source["model"]["input"]["dimensions_mm"]["wall_height"])),
            "The translated native divider does not match its measured replacement.")
    shapes[DIVIDER]=moved
    require(len(shapes)==22 and all(match(before[k],shapes[k]) for k in shapes if k!=DIVIDER)
            and not match(old,moved) and abs(old.Volume()-moved.Volume())<0.01,
            "Expected precisely 21 unchanged native bodies and one volume-preserving translation.")
    receipt=audit(new,shapes,baseline,source["model"])
    require(set(receipt["door_access"])==set(DOORS)|WEST_DOORS,"The four split doors must retain their own covered-walk access.")
    cut=cut_section(shapes,axis="z",coordinate_mm=1000,revision=revision)
    old_cut=cut_section(before,axis="z",coordinate_mm=1000,revision=revision)
    require(abs(cut["section_area_mm2"]-old_cut["section_area_mm2"])<0.01,"Translation must conserve occupied +1000 mm area.")
    return new,shapes,baseline,{**receipt,"divider":DIVIDER,"delta_x_mm":dx,
        "before_mm":[a,y,b,Y],"after_mm":[A,y,B,Y],"unchanged_native_bodies":21,
        "old_section_mm2":old_cut["section_area_mm2"],"new_section_mm2":cut["section_area_mm2"]}
