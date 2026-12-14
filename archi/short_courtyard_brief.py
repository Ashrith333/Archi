"""Bounded deterministic review for the short courtyard concept programme."""
from copy import deepcopy
from decimal import Decimal
import re
import unicodedata

from courtyard_ring import CourtyardError, SCALARS, SIDES, make_graph, parse_brief

METHOD="deterministic-courtyard-short-v1"
PROGRAM=re.compile(
    r"(?:please\s+)?(?:design|create|i[’']d\s+like)\s+(?:me\s+)?(?:a\s+)?single[ -]storey\s+courtyard\s+house"
    r"\s+with\s+(?:four|4)\s+rooms\s+and\s+(?:a\s+)?covered\s+walk(?:way)?",re.I)
EXACT=re.compile(r"courtyard\s+concept\b",re.I)
DEFAULT={"length":12500,"depth":8200,"court_length":4000,"court_depth":2600,
         "walk":1200,"wall":180,"wall_height":3000,"slab":180,
         "canopy_depth":140,"canopy_underside":2800,"door_width":900,"door_height":2100}
ROOMS={"north":"Room North","east":"Room East","south":"Room South","west":"Room West"}
DEFAULT_ENTRY="south"
FACTORS={"mm":1,"cm":10,"m":1000,"in":Decimal("25.4"),"ft":Decimal("304.8")}
LENGTH=r"([0-9]{1,5}(?:\.[0-9]{1,4})?)\s*(mm|cm|m|in|ft)"
PAIR=re.compile(
    rf"(?:the\s+)?(footprint|(?:open\s+)?court|plot)\s+(?:is\s+)?{LENGTH}"
    rf"(?:\s+east[–-]west)?\s*(?:by|×|x)\s*{LENGTH}(?:\s+north[–-]south)?",re.I)
ENTRY=re.compile(r"(?:the\s+)?(?:front\s+)?entrance\s+(?:is\s+)?(?:on\s+)?(?:the\s+)?"
                 r"(north|east|south|west)(?:\s+side)?",re.I)
ROOM_CLAUSE=re.compile(r'rooms\s+north\s+"([^";,]{1,48})"\s*,\s*east\s+"([^";,]{1,48})"'
                       r'\s*,\s*south\s+"([^";,]{1,48})"\s*,\s*west\s+"([^";,]{1,48})"',re.I)
PRESET_CLEARANCE=1000
ROAD = re.compile(r"(?:the\s+)?(?:road|street)\s+(?:is\s+)?(?:along|on)\s+(?:the\s+)?"
                  r"(north|east|south|west)\s+(?:edge|side)", re.I)
PROSE_SPLIT = re.compile(r"\s*;\s*|(?<=\.)\s+(?=(?:the\s+)?(?:plot|footprint|open\s+court|court|road|street|entrance|front\s+entrance|rooms)\b)", re.I)


class EntranceClarification(CourtyardError):
    def __init__(self, road):
        self.road = road
        super().__init__("Choose the main entrance side; the stated road does not fix the entrance.")


def _mm(value,unit):
    return float(Decimal(value)*FACTORS[unit.lower()])


def _fit_plot(dims, sources, bounds):
    if bounds is None:
        return
    for key,limit in zip(("length","depth"),bounds):
        if sources[key]=="concept_preset":
            cap=limit-2*PRESET_CLEARANCE
            if cap<DEFAULT[key]:
                dims[key]=cap
                sources[key]="preset_constrained_by_plot"
        elif dims[key]>limit:
            raise CourtyardError("The footprint exceeds the stated plot dimensions. Confirm the footprint and plot size.")


