"""One exact freestanding concept screen wholly inside a canonical courtyard room."""
from decimal import Decimal
import math
import re

from intake import InputError
from partition import add_partition_solids, partition_footprint

SCREEN_ID="P01"
PASSAGE_ID="D01"
LAYER="partition_p01"
ROOM_MARGIN_MM=600
FIELDS={"id","room","axis","start_mm","end_mm","centerline_mm","thickness_mm","height_mm"}
PASSAGE_FIELDS={"id","station_mm","width_mm","height_mm"}
_FACTORS={"mm":1,"cm":10,"m":1000,"in":Decimal("25.4"),"ft":Decimal("304.8")}
_N=r"([0-9]{1,5}(?:\.[0-9]{1,4})?)\s*(mm|cm|m|in|ft)"
_ADD=re.compile(
    rf"(?:please\s+)?add\s+(?:an?\s+)?interior\s+screen\s+in\s+the\s+(north|east|south|west)\s+room\s*,\s*"
    rf"axis\s+([xy])\s*,\s*from\s+{_N}\s+to\s+{_N}\s*,\s*centerline\s+{_N}\s*,\s*"
    rf"thickness\s+{_N}\s*,\s*height\s+{_N}"
    rf"(?:\s*,\s*with\s+passage\s+at\s+{_N}\s*,\s*width\s+{_N}\s*,\s*height\s+{_N})?\s*\.?",re.I)
_MOVE=re.compile(rf"(?:please\s+)?move\s+(?:the\s+)?passage\s+D01\s+to\s+station\s+{_N}\s*\.?",re.I)


def parse_interior(text):
    if not isinstance(text,str) or len(text)>360:
        return None
    t=text.strip()
    if m:=_ADD.fullmatch(t):
        side,axis,*nums=m.groups()
        values=[_mm(n,u) for n,u in zip(nums[::2],nums[1::2]) if n is not None]
        record={"id":SCREEN_ID,"room":"room_"+side.lower(),"axis":axis.lower(),
                **dict(zip(("start_mm","end_mm","centerline_mm","thickness_mm","height_mm"),values[:5]))}
        if len(values)>5:
            record["passage"]={"id":PASSAGE_ID,**dict(zip(("station_mm","width_mm","height_mm"),values[5:]))}
        return "add",record
    if m:=_MOVE.fullmatch(t):
        return "move",_mm(*m.groups())
    return None


def _mm(n,u):
    return float(Decimal(n)*_FACTORS[u.lower()])


def _part(record):
    p={key:record[f"{key}_mm"] for key in ("start","end","centerline","thickness","height")}
    p.update(id=record["id"],axis=record["axis"])
    if "passage" in record:
        d=record["passage"]
        p["doorway"]={"id":d["id"],"center":d["station_mm"],"width":d["width_mm"],"height":d["height_mm"]}
    return p


def screen_rect(record):
    return partition_footprint(_part(record))


def _number(v):
    return type(v) in (int,float) and math.isfinite(v) and 0<v<=30000


def validate_screen(graph,record):
    if (not isinstance(record,dict) or set(record) not in (FIELDS,FIELDS|{"passage"})
            or record["id"]!=SCREEN_ID or record["axis"] not in ("x","y")
            or record["room"] not in ("room_north","room_east","room_south","room_west")
            or not all(_number(record[k]) for k in FIELDS-{"id","room","axis"})):
        raise InputError("Use one bounded room interior screen with explicit millimetre geometry.")
    d=graph["input"]["dimensions_mm"]
    u,U=record["start_mm"],record["end_mm"]
    h,t=record["height_mm"],record["thickness_mm"]
    if U-u<600 or not 40<=t<=300 or not 1200<=h<=d["wall_height"]-100:
        raise InputError("The screen needs at least 600 mm length, 40–300 mm thickness and 100 mm clearance below the room wall top.")
    room=next(r["rect_mm"] for r in graph["rooms"] if r["id"]==record["room"])
    a,b,A,B=room
    x,y,X,Y=screen_rect({k:v for k,v in record.items() if k!="passage"})
    if min(x-a,y-b,A-X,B-Y)<ROOM_MARGIN_MM:
        raise InputError("Keep the screen wholly inside its named room with 600 mm to each existing room boundary.")
    side=record["room"].removeprefix("room_")
    inner=next(p for p in graph["portals"] if p["id"]=="portal_"+side)
    lo,hi=inner["station_mm"]
    if side==graph["input"]["entry_side"]:
        entry=next(p for p in graph["portals"] if p["id"]=="portal_entry")
        e,E=entry["station_mm"]
        l,r=min(lo,e)-150,max(hi,E)+150
        reserve=(l,b,r,B) if inner["axis"]=="x" else (a,l,A,r)
    else:
        reserve={"north":(lo-150,b,hi+150,min(b+900,B)),"south":(lo-150,max(B-900,b),hi+150,B),
                 "east":(a,lo-150,min(a+900,A),hi+150),"west":(max(a,A-900),lo-150,A,hi+150)}[side]
    l,j,r,J=reserve
    if x<=r and X>=l and y<=J and Y>=j:
        raise InputError("The screen would obstruct the reserved room-to-walk or entrance approach strip.")
    if "passage" in record:
        door=record["passage"]
        if (not isinstance(door,dict) or door.keys()!=PASSAGE_FIELDS or door["id"]!=PASSAGE_ID
                or not all(_number(door[k]) for k in PASSAGE_FIELDS-{"id"})):
            raise InputError("Use one explicit threshold-free screen passage D01.")
        s,w,v=door["station_mm"],door["width_mm"],door["height_mm"]
        if w<600 or v<1800 or h-v<100 or min(s-w/2-u,U-s-w/2)<150:
            raise InputError("The passage needs 600 mm clear width, 1800 mm height, 150 mm jambs and a 100 mm lintel.")
    return record


