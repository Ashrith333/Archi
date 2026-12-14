"""One exact North/South shift of the saved West split divider."""
from copy import deepcopy
from intake import InputError

OP="courtyard_west_divider_move"

def operation(op,n):
    if (type(op) is not dict or op.keys()!={"type","base_revision","delta_mm"} or op["type"]!=OP
        or type(op["base_revision"]) is not int or op["base_revision"]!=n
        or type(op["delta_mm"]) is not int or not 0<abs(op["delta_mm"])<=30000):
        raise InputError("Use one nonzero whole-millimetre move of the current West divider.")
    return op["delta_mm"]

DIVIDER="room_divider_west_split"
HOST="walk_wall_west"
IDS=("room_west_south","room_west_north")
DOORS=("portal_west_south","portal_west_north")

def require(test,msg):
    if not test:raise ValueError(msg)

def shift(model,delta):
    require(type(delta) is int and 0<abs(delta)<=30000,"Use an explicit nonzero whole-mm shift along Y.")
    model=deepcopy(model)
    require(model["input"]["entry_side"]=="south" and len(model["rooms"])==5,"Prototype covers only the saved South-entry West split.")
    def by(rows,k):return next(r for r in rows if r["id"]==k)
    a,b=(by(model["rooms"],k) for k in IDS)
    divider=by(model["walls"],DIVIDER)
    ports=[by(model["portals"],k) for k in DOORS]
    x,y,X,Y=divider["rect_mm"]
    require(a["rect_mm"][3]==y<Y==b["rect_mm"][1] and a["rect_mm"][0]==b["rect_mm"][0]==x
            and a["rect_mm"][2]==b["rect_mm"][2]==X,"Saved rooms and divider are not mutually adjacent.")
    host=by(model["walls"],HOST)["rect_mm"]
    walk=by(model["circulation"]["bands"],"walk_west")["rect_mm"]
    require(host[0]==X and host[2]==walk[0],"The divider does not meet the correct saved host.")
    t=model["input"]["dimensions_mm"]["wall"]
    lo=y+delta;hi=Y+delta
    walk_lo=max(host[1],walk[1]);walk_hi=min(host[3],walk[3])
    require(walk_lo+t<lo<hi<walk_hi-t and min(lo-a["rect_mm"][1],b["rect_mm"][3]-hi,X-x)>=1200,
            "Shift would leave the measured walk span or minimum room clearance.")
    for row,room,span in zip(ports,IDS,((a["rect_mm"][1],lo),(hi,b["rect_mm"][3]))):
        require(row["axis"]=="y" and row["host"]==HOST and row["nodes"]==[room,"walk_west"] and row["base_mm"]==0,
                "Saved doorway does not reach its original West room.")
        p,q=row["station_mm"]
        require(max(walk_lo,span[0])+t<=p<q<=min(walk_hi,span[1])-t,
                "Shift would violate a fixed West doorway jamb.")
    divider["rect_mm"]=[x,lo,X,hi]
    a["rect_mm"][3]=lo;b["rect_mm"][1]=hi
    for room in (a,b):
        p,q,P,Q=room["rect_mm"];room["area_mm2"]=(P-p)*(Q-q)
    return model