def _output(dims, names, side, sources, plot, *, mode, road=None):
    model=make_graph(dims,names,side)
    opts=model["input"]
    choices=[]
    for key in SCALARS:
        item={"field":key,"value":opts["dimensions_mm"][key],"unit":"mm","source":sources[key],"editable":True}
        if sources[key]=="preset_constrained_by_plot":
            item["note"]="Concept footprint capped at plot dimension minus two provisional 1000 mm margins; not verified setbacks or siting."
        choices.append(item)
    for side_name in SIDES:
        key="room_"+side_name
        choices.append({"field":key,"value":opts["room_names"][side_name],"source":sources[key],"editable":True})
    choices.append({"field":"entry_side","value":side,"source":sources["entry_side"],"editable":True})
    assumptions=[dict(item) for item in choices if item["source"] not in ("user_supplied","review_override")]
    road_fact = [{"field":"road_side","source":"user_supplied","value":road}] if road else []
    road_note = ["Reported road edge is not verified access, frontage, or a surveyed boundary. The entrance is a separate choice."] if road else []
    return {"kind":"courtyard_concept_review","mode":mode,"model":model,
            "choices":choices,"assumptions":assumptions,
            "plot_bound_mm":list(plot) if plot is not None else None,
            "constraints":[{"field":"plot_bound_mm","unit":"mm","axes":["east_west","north_south"],
                            "source":"user_supplied","value":list(plot)}] + road_fact if plot is not None else road_fact,
            "notes":["All dimension pairs are east–west first, then north–south.",
                     "Fixed template: centred open court, four cardinal room slots, one centred entrance and a covered walk. Room use, verified setbacks, ground conditions and construction are not inferred.",
                     "Review or change the provisional values before creating a project."] + road_note}


def review_brief(text, *, resolved_entry=None):
    if not isinstance(text,str) or not 1<=len(text)<=900:
        raise CourtyardError("Provide one short courtyard concept brief.")
    text=unicodedata.normalize("NFC",text).strip()
    if EXACT.match(text):
        model=parse_brief(text)
        draft=model["input"]
        sources={key:"user_supplied" for key in (*SCALARS,*(f"room_{s}" for s in SIDES),"entry_side")}
        return _output(draft["dimensions_mm"],draft["room_names"],draft["entry_side"],sources,None,mode="exact")
    parts=[part.strip().rstrip(".").strip() for part in PROSE_SPLIT.split(text)]
    if not PROGRAM.fullmatch(parts[0]):
        raise CourtyardError("Confirm one storey, exactly four rooms, an open courtyard, and a covered walk. Other layouts are not supported.")
    if len(parts)>7 or any(not part for part in parts):
        raise CourtyardError("Use one clause each for footprint, plot, court, entrance, road edge, and room names.")
    dims=DEFAULT.copy()
    names=ROOMS.copy()
    side=DEFAULT_ENTRY
    sources={key:"concept_preset" for key in (*SCALARS,*(f"room_{s}" for s in SIDES),"entry_side")}
    seen=set(); plot=None; road=None
    for clause in parts[1:]:
        if match:=PAIR.fullmatch(clause):
            kind,v1,u1,v2,u2=match.groups()
            kind=kind.lower().split()[-1]
            pair=[_mm(v1,u1),_mm(v2,u2)]
            if any(not 0<v<=30000 for v in pair):
                raise CourtyardError(f"Enter two positive {kind} dimensions within 30 metres.")
            if kind=="plot":
                plot=pair
            else:
                keys=("length","depth") if kind=="footprint" else ("court_length","court_depth")
                for key,n in zip(keys,pair):
                    dims[key]=n; sources[key]="user_supplied"
        elif match:=ENTRY.fullmatch(clause):
            kind="entrance"
            side=match[1].lower(); sources["entry_side"]="user_supplied"
        elif match:=ROAD.fullmatch(clause):
            kind="road_side"
            road=match[1].lower()
        elif match:=ROOM_CLAUSE.fullmatch(clause):
            kind="rooms"
            names=dict(zip(SIDES,match.groups()))
            for name in names:
                sources["room_"+name]="user_supplied"
        elif re.match(r"rooms\b",clause,re.I):
            raise CourtyardError('Use four explicitly double-quoted room names, e.g. rooms north "Studio", east "Dining", south "Entry", west "Reading".')
        else:
            raise CourtyardError("Clarify the extra request: only explicit footprint, plot, court, entrance, road edge, or four cardinal room names are supported.")
        if kind in seen:
            raise CourtyardError(f"Provide just one {kind} clause; duplicate or conflicting clauses need review.")
        seen.add(kind)
    _fit_plot(dims,sources,plot)
    if road is not None and "entrance" not in seen:
        if resolved_entry is None:
            raise EntranceClarification(road)
        if resolved_entry not in SIDES:
            raise CourtyardError("Choose one cardinal entrance side.")
        side=resolved_entry
        sources["entry_side"]="review_override"
    return _output(dims,names,side,sources,plot,mode="short",road=road)


