"""One threshold-free concept link through the measured internal room divider."""
from decimal import Decimal
import math
import re

from intake import InputError

PORTAL="portal_room_link"
TYPE="courtyard_room_link_add"
_PAIRS={
    frozenset(("north","east")):("northeast","north","east"),
    frozenset(("east","south")):("southeast","east","south"),
    frozenset(("south","west")):("southwest","south","west"),
    frozenset(("west","north")):("northwest","west","north"),
}
_FACTORS={"mm":1,"cm":10,"m":1000,"in":Decimal("25.4"),"ft":Decimal("304.8")}
_N=r"([0-9]{1,5}(?:\.[0-9]{1,4})?)\s*(mm|cm|m|in|ft)"
_SIDE=r"(north|east|south|west)"
_RX=re.compile(rf"(?:please\s+)?add\s+(?:an?\s+)?passage\s+between\s+the\s+{_SIDE}\s+and\s+"
               rf"(?:the\s+)?{_SIDE}\s+rooms\s*,\s*station\s+{_N}\s*,\s*width\s+{_N}"
               rf"\s*,\s*height\s+{_N}\s*\.?",re.I)
_FIELDS={"id","host","axis","station_mm","base_mm","height_mm","nodes"}


def recognize(instruction):
    if isinstance(instruction,str) and len(instruction)<=240:
        if match:=_RX.fullmatch(instruction.strip()):
            a,b,*values=match.groups()
            return a.lower(),b.lower(),*[float(Decimal(n)*_FACTORS[u.lower()]) for n,u in zip(values[::2],values[1::2])]
    return None


def _pair(host):
    return next((pair for pair in _PAIRS.values() if host=="room_divider_"+pair[0]),None)


def _finite(a):
    return type(a) in (int,float) and math.isfinite(a) and 0<a<=30000


def validate_link(model,record):
    if (not isinstance(record,dict) or record.keys()!=_FIELDS or record["id"]!=PORTAL
            or record["axis"]!="x" or type(record["base_mm"]) not in (int,float) or record["base_mm"]!=0):
        raise InputError("Use one exact threshold-free link through an internal courtyard room divider.")
    pair=_pair(record["host"])
    if pair is None or record["nodes"]!=["room_"+pair[1],"room_"+pair[2]]:
        raise InputError("Passage requires two genuinely adjacent named rooms with a shared internal divider.")
    stations=record["station_mm"]
    if not isinstance(stations,list) or len(stations)!=2 or not all(_finite(v) for v in stations) or not _finite(record["height_mm"]):
        raise InputError("Use finite passage coordinates and height in millimetres.")
    lo,hi=stations
    d=model["input"]["dimensions_mm"]
    if hi-lo<600 or record["height_mm"]<1800 or d["wall_height"]-record["height_mm"]<100:
        raise InputError("The concept passage needs at least 600 mm clear width, 1800 mm height and 100 mm of material above.")
    dx,dy,DX,DY=next(w["rect_mm"] for w in model["walls"] if w["id"]==record["host"])
    rooms={r["id"]:r["rect_mm"] for r in model["rooms"]}
    sides={}
    for node in record["nodes"]:
        a,b,A,B=rooms[node]
        if B==dy and b+900<=B:
            sides[node]=(lo-150,dy-900,hi+150,dy)
        elif b==DY and b+900<=B:
            sides[node]=(lo-150,DY,hi+150,DY+900)
        else:
            raise InputError("Could not verify 900 mm of actual room approach on both passage faces.")
        if lo<max(a,dx)+150 or hi>min(A,DX)-150:
            raise InputError("The passage needs 150 mm clear jambs behind both named rooms and away from divider ends.")
    if len({r[1] for r in sides.values()})!=2:
        raise InputError("The two named rooms must be on opposite sides of this divider.")
    existing=model.get("interior_screen")
    if existing and existing["room"] in sides:
        from courtyard_interior import screen_rect
        x,y,X,Y=screen_rect(existing)
        a,b,A,B=sides[existing["room"]]
        if x<=A and X>=a and y<=B and Y>=b:
            raise InputError("The interior screen obstructs a reserved approach to this room passage.")
    return record


def prepare(before,request):
    if before.get("room_link"):
        raise InputError("This courtyard already has its one internal room-to-room passage.")
    a,b,center,width,height=request
    pair=_PAIRS.get(frozenset((a,b)))
    if pair is None:
        raise InputError("Choose two adjacent rooms, not rooms separated by the courtyard.")
    host,one,two=pair
    link={"id":PORTAL,"host":"room_divider_"+host,"axis":"x","station_mm":[center-width/2,center+width/2],
          "base_mm":0,"height_mm":height,"nodes":["room_"+one,"room_"+two]}
    from courtyard_ring import validate_graph
    candidate=validate_graph({**before,"room_link":link,"portals":[*before["portals"][:-1],link,before["portals"][-1]]})
    check_single_added(before,candidate)
    return candidate,{"type":TYPE,"opening":PORTAL,"host":link["host"],"nodes":link["nodes"],
                     "station_mm":link["station_mm"],"height_mm":height}


def _sealed(graph):
    return {**{k:v for k,v in graph.items() if k not in ("room_link","portals")},
            "portals":[p for p in graph["portals"] if p["id"]!=PORTAL]}


def check_interior_restore(before,after):
    """Only the genuinely internal divider link and freestanding screen can differ."""
    a,b=_sealed(before),_sealed(after)
    a.pop("interior_screen",None)
    b.pop("interior_screen",None)
    if a!=b:
        raise InputError("The proposed change would modify preserved exterior or courtyard fabric.")


def check_single_added(before,after):
    from layer_locks import changed_layer_ids
    host=after["room_link"]["host"]
    if before.get("room_link") or _sealed(before)!=_sealed(after) or changed_layer_ids(before,after)!={host}:
        raise InputError("The room passage must change only one strictly internal divider.")