def add_solid(graph,bodies):
    d=graph["input"]["dimensions_mm"]
    p=_part(validate_screen(graph,graph["interior_screen"]))
    if LAYER in bodies:
        raise InputError("Interior screen layer would repeat an existing solid.")
    return add_partition_solids({"partitions":[p],"openings":[],"length":d["length"],
                                 "depth":d["depth"],"thickness":d["wall"],"height":d["wall_height"]},bodies)


def prepare(graph,request):
    from courtyard_ring import validate_graph

    kind,value=request
    record=graph.get("interior_screen")
    if kind=="add":
        if record is not None:
            raise InputError("This courtyard already contains its one interior screen.")
        candidate=validate_graph({**graph,"interior_screen":value})
        return candidate,{"type":"courtyard_interior_screen_add","layer":LAYER,"screen":value}
    if not record or "passage" not in record:
        raise InputError("Add a screen with passage D01 before moving the passage.")
    old=record["passage"]["station_mm"]
    if abs(value-old)<=1e-6:
        raise InputError("Passage D01 is already at that station.")
    candidate=validate_graph({**graph,"interior_screen":{**record,"passage":{**record["passage"],"station_mm":value}}})
    return candidate,{"type":"courtyard_interior_passage_move","layer":LAYER,"opening":PASSAGE_ID,
                      "room":record["room"],"from_station_mm":old,"to_station_mm":value}


def check_scope(before,after):
    if {k:v for k,v in before.items() if k!="interior_screen"}!={k:v for k,v in after.items() if k!="interior_screen"}:
        raise InputError("An interior screen operation must preserve the full original enclosure and courtyard.")


def preview(before,after,op,revision):
    from model import solids, mesh_data
    from revision_diff import compare_revisions

    check_scope(before,after)
    a,b=solids(before),solids(after)
    old={LAYER:a[LAYER]} if LAYER in a else {}
    if b.keys()-{LAYER}!=a.keys()-{LAYER}:
        raise InputError("The screen operation affected other native layers.")
    diff=compare_revisions(old,{LAYER:b[LAYER]},from_revision=revision,to_revision=revision)
    change,=diff["layers"]
    screen=after["interior_screen"]
    expected=(screen["end_mm"]-screen["start_mm"])*screen["height_mm"]*screen["thickness_mm"]
    if door:=screen.get("passage"):
        expected-=door["width_mm"]*door["height_mm"]*screen["thickness_mm"]
    delta=(min(abs(op["to_station_mm"]-op["from_station_mm"]),door["width_mm"])
           *door["height_mm"]*screen["thickness_mm"] if old else 0)
    if (change["status"]!=("modified" if old else "added")
            or not math.isclose(change["after_mm3"],expected,abs_tol=change["tolerance_mm3"],rel_tol=0)
            or not math.isclose(change["added_mm3"],delta if old else expected,
                                abs_tol=change["tolerance_mm3"],rel_tol=0)
            or not math.isclose(change["removed_mm3"],delta,abs_tol=change["tolerance_mm3"],rel_tol=0)):
        raise InputError("Could not verify exact screen material and passage relocation.")
    mesh,=mesh_data({LAYER:b[LAYER]})
    return {"model":after,"layer_id":LAYER,"mesh":mesh,"meshes":[mesh],"screen":screen,
            "change":{**change,"method":diff["method"]},"base_revision":revision,"units":"mm"}