def apply_review_overrides(text, overrides):
    """Recreate candidate from raw input and explicit typed changes, not client graph."""
    fields={*SCALARS,*(f"room_{s}" for s in SIDES),"entry_side"}
    if type(overrides) is not dict or not set(overrides)<=fields:
        raise CourtyardError("Specify only supported editable review fields.")
    initial=review_brief(text,resolved_entry=overrides.get("entry_side"))
    options=deepcopy(initial["model"]["input"])
    sources={row["field"]:row["source"] for row in initial["choices"]}
    for field,value in overrides.items():
        if field in SCALARS:
            if type(value) not in (int,float) or not 0<value<=30_000:
                raise CourtyardError(f"Enter {field} as a positive number in millimetres within 30 metres.")
            options["dimensions_mm"][field]=float(value)
        elif field=="entry_side":
            options["entry_side"]=value
        else:
            options["room_names"][field.removeprefix("room_")]=value
        sources[field]="review_override"
    _fit_plot(options["dimensions_mm"],sources,initial["plot_bound_mm"])
    return _output(options["dimensions_mm"],options["room_names"],options["entry_side"],sources,
                   initial["plot_bound_mm"],mode=initial["mode"],road=_saved_road(initial["constraints"]))


_REVIEW_KEYS=("mode","choices","assumptions","plot_bound_mm","constraints","notes")
SOURCES=("concept_preset","preset_constrained_by_plot","user_supplied","review_override")


def is_short_request(brief):
    opening=brief.split(";",1)[0]
    return re.match(r"\s*(?:please\s+)?(?:design|create|i[’']d\s+like)\b",opening,re.I) is not None and re.search(r"\bcourtyard\b",opening,re.I) is not None


def initial_review_record(review):
    return {**{key:review[key] for key in _REVIEW_KEYS},
            "current_entry":{"side":review["model"]["input"]["entry_side"],"source":"reviewed_initial"}}


def normalized_overrides(review):
    return {row["field"]:row["value"] for row in review["choices"] if row["source"]=="review_override"}


def _saved_road(constraints):
    if not isinstance(constraints,list) or any(not isinstance(row,dict) for row in constraints):
        raise CourtyardError("Invalid saved courtyard constraints.")
    rows=[row for row in constraints if row.get("field")=="road_side"]
    if not rows:
        return None
    if len(rows)!=1 or set(rows[0])!={"field","source","value"} or rows[0]["source"]!="user_supplied" or rows[0]["value"] not in SIDES:
        raise CourtyardError("Invalid saved road edge.")
    return rows[0]["value"]


