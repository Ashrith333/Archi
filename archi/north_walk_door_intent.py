"""Private prototype. These inputs must be supplied by the trusted sealed reader."""
from collections import defaultdict
from decimal import Decimal, localcontext
import re
import unicodedata

GRAPH="courtyard-north-split-typed.v1"
HOST="walk_wall_north"
ROOM_DOOR={"room_north_west":"portal_north_west","room_north_east":"portal_north_east"}
UNITS={"mm":Decimal(1),"cm":Decimal(10),"m":Decimal(1000),"in":Decimal("25.4")}
WORD_UNITS={**{k:k for k in UNITS},"millimetres":"mm","millimeters":"mm",
            "centimetres":"cm","centimeters":"cm","metres":"m","meters":"m","inches":"in"}
UNIT="(?P<unit>"+"|".join(sorted(WORD_UNITS,key=len,reverse=True))+")"
VERB=r"(?:(?:could|can|would) (?:you|we) )?(?:please )?(?:move|shift|slide|nudge)"
PORT=r"(?:north )?(?:walk|walkway) doorway"
LABEL=r'(?P<label>[^"\n]{1,36}|"[^"\n]{1,32}")'
MEASURE=r"(?P<dist>(?:[0-9]{1,6}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})) ?"+UNIT
DIR=r"(?P<dir>east|west)(?:ward|wards)?"
PREFIXES=(VERB+" "+LABEL+" "+PORT, VERB+" the "+LABEL+" "+PORT,
          VERB+" (?:the )?"+PORT+" (?:to|for) "+LABEL)
FORMS=tuple(re.compile(p+r" "+q) for p in PREFIXES for q in
            (r"(?:by )?"+MEASURE+" "+DIR, DIR+r" (?:by )?"+MEASURE))

def norm(s):
    return unicodedata.normalize("NFC",unicodedata.normalize("NFC",s).casefold())

def binding(v):
    return (type(v) is tuple and len(v)==3 and type(v[0]) is str and re.fullmatch(r"[0-9a-f]{32}",v[0])
            and type(v[1]) is int and v[1]>=3 and type(v[2]) is str and re.fullmatch(r"[0-9a-f]{64}",v[2]))

def resolve(text,selected,current,model,*,door_remaining):
    """Return the existing typed operation, or None. No writes, approval or CAD checks."""
    if (not binding(selected) or not binding(current) or selected!=current
        or type(door_remaining) is not int or door_remaining!=1 or type(model) is not dict
        or model.get("schema")!=GRAPH or model.get("exterior_locked") is not True
        or type(text) is not str or not 0<len(text)<=240
        or any(unicodedata.category(c).startswith("C") for c in text)):
        return None
    try:
        all_rooms=model["rooms"]; all_ports=model["portals"]
        if type(all_rooms) is not list or len(all_rooms)!=5 or type(all_ports) is not list: return None
        rooms={r["id"]:r["name"] for r in all_rooms}
        if (len(rooms)!=5 or not ROOM_DOOR.keys()<=rooms.keys()
            or any(type(v) is not str or not 0<len(v)<=32 or '"' in v for v in rooms.values())): return None
        ports={p["id"]:p for p in all_ports}
        if len(ports)!=len(all_ports): return None
        actual={p["id"] for p in all_ports if p.get("host")==HOST}
        if actual!=set(ROOM_DOOR.values()): return None
        for room,mark in ROOM_DOOR.items():
            p=ports[mark]
            if p.get("axis")!="x" or p.get("nodes")!=[room,"walk_north"]: return None
    except (KeyError,TypeError,AttributeError):
        return None
    labels=defaultdict(set)
    for k,v in rooms.items(): labels[norm(" ".join(v.split()))].add(k)
    text=norm(" ".join(text.split())).removesuffix(".").removesuffix("?")
    resolutions=set()
    for form in FORMS:
        match=form.fullmatch(text)
        if not match: continue
        label=match["label"]
        if label.startswith('"') and label.endswith('"'): label=label[1:-1]
        for ident in labels[label]:
            with localcontext() as ctx:
                ctx.prec=32
                mm=Decimal(match["dist"])*UNITS[WORD_UNITS[match["unit"]]]
                if mm!=mm.to_integral_value() or not 1<=mm<=30000: return None
            resolutions.add((ident,int(mm)*(1 if match["dir"]=="east" else -1)))
    if len(resolutions)!=1: return None
    ident,mm=resolutions.pop()
    if ident not in ROOM_DOOR:return None
    return {"type":"courtyard_north_walk_door_move","base_revision":current[1],"opening":ROOM_DOOR[ident],"delta_mm":mm}
