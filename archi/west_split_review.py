"""Read-only measured West split review; no signer, save or provider."""
from copy import deepcopy
from hashlib import sha256
import unicodedata
from north_split_adapter import checked_host_apertures,json_bytes,whole,Refused
from courtyard_ring import METHOD,validate_graph,solids,_solid
from rules import policy_for
from intake import InputError
from section_view import cut_section

WEST_HOST="walk_wall_west"
DIVIDER="room_divider_west_split"
SCHEMA="courtyard-west-split-review.v1"
FIELDS={"revision","fingerprint","divider","rooms"}

def trusted(doc):
    g=validate_graph(doc["model"])
    policy=policy_for(doc)
    if (type(doc["revision"]) is not int or doc.get("current_revision",doc.get("latest_revision",doc["revision"]))!=doc["revision"]
        or not policy["exterior_locked"] or policy.get("layer_locks") or doc.get("source",{}).get("method")!=METHOD
        or any(k in doc for k in ("underlay","authoring_provenance","snapshot_provenance"))
        or set(g)!={"schema","units","input","court","rooms","circulation","walls","portals","panels"}
        or "court_center_mm" in g["input"] or g["input"]["entry_side"]=="west"):
        raise Refused("Choose the current locked centered four-room brief without a West exterior entry.")
    digest=sha256(json_bytes([doc["id"],doc["revision"],g,doc["policy"]])).hexdigest()
    return g,digest

def derive(doc,request):
    g,fp=trusted(doc)
    if (type(request) is not dict or request.keys()!=FIELDS or type(request["revision"]) is not int
        or request["revision"]!=doc["revision"] or request["fingerprint"]!=fp):
        raise Refused("The specified source revision or measured graph is stale.")
    div,definitions=request["divider"],request["rooms"]
    if (type(div) is not dict or div.keys()!={"line_axis","station_axis","center_mm","thickness_mm"}
        or div["line_axis"]!="x" or div["station_axis"]!="y" or not whole(div["center_mm"])
        or not whole(div["thickness_mm"],40,600) or type(definitions) is not list or len(definitions)!=2):
        raise Refused("West split needs one east-west divider at explicit local Y and two literal doorway definitions.")
    west=next(r for r in g["rooms"] if r["id"]=="room_west")
    x,y,X,Y=west["rect_mm"]
    host=next(w for w in g["walls"] if w["id"]==WEST_HOST)
    wx,wy,WX,WY=host["rect_mm"]
    walk=next(w["rect_mm"] for w in g["circulation"]["bands"] if w["id"]=="walk_west")
    d=g["input"]["dimensions_mm"];t=d["wall"];H=d["wall_height"]
    if (wx,WX)!=(X,walk[0]) or (wy,WY)!=(y,Y):
        raise Refused("The existing West host must face its measured room and continuous walk.")
    a=div["center_mm"]-div["thickness_mm"]/2
    b=div["center_mm"]+div["thickness_mm"]/2
    if not walk[1]+t<a<b<walk[3]-t or min(X-x,a-y,Y-b)<1200:
        raise Refused("The divider must leave two walk-facing West rooms with at least 1200 mm clear.")
    rooms=[];ports=[]
    names={r["name"].casefold() for r in g["rooms"] if r["id"]!="room_west"}
    for side,row,rect in zip(("south","north"),definitions,([x,y,X,a],[x,b,X,Y])):
        if type(row) is not dict or row.keys()!={"name","door"}:
            raise Refused("Supply a literal name and explicit doorway for each room.")
        n=row["name"];door=row["door"]
        if (type(n) is not str or not 1<=len(n)<=32 or n!=unicodedata.normalize("NFC",n)
            or n!=" ".join(n.split()) or any(not (c.isalnum() or c==" ") for c in n) or n.casefold() in names):
            raise Refused("Room labels must be literal, distinct and short.")
        names.add(n.casefold())
        if (type(door) is not dict or door.keys()!={"axis","center_mm","width_mm","height_mm","sill_mm"}
            or door["axis"]!="y" or not whole(door["center_mm"]) or not whole(door["width_mm"],600,2000)
            or not whole(door["height_mm"],1800) or door["height_mm"]>=d["canopy_underside"]
            or not whole(door["sill_mm"],0,0)):
            raise Refused("West doorways need exact Y stations, positive width/head below canopy, and floor-level sill.")
        a1,b1=(door["center_mm"]-door["width_mm"]/2,door["center_mm"]+door["width_mm"]/2)
        if not max(rect[1],walk[1])+t<=a1<b1<=min(rect[3],walk[3])-t:
            raise Refused("Door crosses its room boundary, divider, or fixed walk/host jamb.")
        mark="room_west_"+side
        rooms.append({"id":mark,"name":n,"rect_mm":rect,"area_mm2":(rect[2]-rect[0])*(rect[3]-rect[1])})
        ports.append({"id":"portal_west_"+side,"host":WEST_HOST,"axis":"y","station_mm":[a1,b1],
                      "base_mm":0,"height_mm":door["height_mm"],"nodes":[mark,"walk_west"]})
    ports=checked_host_apertures(host,"y",ports,H,jamb=t)
    old=[p for p in g["portals"] if p["host"]==WEST_HOST]
    if len(old)!=1 or old[0]["id"]!="portal_west" or old[0]["nodes"]!=["room_west","walk_west"]:
        raise Refused("Unexpected existing West access.")
    divider={"id":DIVIDER,"rect_mm":[x,a,X,b]}
    out={**deepcopy(g),"schema":SCHEMA,"base":{"id":doc["id"],"revision":doc["revision"],"sha256":fp},
         "exterior_locked":True,"retired":{"room":"room_west","portal":"portal_west"}}
    out["rooms"]=[r for r in out["rooms"] if r["id"]!="room_west"]+rooms
    out["portals"]=[p for p in out["portals"] if p["id"]!="portal_west"]+ports
    out["walls"].append(divider)
    bodies=solids(g)
    target=_solid(host["rect_mm"],0,H)
    for p in ports:
        lo,hi=p["station_mm"]
        target=target.cut(_solid([wx-1,lo,WX+1,hi],-1,p["height_mm"]+1))
    bodies[WEST_HOST]=target
    bodies[DIVIDER]=_solid(divider["rect_mm"],0,H)
    if len(bodies)!=21 or not all(s.isValid() and len(s.Solids())==1 and s.Volume()>0 for s in bodies.values()):
        raise Refused("Could not independently build the exact five-room CAD body set.")
    return out,bodies


