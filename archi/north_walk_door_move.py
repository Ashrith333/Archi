"""One exact typed translation of an existing North walk aperture."""
from copy import deepcopy

from courtyard_ring import _solid
from north_split_adapter import GRAPH, checked_host_apertures

FORMAT="archi-five-room-door-move-v1"
OP="courtyard_north_walk_door_move"
HOST="walk_wall_north"
DOORS=("portal_north_west","portal_north_east")
ROOMS=("room_north_west","room_north_east")
LIMIT=1

def need(valid,message):
    if not valid:raise ValueError(message)

def operation(op,n):
    need(type(op) is dict and op.keys()=={"type","base_revision","opening","delta_mm"}
         and op["type"]==OP and type(op["base_revision"]) is int and op["base_revision"]==n
         and type(op["opening"]) is str and op["opening"] in DOORS
         and type(op["delta_mm"]) is int and 0<abs(op["delta_mm"])<=30000,
         "Choose one saved North walk door and one nonzero whole-mm X shift of the current revision.")
    return op["opening"],op["delta_mm"]

def host_recipe(model):
    layer=next(w for w in model["walls"] if w["id"]==HOST)
    walk=next(r["rect_mm"] for r in model["circulation"]["bands"] if r["id"]=="walk_north")
    rooms={r["id"]:r["rect_mm"] for r in model["rooms"]}
    x,y,X,Y=layer["rect_mm"]
    dims=model["source_input"]["dimensions_mm"];t=dims["wall"];H=dims["wall_height"]
    ports=[p for p in model["portals"] if p["host"]==HOST]
    need(len(ports)==2 and {p["id"] for p in ports}==set(DOORS),"Saved host has unexpected openings.")
    by={p["id"]:p for p in ports}
    for k,room_id in zip(DOORS,ROOMS):
        p=by[k]
        rx,ry,RX,_=rooms[room_id]
        a,b=p["station_mm"]
        need(p["axis"]=="x" and p["nodes"]==[room_id,"walk_north"] and p["base_mm"]==0
             and ry==Y and walk[3]==y,
             "A doorway must retain its actual current host and room/walk links.")
        need(max(rx,walk[0],x)+t<=a<b<=min(RX,walk[2],X)-t,
             "Move crosses the divider, exits the measured walk, or violates its fixed jamb.")
    return layer,checked_host_apertures(layer,"x",ports,H,jamb=t),H

def move(model,opening,delta):
    need(model["schema"]==GRAPH and model["exterior_locked"] is True and len(model["rooms"])==5,
         "Require an exact locked five-room North split.")
    need(opening in DOORS and type(delta) is int and 0<abs(delta)<=30000,"Use one exact North walk door shift.")
    out=deepcopy(model)
    target,=(p for p in out["portals"] if p["id"]==opening and p["host"]==HOST)
    target["station_mm"]=[q+delta for q in target["station_mm"]]
    host_recipe(out)
    return out

def native_host(model):
    layer,ports,H=host_recipe(model)
    x,y,X,Y=layer["rect_mm"]
    out=_solid(layer["rect_mm"],0,H)
    for p in ports:
        a,b=p["station_mm"]
        out=out.cut(_solid([a,y-1,b,Y+1],-1,p["height_mm"]+1))
    need(out.isValid() and len(out.Solids())==1 and out.Volume()>0,"Could not verify the exact North host material.")
    return out