def validate_saved_review(record, model, revision, operation):
    """Reproduce canonical typed evidence; never accept raw notes or client claims."""
    if not isinstance(record,dict) or set(record)!={*_REVIEW_KEYS,"current_entry"} or record["mode"]!="short":
        raise CourtyardError("Invalid saved courtyard review.")
    rows=record["choices"]
    fields={*SCALARS,*(f"room_{s}" for s in SIDES),"entry_side"}
    if not isinstance(rows,list) or len(rows)!=len(fields):
        raise CourtyardError("Invalid saved courtyard choices.")
    values,sources={},{}
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get("field"),str):
            raise CourtyardError("Invalid saved courtyard choice.")
        field,source=row["field"],row.get("source")
        if field not in fields or field in values or source not in SOURCES or "value" not in row:
            raise CourtyardError("Invalid saved courtyard choice.")
        values[field],sources[field]=row["value"],source
    plot=record["plot_bound_mm"]
    if plot is not None and (not isinstance(plot,list) or len(plot)!=2
            or any(type(v) not in (int,float) or not 0<v<=30_000 for v in plot)):
        raise CourtyardError("Invalid saved plot constraint.")
    opts=model["input"]
    for key in SCALARS:
        value=opts["dimensions_mm"][key]
        if type(values[key]) not in (int,float) or value!=values[key]:
            raise CourtyardError("Courtyard dimensions disagree with their reviewed initial values.")
        source=sources[key]
        if source=="preset_constrained_by_plot":
            cap=plot[("length","depth").index(key)]-2*PRESET_CLEARANCE if plot and key in ("length","depth") else None
            if cap is None or not value==cap<DEFAULT[key]:
                raise CourtyardError("Invalid saved constrained footprint assumption.")
        if source=="concept_preset":
            if value!=DEFAULT[key] or (plot and key in ("length","depth") and value>plot[("length","depth").index(key)]-2*PRESET_CLEARANCE):
                raise CourtyardError("Invalid saved preset dimension.")
    for cardinal in SIDES:
        key=f"room_{cardinal}"
        if (values[key]!=opts["room_names"][cardinal] or sources[key]=="preset_constrained_by_plot"
                or (sources[key]=="concept_preset" and values[key]!=ROOMS[cardinal])):
            raise CourtyardError("Room names disagree with their reviewed initial values.")
    initial=values["entry_side"]
    if initial not in SIDES or sources["entry_side"]=="preset_constrained_by_plot" or (sources["entry_side"]=="concept_preset" and initial!=DEFAULT_ENTRY):
        raise CourtyardError("Invalid reviewed initial entrance.")
    if plot and any(opts["dimensions_mm"][key]>bound for key,bound in zip(("length","depth"),plot)):
        raise CourtyardError("The saved footprint exceeds its reviewed plot bounds.")
    road=_saved_road(record["constraints"])
    if road is not None and sources["entry_side"] not in ("user_supplied","review_override"):
        raise CourtyardError("Reviewed road edge requires an explicit entry decision.")
    expected=initial_review_record(_output(opts["dimensions_mm"],opts["room_names"],initial,sources,plot,mode="short",road=road))
    current=record["current_entry"]
    actual=opts["entry_side"]
    if not isinstance(current,dict) or current.get("side")!=actual:
        raise CourtyardError("Saved entry evidence disagrees with the courtyard.")
    if current["source"]=="explicit_edit":
        if revision<=1:
            raise CourtyardError("Initial courtyard cannot have a later edited entrance.")
        expected["current_entry"]={"side":actual,"source":"explicit_edit"}
    elif current["source"]=="restored_revision":
        restored_from=current.get("restored_from")
        if (type(restored_from) is not int or not 1<=restored_from<revision
                or operation["type"] in ("courtyard_entry_relocate","courtyard_entry_window_batch")):
            raise CourtyardError("Invalid historical entrance provenance.")
        expected["current_entry"]={"side":actual,"source":"restored_revision","restored_from":restored_from}
    elif current["source"]!="reviewed_initial" or operation["type"] in ("courtyard_entry_relocate","courtyard_entry_window_batch") or actual!=initial:
        raise CourtyardError("Saved initial entrance evidence is invalid.")
    if record!=expected:
        raise CourtyardError("Saved courtyard review evidence differs from canonical values.")
    return expected
