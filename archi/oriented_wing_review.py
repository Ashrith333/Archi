"""Read-only East/South measured preview with one orientation-aware CAD routine."""
from copy import deepcopy
from hashlib import sha256
import unicodedata
from courtyard_ring import METHOD,validate_graph,solids,_solid
from rules import policy_for
from intake import InputError
from section_view import cut_section
from north_split_adapter import checked_host_apertures,json_bytes,whole,Refused

# station axis, negative/positive new room suffix, wall facing from room to walk.
WINGS={"north":(0,"west","east",-1),"south":(0,"west","east",1),
       "west":(1,"south","north",1),"east":(1,"south","north",-1)}
PROFILE="courtyard-oriented-wing-review-v1"
ELIGIBLE=("east","south")

def source(doc,side):
    if type(side) is not str or side not in WINGS:raise Refused("Unknown cardinal wing.")
    g=validate_graph(doc["model"]);policy=policy_for(doc)
    if (type(doc["revision"]) is not int or doc.get("current_revision",doc.get("latest_revision",doc["revision"]))!=doc["revision"]
        or any(key in doc for key in ("underlay","authoring_provenance","snapshot_provenance"))
        or not policy["exterior_locked"] or policy.get("layer_locks") or doc["source"].get("method")!=METHOD
        or "court_center_mm" in g["input"] or set(g)!={"schema","units","input","court","rooms","circulation","walls","portals","panels"}):
        raise Refused("Choose a current centered, unmodified, exterior-locked four-room brief.")
    if g["input"]["entry_side"]==side:
        raise Refused("The chosen wing contains the fixed exterior entry.")
    return g,sha256(json_bytes([PROFILE,doc["id"],doc["revision"],doc["policy"],g,side])).hexdigest()

def split(doc,request):
    if type(request) is not dict or set(request)!={"wing","revision","fingerprint","divider","rooms"}:
        raise Refused("Use one explicit measured draft for the current wing.")
    side=request["wing"];g,digest=source(doc,side)
    if request["revision"]!=doc["revision"] or type(request["revision"]) is not int or request["fingerprint"]!=digest:
        raise Refused("Draft is not for this exact current measured wing and revision.")
    axis,low_name,high_name,face=WINGS[side];normal=1-axis
    div,definitions=request["divider"],request["rooms"]
    if (type(div) is not dict or set(div)!={"axis","center_mm","thickness_mm"} or div["axis"]!="xy"[axis]
        or not whole(div["center_mm"]) or not whole(div["thickness_mm"],40,600)
        or type(definitions) is not list or len(definitions)!=2):
        raise Refused("Supply one divider at exact local station, thickness, and two explicitly measured door definitions.")
    room_id,walk_id,host_id=("room_"+side,"walk_"+side,"walk_wall_"+side)
    original=next(r for r in g["rooms"] if r["id"]==room_id)["rect_mm"]
    walk=next(r for r in g["circulation"]["bands"] if r["id"]==walk_id)["rect_mm"]
    host=next(w for w in g["walls"] if w["id"]==host_id)
    boundary=host["rect_mm"]
    if face>0:
        touching=original[normal+2]==boundary[normal] and boundary[normal+2]==walk[normal]
    else:
        touching=original[normal]==boundary[normal+2] and boundary[normal]==walk[normal+2]
    if not touching:raise Refused("Actual room and walk faces must meet opposite sides of the measured host.")
    lo=max(original[axis],walk[axis],boundary[axis])
    hi=min(original[axis+2],walk[axis+2],boundary[axis+2])
    low=div["center_mm"]-div["thickness_mm"]/2; high=div["center_mm"]+div["thickness_mm"]/2
    d=g["input"]["dimensions_mm"];t=d["wall"]; H=d["wall_height"]
    if not lo+t<low<high<hi-t or min(low-original[axis],original[axis+2]-high,original[normal+2]-original[normal])<1200:
        raise Refused("Divider leaves the actual walk-aligned span or a minimum clear room dimension.")
    slab=list(original); slab[axis]=low;slab[axis+2]=high
    left=list(original);left[axis+2]=low
    right=list(original);right[axis]=high
    names={r["name"].casefold() for r in g["rooms"] if r["id"]!=room_id}
    rooms=[];ports=[]
    for suffix,row,r in zip((low_name,high_name),definitions,(left,right)):
        if type(row) is not dict or row.keys()!={"name","door"}:raise Refused("Require explicit room name and door.")
        n=row["name"];door=row["door"]
        if (type(n) is not str or not 1<=len(n)<=32 or n!=unicodedata.normalize("NFC",n)
            or n!=" ".join(n.split()) or any(not (c.isalnum() or c==" ") for c in n) or n.casefold() in names):
            raise Refused("Choose distinct literal room names.")
        names.add(n.casefold())
        if (type(door) is not dict or door.keys()!={"axis","center_mm","width_mm","head_mm","sill_mm"}
            or door["axis"]!="xy"[axis] or not whole(door["center_mm"]) or not whole(door["width_mm"],600,2000)
            or not whole(door["head_mm"],1800) or door["head_mm"]>=d["canopy_underside"] or not whole(door["sill_mm"],0,0)):
            raise Refused("Door measurement must use the physical host's local axis, measured width/head and zero sill.")
        a,b=(door["center_mm"]-door["width_mm"]/2,door["center_mm"]+door["width_mm"]/2)
        if not max(lo,r[axis])+t<=a<b<=min(hi,r[axis+2])-t:
            raise Refused("Door leaves the actual measured walk overlap, its own room, or required jamb.")
        name=room_id+"_"+suffix
        rooms.append({"id":name,"name":n,"rect_mm":r,"area_mm2":(r[2]-r[0])*(r[3]-r[1])})
        ports.append({"id":"portal_"+side+"_"+suffix,"host":host_id,"axis":"xy"[axis],"station_mm":[a,b],"base_mm":0,
                      "height_mm":door["head_mm"],"nodes":[name,walk_id]})
    ports=checked_host_apertures(host,"xy"[axis],ports,H,jamb=t)
    original_door,= [p for p in g["portals"] if p["host"]==host_id]
    if original_door["id"]!="portal_"+side or original_door["nodes"]!=[room_id,walk_id]:
        raise Refused("Unexpected original wing walk-door identity.")
    wall_id="room_divider_"+side+"_split"
    shape=_solid(boundary,0,H)
    for door in ports:
        c=list(boundary)
        c[normal]-=1;c[normal+2]+=1
        c[axis],c[axis+2]=door["station_mm"]
        shape=shape.cut(_solid(c,-1,door["height_mm"]+1))
    bodies=solids(g);bodies[host_id]=shape;bodies[wall_id]=_solid(slab,0,H)
    if len(bodies)!=21 or any(not s.isValid() or len(s.Solids())!=1 or s.Volume()<=0 for s in bodies.values()):
        raise Refused("Native exact split did not preserve a 21-body shell.")
    out={**deepcopy(g),"schema":PROFILE,"base":{"id":doc["id"],"revision":doc["revision"],"sha256":digest},
         "wing":side,"rooms":[r for r in g["rooms"] if r["id"]!=room_id]+rooms,
         "walls":[*g["walls"],{"id":wall_id,"rect_mm":slab}],
         "portals":[p for p in g["portals"] if p["id"]!=original_door["id"]]+ports}
    return out,bodies


