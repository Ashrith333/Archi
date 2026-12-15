"""Private pure adapter for one explicitly authored North split; no route or write API."""
from copy import deepcopy
from hashlib import sha256
import json
import math
import re
import unicodedata

from courtyard_ring import validate_graph, solids as v1_solids, _solid
from revision_diff import compare_revisions
from section_view import cut_section

REQUEST="courtyard-north-split-request.v1"
GRAPH="courtyard-north-split-typed.v1"
NATIVE_STAGES=("split","divider-edit","door-edit","compound-edit")
BASE_FIELDS={"project_id","revision","model","exterior_locked","protected_layers"}
REQUEST_FIELDS={"schema","base_id","base_revision","base_sha256","divider","rooms"}
HOST="walk_wall_north"
DIVIDER="room_divider_north_split"
SIDES=("west","east")
PORTAL_FIELDS={"id","host","axis","station_mm","base_mm","height_mm","nodes"}
LABEL = re.compile(r"[0-9a-f]{32}",re.ASCII)


class Refused(ValueError):
    """The input is outside the deliberate prototype envelope."""


def json_bytes(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")


def equal_keys(value,allowed):
    return type(value) is dict and value.keys()==allowed


def whole(value,lo=1,hi=30000):
    return type(value) is int and lo<=value<=hi


def finite(value):
    return type(value) in (int,float) and math.isfinite(value) and abs(value)<=30000


def authority(base):
    """Caller supplies trusted saved state; not authority from the proposal."""
    if (not equal_keys(base,BASE_FIELDS) or not isinstance(base["project_id"],str)
        or not LABEL.fullmatch(base["project_id"]) or not whole(base["revision"],1,2**31-1)
        or base["exterior_locked"] is not True):
        raise Refused("A trusted, explicitly locked saved courtyard revision is required.")
    model=validate_graph(base["model"])
    if (model.keys()!={"schema","units","input","court","rooms","circulation","walls","portals","panels"}
        or "court_center_mm" in model["input"] or model["input"]["entry_side"]=="north"):
        raise Refused("Only a centered base without later objects and without a North exterior entry is supported.")
    ids={row["id"] for row in model["walls"]+model["panels"]}
    locks=base["protected_layers"]
    if (type(locks) is not list or any(not isinstance(x,str) or x not in ids for x in locks)
        or len(set(locks))!=len(locks)):
        raise Refused("Unrecognized saved layer protection.")
    if HOST in locks:
        raise Refused("The north circulation host is protected.")
    return model,sha256(json_bytes(base)).hexdigest()


def checked_host_apertures(wall,axis,ports,wall_height,*,jamb):
    """Bounded N:1 typed host relationship, sorting with no ignored or overwritten voids."""
    if (not equal_keys(wall,{"id","rect_mm"}) or not isinstance(wall["id"],str) or not wall["id"]
        or axis not in ("x","y") or not finite(wall_height) or wall_height<=0
        or not finite(jamb) or jamb<=0 or type(ports) is not list or not 1<=len(ports)<=2):
        raise Refused("Unsupported host aperture set.")
    r=wall["rect_mm"]
    if (type(r) is not list or len(r)!=4 or not all(finite(v) for v in r)
        or not r[0]<r[2] or not r[1]<r[3]):
        raise Refused("A rectangular host with continuous positive thickness is required.")
    i=0 if axis=="x" else 1
    lower,upper=r[i::2]
    marks=set()
    checked=[]
    for row in ports:
        if (not equal_keys(row,PORTAL_FIELDS) or row["host"]!=wall["id"] or row["axis"]!=axis
            or not isinstance(row["id"],str) or re.fullmatch(r"[a-z0-9_]{1,48}",row["id"]) is None
            or row["id"] in marks or not whole(row["base_mm"],0,0)
            or not whole(row["height_mm"],1) or row["height_mm"]>=wall_height
            or type(row["nodes"]) is not list or len(row["nodes"])!=2
            or not all(isinstance(n,str) and n for n in row["nodes"]) or row["nodes"][0]==row["nodes"][1]):
            raise Refused("Opening has the wrong host, axis, identity, floor level or head.")
        span=row["station_mm"]
        if (type(span) is not list or len(span)!=2 or not all(finite(x) for x in span)
            or not lower+jamb<=span[0]<span[1]<=upper-jamb):
            raise Refused("An opening intersects a host end or leaves no verified jamb.")
        marks.add(row["id"])
        checked.append(deepcopy(row))
    checked.sort(key=lambda p:p["station_mm"])
    if any(a["station_mm"][1]+jamb>b["station_mm"][0] for a,b in zip(checked,checked[1:])):
        raise Refused("Openings overlap or touch or leave insufficient geometric separation.")
    return checked


def _request(base,packet):
    model,fingerprint=authority(base)
    if (not equal_keys(packet,REQUEST_FIELDS) or packet["schema"]!=REQUEST or
        packet["base_id"]!=base["project_id"] or
        not whole(packet["base_revision"],1,2**31-1) or packet["base_revision"]!=base["revision"] or
        packet["base_sha256"]!=fingerprint):
        raise Refused("The typed request does not name this exact saved source revision.")
    div=packet["divider"]
    rooms=packet["rooms"]
    if (not equal_keys(div,{"center_mm","thickness_mm"}) or not whole(div["center_mm"])
        or not whole(div["thickness_mm"],40,600) or type(rooms) is not list or len(rooms)!=2):
        raise Refused("Supply one North divider and two explicit rooms.")
    return model,fingerprint,div,rooms


def typed_graph(base,packet):
    model,fingerprint,div,new=_request(base,packet)
    dim=model["input"]["dimensions_mm"]
    walls={w["id"]:w for w in model["walls"]}
    host=walls[HOST]
    original=[r for r in model["rooms"] if r["id"]=="room_north"][0]
    walk=[r for r in model["circulation"]["bands"] if r["id"]=="walk_north"][0]["rect_mm"]
    x,y,X,Y=original["rect_mm"]
    a,b=div["center_mm"]-div["thickness_mm"]/2,div["center_mm"]+div["thickness_mm"]/2
    wall={"id":DIVIDER,"rect_mm":[a,y,b,Y]}
    seam=walk[0],walk[2]
    t=dim["wall"]
    if not seam[0]+t<a<b<seam[1]-t or min(a-x,X-b,Y-y)<1200:
        raise Refused("The divider must lie wholly in the clear North slot and clear of the walk opening ends.")
    if host["rect_mm"][3]!=y or host["rect_mm"][1]!=walk[3] or y>=Y:
        raise Refused("The host side faces do not both touch the intended North slots.")
    names={r["name"].casefold() for r in model["rooms"] if r["id"]!="room_north"}
    created,opened=[],[]
    for side,source,rect in zip(SIDES,new,([x,y,a,Y],[b,y,X,Y])):
        if not equal_keys(source,{"name","door"}):
            raise Refused("Supply a room name and one continuous, explicitly measured doorway.")
        name=source["name"]
        if (not isinstance(name,str) or not 1<=len(name)<=32 or name!=unicodedata.normalize("NFC",name)
            or name!=" ".join(name.split()) or any(not (c.isalnum() or c==" ") for c in name)
            or name.casefold() in names):
            raise Refused("The room labels must be distinct, short literal labels.")
        names.add(name.casefold())
        door=source["door"]
        if (not equal_keys(door,{"center_mm","clear_width_mm","height_mm","sill_mm"})
            or not whole(door["center_mm"]) or not whole(door["clear_width_mm"],600,2000)
            or not whole(door["height_mm"],1800) or not whole(door["sill_mm"],0,0)
            or door["height_mm"]>=dim["canopy_underside"]):
            raise Refused("Each opening needs exact positive width and head, and explicit floor-level sill.")
        lo,hi=(door["center_mm"]-door["clear_width_mm"]/2,door["center_mm"]+door["clear_width_mm"]/2)
        if not max(rect[0],seam[0])+t<=lo<hi<=min(rect[2],seam[1])-t:
            raise Refused("Each doorway must cut through its own clear-side host face into the covered walk, without touching the divider.")
        mark="room_north_"+side
        created.append({"id":mark,"name":name,"rect_mm":rect,
                        "area_mm2":(rect[2]-rect[0])*(rect[3]-rect[1])})
        opened.append({"id":"portal_north_"+side,"host":HOST,"axis":"x","station_mm":[lo,hi],
                       "base_mm":0,"height_mm":door["height_mm"],"nodes":[mark,"walk_north"]})
    opened=checked_host_apertures(host,"x",opened,dim["wall_height"],jamb=t)
    old=[p for p in model["portals"] if p["host"]==HOST]
    if len(old)!=1 or old[0]["id"]!="portal_north" or old[0]["nodes"]!=["room_north","walk_north"]:
        raise Refused("The original North host is not the expected centered V1 opening.")
    other=[p for p in model["portals"] if p["host"]!=HOST]
    return {"schema":GRAPH,"units":"mm","base":{"id":base["project_id"],"revision":base["revision"],"sha256":fingerprint},
            "exterior_locked":True,"source_input":deepcopy(model["input"]),"court":deepcopy(model["court"]),
            "rooms":[*deepcopy([r for r in model["rooms"] if r["id"]!="room_north"]),*created],
            "retired":{"room":"room_north","portal":"portal_north"},
            "circulation":{**deepcopy(model["circulation"]),
                           "portal_connections":[{"portal":p["id"],"nodes":p["nodes"]} for p in opened]},
            "walls":[*deepcopy(model["walls"]),wall],"portals":[*deepcopy(other),*opened],
            "panels":deepcopy(model["panels"])}


def render_checked(base,packet,asserted=None):
    """Canonical typed read-only review, actual OCCT section and one verified native tree."""
    model,_=authority(base)
    graph=typed_graph(base,packet)
    if asserted is not None and json_bytes(graph)!=json_bytes(asserted):
        raise Refused("The supplied candidate graph is stale or differs from the independently rebuilt graph.")
    prior=v1_solids(model)
    geometry=dict(prior)
    host=[w for w in graph["walls"] if w["id"]==HOST][0]
    H=model["input"]["dimensions_mm"]["wall_height"]
    shape=_solid(host["rect_mm"],0,H)
    x,y,X,Y=host["rect_mm"]
    new=[p for p in graph["portals"] if p["host"]==HOST]
    for port in new:
        a,b=port["station_mm"]
        shape=shape.cut(_solid([a,y-1,b,Y+1],-1,port["height_mm"]+1))
    geometry[HOST]=shape
    wall=graph["walls"][-1]
    geometry[DIVIDER]=_solid(wall["rect_mm"],0,H)
    if set(geometry)!=set(prior)|{DIVIDER} or len(geometry)!=21 or any(
       not s.isValid() or len(s.Solids())!=1 for s in geometry.values()):
        raise Refused("Actual CAD did not yield exactly twenty-one valid solids.")
    delta=compare_revisions(prior,geometry,from_revision=base["revision"],to_revision=base["revision"]+1)
    touched=[r for r in delta["layers"] if r["status"]!="unchanged"]
    if {row["layer"] for row in touched}!={HOST,DIVIDER}:
        raise Refused("Non-target native geometry changed.")
    cut=cut_section(geometry,axis="z",coordinate_mm=1000,revision=base["revision"])
    del cut["source_revision"]
    cut.update(scope="unsaved_candidate",base_revision=base["revision"])
    return {"kind":"offline_typed_north_split_review","committed":False,"graph":graph,"section":cut,
            "native_change":touched},geometry
