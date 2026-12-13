"""Independent courtyard-ring-v1 deterministic brief and exact CadQuery model."""
from __future__ import annotations

from decimal import Decimal
import math
import re
import unicodedata

import cadquery as cq
from intake import InputError

SCHEMA="courtyard-ring-v1"
METHOD="deterministic-courtyard-ring-v1"
SOLID_CAP=20
SIDES=("north","east","south","west")
SCALARS=("length","depth","court_length","court_depth","walk","wall","wall_height",
         "slab","canopy_depth","canopy_underside","door_width","door_height")
_UNIT={"mm":1,"cm":10,"m":1000,"in":Decimal("25.4"),"ft":Decimal("304.8")}
_NUM=r"([0-9]{1,5}(?:\.[0-9]{1,4})?)\s*(mm|cm|m|in|ft)(?![a-z])"
SEP=r"\s*;\s*"
_LABEL=r"([^;,]{1,48}?)"
_GRAMMAR=re.compile(SEP.join((
    rf"courtyard\s+concept\s+{_NUM}\s+east[–-]west\s+by\s+{_NUM}\s+north[–-]south",
    rf"open\s+court\s+{_NUM}\s+by\s+{_NUM}",
    rf"covered\s+walk\s+{_NUM}\s+clear",
    rf"walls\s+{_NUM}\s+thick\s+and\s+{_NUM}\s+high",
    rf"floor\s+slab\s+{_NUM}\s+thick",
    rf"canopy\s+{_NUM}\s+thick\s*,\s*underside\s+{_NUM}",
    rf"rooms\s+north\s+{_LABEL}\s*,\s*east\s+{_LABEL}\s*,\s*south\s+{_LABEL}\s*,\s*west\s+{_LABEL}",
    r"entrance\s+(north|east|south|west)",
    rf"doors\s+{_NUM}\s+wide\s+and\s+{_NUM}\s+high\s*\.?",
)),re.I)


class CourtyardError(InputError):
    """Input outside the positive bounded courtyard grammar or geometry."""


def parse_brief(text):
    if type(text) is not str or len(text)>900:
        raise CourtyardError("Supply one complete courtyard concept brief, at most 900 characters.")
    match=_GRAMMAR.fullmatch(unicodedata.normalize("NFC",text).strip())
    if not match:
        raise CourtyardError("Use the supported courtyard brief with explicit dimensions, four cardinal room names, and one entrance side.")
    # The four room labels and side precede the final two door dimensions.
    g=match.groups()
    nums=(*g[:20],*g[25:])
    dimensions={key:float(Decimal(value)*_UNIT[unit.lower()])
                for key,value,unit in zip(SCALARS,nums[::2],nums[1::2])}
    return make_graph(dimensions,dict(zip(SIDES,g[20:24])),g[24].lower())


def _clean_rooms(labels):
    if type(labels) is not dict or labels.keys()!=set(SIDES):
        raise CourtyardError("Name exactly four cardinal rooms.")
    result={}
    for side in SIDES:
        raw=labels[side]
        if not isinstance(raw,str):
            raise CourtyardError("Room names must be text.")
        name=" ".join(raw.split())
        if not 1<=len(name)<=32 or any(not ch.isalnum() and ch!=" " for ch in name):
            raise CourtyardError("Names must contain 1–32 letters, digits or spaces.")
        result[side]=name
    if len({name.casefold() for name in result.values()})!=4:
        raise CourtyardError("Use distinct names for the four rooms.")
    return result


def _rect(x,y,X,Y):
    if not x<X or not y<Y:
        raise CourtyardError("Court, circulation and room bands need positive dimensions.")
    return [x,y,X,Y]


def _ring(outer,inner):
    x,y,X,Y=outer
    a,b,A,B=inner
    return {"south":_rect(x,y,X,b),"north":_rect(x,B,X,Y),
            "west":_rect(x,b,a,B),"east":_rect(A,b,X,B)}