def capability(doc):
    options={}
    for wing in ELIGIBLE:
        try:graph,fingerprint=source(doc,wing)
        except (InputError,Refused):continue
        axis=WINGS[wing][0]
        walk=next(w["rect_mm"] for w in graph["circulation"]["bands"] if w["id"]=="walk_"+wing)
        options[wing]={"axis":"xy"[axis],"fingerprint":fingerprint,"walk_station_mm":walk[axis::2]}
    return options

def review(root,pid,request,lock):
    from north_split_save import locked_head
    if type(request) is not dict or request.get("wing") not in ELIGIBLE:
        raise InputError("Choose an eligible East or South wing.")
    with lock: head,sealed=locked_head(root,pid)
    try:graph,bodies=split(head,request)
    except Refused as exc:raise InputError(str(exc)) from None
    cut=cut_section(bodies,axis="z",coordinate_mm=1000,revision=head["revision"])
    side=request["wing"];host="walk_wall_"+side;divider_id="room_divider_"+side+"_split"
    if sum(p["layer"]==host for p in cut["paths"])!=3 or cut["layer_area_mm2"].get(divider_id,0)<=0:
        raise InputError("The native split section could not verify both openings.")
    with lock:
        observed,check_hash=locked_head(root,pid)
        if observed["revision"]!=head["revision"] or check_hash!=sealed:
            raise InputError("The wing source changed. Reopen the current project.")
    cut.pop("source_revision",None)
    cut.update(scope="unsaved_candidate",base_revision=head["revision"])
    return {"kind":"oriented_wing_read_only","revision":head["revision"],"committed":False,
            "project_id":pid,"wing":side,"fingerprint":graph["base"]["sha256"],
            "axis":"xy"[WINGS[side][0]],"rooms":graph["rooms"][-2:],
            "doors":graph["portals"][-2:],"divider":graph["walls"][-1],
            "walk":next(w for w in graph["circulation"]["bands"] if w["id"]=="walk_"+side),"section":cut}
