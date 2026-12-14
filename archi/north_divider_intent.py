"""Offline typed intent only. No CAD preview, ticket, server call, or commit."""
from decimal import Decimal
import re
import unicodedata
from north_split_adapter import DIVIDER,GRAPH

ROOMS=("room_north_west","room_north_east")
UNITS={"mm":Decimal(1),"cm":Decimal(10),"m":Decimal(1000),"in":Decimal("25.4")}
ALIASES={"mm":"mm","millimetres":"mm","millimeters":"mm","cm":"cm",
         "centimetres":"cm","centimeters":"cm","m":"m","metres":"m","meters":"m",
         "in":"in","inches":"in"}
NUM=r"([0-9]{1,5}(?:\.[0-9]{1,4})?)"
UNIT="("+"|".join(sorted(ALIASES,key=len,reverse=True))+")"
DIR=r"(east|west)(?:ward|wards)?"
ACTION=r"(?:(?:could|can|would) (?:you|we) )?(?:please )?(?:move|shift|slide|nudge) "
OBJECT=r"(?:divider|partition|partition wall|interior divider|shared wall|wall)"
TOWARD=r"(?:(?:to|toward|towards) the )?"
OVERALL=re.compile(ACTION+r"(?:the )?"+OBJECT+r" (between |separating )(.{1,220})",re.I)
PREAMBLE=re.compile(r"for (.{1,150}), "+ACTION+r"their "+OBJECT+r"(?: (.{1,60}))?",re.I)

def shapes():
    return (
      (rf"(?:by )?{NUM} ?{UNIT} {TOWARD}{DIR}", lambda m:(m[1],ALIASES[m[2]],m[3])),
      (rf"{DIR} (?:by )?{NUM} ?{UNIT}", lambda m:(m[2],ALIASES[m[3]],m[1])),
      (rf"(?:by )?{NUM} {TOWARD}{DIR}", lambda m:(m[1],None,m[2])),
      (rf"{DIR} (?:by )?{NUM}", lambda m:(m[2],None,m[1])),
      (rf"(?:by )?{NUM} ?{UNIT}", lambda m:(m[1],ALIASES[m[2]],None)),
      (rf"(?:by )?{NUM}", lambda m:(m[1],None,None)),
      (rf"{TOWARD}{DIR}", lambda m:(None,None,m[1])),
      (r"",lambda _m:(None,None,None)),
    )

def normalized(s):
    return unicodedata.normalize("NFC",s).casefold()

def fill_one_slot(parsed,missing,value):
    if type(value) is not str or not 1<=len(value)<=24 or not value.isascii():
        return None
    text=value.strip().casefold().removesuffix(".")
    value=text if text in ("east","west") else ALIASES.get(text)
    amount,unit,direction=parsed
    if missing==["unit"] and value in UNITS:
        return amount,value,direction
    if missing==["direction"] and value in ("east","west"):
        return amount,unit,value
    return None

def answer(text,head,pid,n,*,slot_answer=None):
    def refuse(why):
        return {"kind":"unsupported","reason":why,"committed":False}
    if (not isinstance(head,dict) or type(n) is not int or
        not isinstance(pid,str) or re.fullmatch(r"[0-9a-f]{32}",pid) is None or
        (head.get("id"),head.get("revision"),head.get("current_revision"))!=(pid,n,n) or
        type(head.get("revision")) is not int or n<2 or head.get("profile")!="saved-north-split" or
        head.get("lineage_read_only") is not True or head.get("policy")!={"exterior_locked":True}):
        return refuse("Select the current saved five-room courtyard with its exterior locked.")
    raw=head.get("model")
    if not isinstance(raw,dict) or raw.get("schema")!=GRAPH or raw.get("exterior_locked") is not True:
        return refuse("No supported saved North split graph.")
    def rows(key):
        return {r["id"]:r for r in raw[key] if type(r) is dict and type(r.get("id")) is str}
    try:
        rooms=rows("rooms"); walls=rows("walls")
        if len(rooms)!=5 or len(raw["rooms"])!=5: raise ValueError
        w,e=(rooms[x] for x in ROOMS)
        names=(w["name"],e["name"])
        if any(type(v) is not str or len(v)>32 or not v for v in names): raise ValueError
        if len({normalized(r["name"]) for r in rooms.values()})!=5: raise ValueError
        ww=walls[DIVIDER]["rect_mm"]
        if not (w["rect_mm"][2]==ww[0]<ww[2]==e["rect_mm"][0] and
            w["rect_mm"][1]==e["rect_mm"][1]==ww[1]<ww[3]==w["rect_mm"][3]==e["rect_mm"][3]): raise ValueError
        center=(Decimal(str(ww[0]))+Decimal(str(ww[2])))/2
        if not center.is_finite() or center!=center.to_integral_value(): raise ValueError
    except (KeyError,TypeError,IndexError,AttributeError,ArithmeticError,ValueError):
        return refuse("The two named rooms do not resolve to one exact saved divider.")
    if not isinstance(text,str) or not 0<len(text)<=260 or any(ord(c)<32 for c in text):
        return refuse("Enter one request naming both saved North rooms.")
    text=normalized(" ".join(text.strip().split()))
    if text.endswith((".","?")): text=text[:-1]
    m=OVERALL.fullmatch(text)
    preamble=PREAMBLE.fullmatch(text) if m is None else None
    if m is None and preamble is None:
        return refuse("Only one named interior divider move is supported.")
    def spelling(label): return (normalized(label), '"'+normalized(label)+'"')
    seps=(" and ",) if m is None or m[1]=="between " else (" from "," and ")
    prefixes={a+sep+b for sep in seps for x,y in (names,names[::-1])
              for a in spelling(x) for b in spelling(y)}
    if m is not None:
        matches=[m[2][len(p):].strip() for p in prefixes if m[2]==p or m[2].startswith(p+" ")]
    else:
        matches=[preamble[2] or ""] if preamble[1] in prefixes else []
    if len(matches)!=1: return refuse("Name the two saved North rooms exactly; no room or wall will be guessed.")
    tail=matches[0]
    parsed=None
    for template,slots in shapes():
        if t:=re.fullmatch(template,tail):
            parsed=slots(t);break
    if parsed is None: return refuse("Use one exact east/west divider movement only; doors and exterior stay fixed.")
    amount,unit,direction=parsed
    if amount is not None and Decimal(amount)<=0: return refuse("Provide a positive distance.")
    missing=[k for k,v in zip(("distance","unit","direction"),parsed) if v is None]
    ident={"project_id":pid,"revision":n,"room_ids":list(ROOMS),"divider":DIVIDER}
    if slot_answer is not None:
        filled=fill_one_slot(parsed,missing,slot_answer)
        if filled is None:
            return refuse("Answer only the one missing unit or direction. Start a new review to change the request.")
        amount,unit,direction=filled
    elif missing:
        return {"kind":"clarification","required":missing,**ident,"committed":False}
    delta=Decimal(amount)*UNITS[unit]
    if delta!=delta.to_integral_value() or not 1<=delta<=30000:
        return refuse("Use an exact positive whole-millimetre displacement.")
    step=int(delta)*(1 if direction=="east" else -1)
    target=int(center)+step
    if not 1<=target<=30000: return refuse("Requested centerline lies outside the supported numeric envelope.")
    return {"type":"courtyard_north_divider_move","base_revision":n,"delta_mm":step}