def make_graph(dimensions, labels, entry, *, court_center=None):
    if type(dimensions) is not dict or dimensions.keys()!=set(SCALARS):
        raise CourtyardError("Supply all explicit courtyard dimensions.")
    if not all(type(v) in (int,float) and math.isfinite(v) and 0<v<=30_000 for v in dimensions.values()):
        raise CourtyardError("Courtyard dimensions must be positive finite millimetres within 30 metres.")
    if type(entry) is not str or entry not in SIDES:
        raise CourtyardError("Select one cardinal entrance side.")
    dims=dict(dimensions)
    names=_clean_rooms(labels)
    L,D,CX,CY,w,t,h,s,roof,head,door_w,door_h=(dims[k] for k in SCALARS)
    if min(CX,CY)<800 or w<800 or min(t,s,roof)<40:
        raise CourtyardError("Provide a court at least 800 mm each way, a walk at least 800 mm clear and positive concept assembly thicknesses.")
    if door_w<600 or door_h<1800 or not door_h<head<=h or head+roof>h:
        raise CourtyardError("The portals need clear height below the canopy, and the canopy must fit within the wall height.")
    if court_center is None:
        cx,cy=(L-CX)/2,(D-CY)/2
        center_record={}
    else:
        if (not isinstance(court_center,list) or len(court_center)!=2
                or not all(type(p) in (int,float) and math.isfinite(p) for p in court_center)
                or not (0<court_center[0]<L and 0<court_center[1]<D)
                or max(abs(court_center[0]-L/2),abs(court_center[1]-D/2))<=1e-6):
            raise CourtyardError("A measured off-center court requires a finite noncentral model-space center.")
        cx,cy=court_center[0]-CX/2,court_center[1]-CY/2
        center_record={"court_center_mm":list(court_center)}
    CX1,CY1=cx+CX,cy+CY
    x,y,X,Y=cx-w,cy-w,CX1+w,CY1+w
    court=_rect(cx,cy,CX1,CY1)
    walk_outer=_rect(x,y,X,Y)
    ext=_rect(0,0,L,D)
    room_bounds={
        "north":_rect(t,Y+t,L-t,D-t),"east":_rect(X+t,y,L-t,Y),
        "south":_rect(t,t,L-t,y-t),"west":_rect(t,y,x-t,Y),
    }
    for side,(a,b,c,d) in room_bounds.items():
        if min(c-a,d-b)<1200:
            raise CourtyardError(f"The {side} room must retain at least 1200 mm clear in each direction.")
    exteriors={"south":_rect(0,0,L,t),"north":_rect(0,D-t,L,D),
               "west":_rect(0,t,t,D-t),"east":_rect(L-t,t,L,D-t)}
    ring_walls={"south":_rect(x-t,y-t,X+t,y),"north":_rect(x-t,Y,X+t,Y+t),
                "west":_rect(x-t,y,x,Y),"east":_rect(X,y,X+t,Y)}
    dividers={"southwest":_rect(t,y-t,x-t,y),"southeast":_rect(X+t,y-t,L-t,y),
              "northwest":_rect(t,Y,x-t,Y+t),"northeast":_rect(X+t,Y,L-t,Y+t)}
    walls=[{"id":f"{family}_{side}","rect_mm":r}
           for family,group in (("outside",exteriors),("walk_wall",ring_walls),("room_divider",dividers))
           for side,r in group.items()]
    wallmap={wall["id"]:wall["rect_mm"] for wall in walls}
    portals=[]
    for node in (*SIDES,"entry"):
        side=entry if node=="entry" else node
        is_entry=node=="entry"
        host=("outside" if is_entry else "walk_wall")+"_"+side
        axis="x" if side in ("north","south") else "y"
        i=0 if axis=="x" else 1
        lo,hi=wallmap[host][i::2]
        center=(L if axis=="x" else D)/2
        a,b=center-door_w/2,center+door_w/2
        # Internal doors must open onto the corresponding full-width band,
        # not a junction between adjacent wall runs.
        bounds=(x,X) if axis=="x" else (y,Y)
        if not is_entry:
            lo,hi=max(lo,bounds[0]),min(hi,bounds[1])
        if a-lo<t or hi-b<t or (side in ("east","west") and is_entry and not y+t<=a<b<=Y-t):
            raise CourtyardError(f"Portal {node} must fit its wall with clear jambs and reach its named room.")
        portals.append({"id":f"portal_{node}","host":host,"axis":axis,
                        "station_mm":[a,b],"base_mm":0,"height_mm":door_h,
                        "nodes":[f"room_{side}","outdoors" if is_entry else f"walk_{side}"]})
    walk_bands=_ring(walk_outer,court)
    deck=_ring(ext,court)
    return {"schema":SCHEMA,"units":"mm","input":{"dimensions_mm":dims,"room_names":names,"entry_side":entry,**center_record},
            "court":{"rect_mm":court,"open_to_sky":True,"has_floor_slab":False},
            "rooms":[{"id":f"room_{side}","name":names[side],"rect_mm":room_bounds[side],
                      "area_mm2":(room_bounds[side][2]-room_bounds[side][0])*(room_bounds[side][3]-room_bounds[side][1])}
                     for side in SIDES],
            "circulation":{"clear_width_mm":w,"covered":True,
                           "bands":[{"id":f"walk_{side}","rect_mm":walk_bands[side]} for side in SIDES],
                           "connections":[["walk_north","walk_east"],["walk_east","walk_south"],
                                          ["walk_south","walk_west"],["walk_west","walk_north"]]},
            "walls":walls,"portals":portals,
            "panels":[{"id":family+"_"+side,"rect_mm":rect,"bottom_mm":level,"thickness_mm":th}
                      for family,rx,level,th in (("floor",deck,-s,s),("canopy",walk_bands,head,roof))
                      for side,rect in rx.items()]}