def capability(doc):
    try:
        g,digest=trusted(doc)
    except (InputError,Refused):
        return None
    west=next(r["rect_mm"] for r in g["circulation"]["bands"] if r["id"]=="walk_west")
    return {"fingerprint":digest,"walk_station_mm":[west[1],west[3]]}

def review(root,pid,request,lock):
    from north_split_save import locked_head
    with lock:
        head,sealed=locked_head(root,pid)
    try:
        graph,shapes=derive(head,request)
    except Refused as exc:
        raise InputError(str(exc)) from None
    cut=cut_section(shapes,axis="z",coordinate_mm=1000,revision=head["revision"])
    parts=[p for p in cut["paths"] if p["layer"]==WEST_HOST]
    if len(parts)!=3 or cut.get("layer_area_mm2",{}).get(DIVIDER,0)<=0:
        raise InputError("The three West wall cut pieces or divider could not be verified.")
    with lock:
        current,checksum=locked_head(root,pid)
        if checksum!=sealed or current["revision"]!=head["revision"]:
            raise InputError("The West split source changed. Reopen the latest project.")
    cut.pop("source_revision",None)
    cut.update(scope="unsaved_candidate",base_revision=head["revision"])
    return {"kind":"west_split_read_only","committed":False,"revision":head["revision"],"project_id":pid,
            "fingerprint":graph["base"]["sha256"],"rooms":graph["rooms"][-2:],
            "doors":graph["portals"][-2:],"divider":graph["walls"][-1],
            "court":graph["court"],"walk":next(b for b in graph["circulation"]["bands"] if b["id"]=="walk_west"),
            "section":cut,"changed_layers":[WEST_HOST,DIVIDER]}