def preview(before,after,op,revision):
    from model import mesh_data,solids
    from revision_diff import compare_revisions

    check_single_added(before,after)
    host=op["host"];link=after["room_link"]
    a,b=solids(before),solids(after)
    if a.keys()!=b.keys():
        raise InputError("Room link cannot change native part identities.")
    result=compare_revisions(a,b,from_revision=revision,to_revision=revision)
    changed=[row for row in result["layers"] if row["status"]!="unchanged"]
    if len(changed)!=1 or changed[0]["layer"]!=host:
        raise InputError("Could not independently verify all unchanged native solids.")
    cut=changed[0]
    lo,hi=link["station_mm"]
    expected=(hi-lo)*link["height_mm"]*after["input"]["dimensions_mm"]["wall"]
    if cut["status"]!="modified" or cut["added_mm3"]!=0 or not math.isclose(
            cut["removed_mm3"],expected,rel_tol=0,abs_tol=cut["tolerance_mm3"]):
        raise InputError("The room opening did not remove its exact measured divider volume.")
    mesh,=mesh_data({host:b[host]})
    return {"model":after,"room_link":link,"layer_id":host,"mesh":mesh,"meshes":[mesh],
            "change":{**cut,"method":result["method"]},"base_revision":revision,"units":"mm"}


_NAMED_PREFIX=re.compile(r"(?:please\s+)?(?:add|create)\s+(?:an?\s+)?(?:open\s+)?passage\s+between\s+",re.I)


_FROM_DOORWAY_PREFIX=re.compile(
    r"(?:please\s+|(?:can|could|would)\s+(?:you|we)\s+(?:please\s+)?)?"
    r"(?:open|add|create)\s+(?:an?\s+)?doorway\s+from\s+",re.I)


def named_request(model,instruction):
    """Resolve complete saved names only, never select a room by substring."""
    import unicodedata
    if not isinstance(instruction,str) or len(instruction)>220 or recognize(instruction) is not None:
        return None
    normalized=" ".join(unicodedata.normalize("NFC",instruction).strip().split())
    match=_NAMED_PREFIX.match(normalized)
    separator=" and "
    if not match:
        match=_FROM_DOORWAY_PREFIX.match(normalized)
        if not match:
            return None
        separator=" into "
    if not isinstance(model,dict) or model.get("schema")!="courtyard-ring-v1":
        raise InputError("Named room passages require a saved courtyard project.")
    tail=normalized[match.end():].removesuffix(".").removesuffix("?").rstrip().casefold()
    def spellings(name):
        name=name.casefold()
        tokens=(name,f'"{name}"',f"'{name}'")
        return (*tokens,*(f"the {token}" for token in tokens)) if separator==" into " else tokens

    found=set()
    rooms=model["rooms"]
    for a in rooms:
        for b in rooms:
            if any(tail==f"{p}{separator}{q}" for p in spellings(a["name"]) for q in spellings(b["name"])):
                found.add((a["id"],b["id"]))
    if len(found)!=1:
        if found:
            raise InputError("Those names can be read more than one way. Quote each complete saved room name.")
        raise InputError("Use two exact saved room names and no other request, for example: Add a passage between \"Gallery\" and \"Library\".")
    a,b=next(iter(found))
    if a==b:
        raise InputError("Choose two different saved rooms that share an internal divider.")
    pair=_PAIRS.get(frozenset((a.removeprefix("room_"),b.removeprefix("room_"))))
    if pair is None:
        raise InputError("Those saved rooms are not adjacent through a supported internal divider.")
    return pair


def named_limits(model,pair,native):
    """Report measured host dimensions and necessary bounds, not a valid proposal."""
    host,one,two=pair
    name="room_divider_"+host
    divider=next(r["rect_mm"] for r in model["walls"] if r["id"]==name)
    dx,dy,DX,DY=divider
    h=model["input"]["dimensions_mm"]["wall_height"]
    box=native.BoundingBox()
    actual=(box.xmin,box.ymin,box.xmax,box.ymax,box.zmin,box.zmax)
    if (not native.isValid() or len(native.Solids())!=1
            or any(abs(a-b)>1e-5 for a,b in zip(actual,(*divider,0,h)))):
        raise InputError("The saved divider could not be verified against its exact native solid.")
    rooms={room["id"]:room for room in model["rooms"]}
    sides=(one,two)
    nodes=[rooms["room_"+side] for side in sides]
    faces=[]
    for r in nodes:
        _,y,_,Y=r["rect_mm"]
        face=-1 if Y==dy else 1 if y==DY else 0
        if not face or Y-y<900:
            raise InputError("Could not verify the required 900 mm room approaches on each divider face.")
        faces.append(face)
    if set(faces)!={-1,1}:
        raise InputError("The saved rooms do not share opposite faces of this divider.")
    lo=max(dx,*[r["rect_mm"][0] for r in nodes])+150
    hi=min(DX,*[r["rect_mm"][2] for r in nodes])-150
    if hi-lo<600 or h-100<1800:
        raise InputError("This divider cannot fit the bounded concept passage with the required jambs and lintel.")
    return {
        "rooms":[{"id":r["id"],"name":r["name"],"side":side} for r,side in zip(nodes,sides)],
        "host":{"id":name,"axis":"x","span_mm":[dx,DX],"thickness_mm":DY-dy,
                "clear_edges_mm":[lo,hi],"width_mm":{"min":600,"max":hi-lo},
                "height_mm":{"min":1800,"max":h-100},"approach_depth_mm":900},
        "required":["station_mm","width_mm","height_mm"],
        "command_prefix":f"Add a passage between the {one} and {two} rooms",
    }