def section_stations(model):
    """Drawing cuts follow the actual court center; V1 retains envelope midlines."""
    inputs=model["input"]
    d=inputs["dimensions_mm"]
    x,y=inputs.get("court_center_mm",[d["length"]/2,d["depth"]/2])
    return {"x":x,"y":y}


def court_position(model):
    center=model["input"].get("court_center_mm")
    if center is None:
        return None
    dims=model["input"]["dimensions_mm"]
    return {"center_mm":center,"offset_mm":[center[0]-dims["length"]/2,center[1]-dims["depth"]/2]}


def validate_graph(graph):
    if type(graph) is not dict or graph.get("schema")!=SCHEMA:
        raise CourtyardError("Not a supported courtyard-ring-v1 graph.")
    try:
        args=graph["input"]
        rebuilt=make_graph(args["dimensions_mm"],args["room_names"],args["entry_side"],court_center=args.get("court_center_mm"))
    except (KeyError,TypeError) as exc:
        raise CourtyardError("Courtyard graph lacks canonical input.") from exc
    if "windows" in graph:
        from courtyard_window import validate_windows
        rebuilt["windows"]=validate_windows(rebuilt,graph["windows"])
    if "window_assemblies" in graph:
        from courtyard_frame import validated_frames
        candidate={**rebuilt,"window_assemblies":graph["window_assemblies"]}
        rebuilt["window_assemblies"]=[dict(record) for record,_,_,_ in validated_frames(candidate)]
    if "glazing" in graph:
        from courtyard_glazing import validate_glazing
        rebuilt["glazing"]=validate_glazing(rebuilt,graph["glazing"])
    if "room_roof" in graph:
        if "court_center_mm" in rebuilt["input"]:
            raise CourtyardError("Concept room roofs are not yet supported for a measured off-center court.")
        from courtyard_roof import validate_roof
        rebuilt["room_roof"]=validate_roof(graph["room_roof"])
    if "interior_screen" in graph:
        from courtyard_interior import validate_screen
        rebuilt["interior_screen"]=validate_screen(rebuilt,graph["interior_screen"])
    if "room_link" in graph:
        from courtyard_room_link import validate_link
        link=validate_link(rebuilt,graph["room_link"])
        rebuilt["room_link"]=link
        rebuilt["portals"].insert(len(rebuilt["portals"])-1,link)
    # No loaded derived fields are used for CAD even if bool/int or int/float
    # equality would let a JSON type alias compare equal.
    if rebuilt!=graph:
        raise CourtyardError("Saved courtyard records disagree with the canonical graph.")
    return rebuilt



def relocate_entry(graph, side):
    base=validate_graph(graph)
    source=base["input"]
    previous=source["entry_side"]
    if side==previous:
        raise CourtyardError(f"The courtyard entrance is already on the {side} side.")
    candidate=make_graph(source["dimensions_mm"], source["room_names"], side,court_center=source.get("court_center_mm"))
    if "windows" in base:
        candidate["windows"]=base["windows"]
    if "window_assemblies" in base:
        candidate["window_assemblies"]=base["window_assemblies"]
    if "glazing" in base:
        candidate["glazing"]=base["glazing"]
    if "room_roof" in base:
        candidate["room_roof"]=base["room_roof"]
    if "interior_screen" in base:
        candidate["interior_screen"]=base["interior_screen"]
    if "room_link" in base:
        candidate["room_link"]=base["room_link"]
        candidate["portals"].insert(len(candidate["portals"])-1,base["room_link"])
    candidate=validate_graph(candidate)
    # A future change to the graph generator must not broaden this operation.
    if any(candidate[key]!=value for key,value in base.items() if key not in ("input","portals")):
        raise CourtyardError("The new entrance would alter the courtyard program.")
    if candidate["portals"][:-1]!=base["portals"][:-1]:
        raise CourtyardError("The new entrance would alter a room-to-walk portal.")
    return candidate,{"type":"courtyard_entry_relocate","from_side":previous,
                      "to_side":side,"portal":"portal_entry"}

def _solid(rect,z,h):
    x,y,X,Y=rect
    return cq.Solid.makeBox(X-x,Y-y,h,cq.Vector(x,y,z))


def solids(graph):
    g=validate_graph(graph)
    H=g["input"]["dimensions_mm"]["wall_height"]
    portals={p["host"]:p for p in g["portals"]}
    bodies={}
    for wall in g["walls"]:
        key=wall["id"]
        x,y,X,Y=wall["rect_mm"]
        shape=_solid(wall["rect_mm"],0,H)
        portal=portals.get(key)
        if portal:
            a,b=portal["station_mm"]
            tool=[a,y-1,b,Y+1] if portal["axis"]=="x" else [x-1,a,X+1,b]
            shape=shape.cut(_solid(tool,-1,portal["height_mm"]+1))
        bodies[key]=shape
    for p in g["panels"]:
        bodies[p["id"]]=_solid(p["rect_mm"],p["bottom_mm"],p["thickness_mm"])
    if len(bodies)!=SOLID_CAP or any(not s.isValid() or len(s.Solids())!=1 or s.Volume()<=0 for s in bodies.values()):
        raise CourtyardError("Could not verify the exact courtyard solids.")
    if "windows" in g:
        from courtyard_window import subtract_window
        bodies=subtract_window(g,bodies)
    if "window_assemblies" in g:
        from courtyard_frame import add_frame_solids
        bodies=add_frame_solids(g,bodies)
    if "glazing" in g:
        from courtyard_glazing import add_glazing_solids
        bodies=add_glazing_solids(g,bodies)
    if "room_roof" in g:
        from courtyard_roof import add_roof_solids
        bodies=add_roof_solids(g,bodies)
    if "interior_screen" in g:
        from courtyard_interior import add_solid
        bodies=add_solid(g,bodies)
    return bodies
