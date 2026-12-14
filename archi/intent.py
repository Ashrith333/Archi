"""Bounded natural-language edit planner. Plans cannot commit revisions."""
import re
from decimal import Decimal
from intake import InputError

_PATTERN = re.compile(
    r"(?:please\s+)?(?:move|shift)\s+(?:opening\s+)?([DW]\d+)\s+"
    r"([0-9]{1,6}(?:\.[0-9]{1,6})?)\s*"
    r"(mm|millimeters?|millimetres?|cm|centimeters?|centimetres?|inches|inch|in|m|meters?|metres?)\s+"
    r"(east|west|north|south)\s*\.?\s*", re.I
)
_UNIT = {word:Decimal(factor) for terms,factor in (
    (("mm","millimeter","millimeters","millimetre","millimetres"),"1"),
    (("cm","centimeter","centimeters","centimetre","centimetres"),"10"),
    (("in","inch","inches"),"25.4"),
    (("m","meter","meters","metre","metres"),"1000"),
) for word in terms}

def parse_v4_shift(instruction):
    """No inferred host, opening, axis or distance; no generic doorway fallback."""
    if not re.match(r"\s*move\s+partition\s+P[0-9]",instruction,re.ASCII|re.I):
        return None
    match=re.fullmatch(
        r"Move partition (P[0-9]{1,4}) ([1-9][0-9]{0,4}) mm (north|south|east|west) "
        r"and keep doorway (D[0-9]{1,4}) on it\.?",
        instruction.strip(),re.ASCII|re.I)
    if not match:
        raise InputError("Name one spanning partition and its doorway, e.g. Move partition P26 250 mm north and keep doorway D65 on it.")
    partition,amount,direction,door=match.groups()
    axis,sign={"north":("y",1),"south":("y",-1),"east":("x",1),"west":("x",-1)}[direction.lower()]
    return dict(partition_id=partition.upper(),opening=door.upper(),shift_axis=axis,delta_mm=sign*int(amount))


def parse_move(instruction, model):
    """Return a single signed exact centerline delta, or reject ambiguity."""
    if not isinstance(instruction,str) or len(instruction)>200:
        raise InputError("Enter one opening move, e.g. Move D01 300 mm east.")
    m=_PATTERN.fullmatch(instruction.strip())
    if not m:
        raise InputError("Use one explicit move, e.g. Move D01 300 mm east.")
    name,value,unit,direction=m.groups()
    name,unit,direction=name.upper(),unit.lower(),direction.lower()
    opening=next((o for o in model["openings"] if o["id"]==name),None)
    if not opening:
        raise InputError(f"Opening {name} was not found.")
    along=("east","west") if opening["wall"] in ("north","south") else ("north","south")
    if direction not in along:
        raise InputError(f"{name} must move along its wall: {along[0]} or {along[1]}.")
    amount=Decimal(value)*_UNIT[unit]
    if not 0<amount<1_000_000:
        raise InputError("Enter a positive move within the model editing range.")
    return name,float(amount if direction==along[0] else -amount)

_CHAT_NUMBER = r"[0-9]{1,6}(?:\.[0-9]{1,6})?"
_CHAT_AMOUNT = (
    rf"({_CHAT_NUMBER})\s*"
    r"(mm|millimeters?|millimetres?|cm|centimeters?|centimetres?|inches|inch|in|m|meters?|metres?)"
)
_CHAT_DIRECTION = r"(east|west|north|south)"
_CHAT_VALUE = _CHAT_AMOUNT + r"\s+" + _CHAT_DIRECTION + r"\s*\.?\s*"
_CHAT_PREFIX = (
    r"(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:move|shift)\s+"
    r"(?:(?:the\s+)?(opening|doorway|door|window)\s+)?([DW][0-9]{1,4})"
)
_CHAT_END = r"\s*[.?]?\s*"
_CHAT_EXPLICIT = re.compile(
    _CHAT_PREFIX + r"\s+" + _CHAT_AMOUNT + r"\s+(?:to\s+the\s+)?" + _CHAT_DIRECTION + _CHAT_END,
    re.I,
)
# Full-match only: one move, one target, no additional predicates.
_CHAT_MISSING_TAILS = (
    (r"",("distance","unit","direction"),"bare"),
    (r"\s+(?:to\s+the\s+)?"+_CHAT_DIRECTION+r"(?:\s+(?:a\s+little|slightly))?",
     ("distance","unit"),"direction"),
    (rf"\s+({_CHAT_NUMBER})(?:\s+(?:to\s+the\s+)?"+_CHAT_DIRECTION+r")?",
     ("unit",),"number"),
    (r"\s+"+_CHAT_AMOUNT+r"(?:\s+(?:left|right|toward\s+the\s+courtyard))?",
     ("direction",),"amount"),
)
_CHAT_INCOMPLETE = tuple((re.compile(_CHAT_PREFIX+tail+_CHAT_END,re.I),required,shape)
                         for tail,required,shape in _CHAT_MISSING_TAILS)
_CHAT_IT_PREFIX = (r"(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
                   r"(?:move|shift)\s+it(?:\s+another)?")
_CHAT_IT_INCOMPLETE = tuple((re.compile(_CHAT_IT_PREFIX+tail+_CHAT_END,re.I),required,shape)
                            for tail,required,shape in _CHAT_MISSING_TAILS if shape!="bare")
_CHAT_FOLLOW_UP = re.compile(
    r"(?:please\s+)?(?:move|shift)\s+it\s+(?:another\s+)?" + _CHAT_VALUE,
    re.I,
)


_GROUP_EXPLICIT = re.compile(
    r"(?:please\s+)?(?:move|shift)\s+(?:all\s+)?(?:the\s+)?windows\s+on\s+(?:the\s+)?"
    r"(north|south|east|west)\s+wall\s+" + _CHAT_VALUE, re.I)
_GROUP_FOLLOW_UP = re.compile(
    r"(?:please\s+)?(?:move|shift)\s+them\s+(?:another\s+)?" + _CHAT_VALUE, re.I)
_WINDOW_MARK = re.compile(r"W[0-9]{1,4}")


def wall_windows(model, wall):
    return sorted((o for o in model["openings"]
                   if o["wall"]==wall and _WINDOW_MARK.fullmatch(o["id"])),
                  key=lambda o:o["id"])


def group_context(model, operation):
    """Check that all archived group members still match the hosted geometry."""
    wall=operation["wall"]
    windows=wall_windows(model,wall)
    members=operation["members"]
    if not windows or [o["id"] for o in windows]!=[row["opening"] for row in members]:
        return None
    delta=operation["delta_mm"]
    for o,row in zip(windows,members):
        before,after=row["from_mm"],row["to_mm"]
        if before==after or abs(before+delta-after)>1e-6 or abs(o["center"]-after)>1e-6:
            return None
    return {"kind":"window_group","wall":wall,"axis":"x" if wall in ("north","south") else "y",
            "openings":[o["id"] for o in windows]}


def parse_chat_group_move(instruction, model, previous_operation):
    """Return a wall and signed delta for complete, explicitly typed groups."""
    if not isinstance(instruction,str) or len(instruction)>200:
        return None
    text=instruction.strip()
    if m:=_GROUP_EXPLICIT.fullmatch(text):
        wall,value,unit,direction=m.groups()
        wall=wall.lower()
    elif m:=_GROUP_FOLLOW_UP.fullmatch(text):
        context=move_context(model,previous_operation)
        if context is None or context.get("kind")!="window_group":
            raise InputError("There is no current window group for ‘them’. Name the wall explicitly.")
        wall=context["wall"]
        value,unit,direction=m.groups()
    else:
        return None
    along=("east","west") if wall in ("north","south") else ("north","south")
    direction=direction.lower()
    if direction not in along:
        raise InputError(f"Windows on the {wall} wall must move {along[0]} or {along[1]}.")
    amount=Decimal(value)*_UNIT[unit.lower()]
    if not 0<amount<1_000_000:
        raise InputError("Enter a positive move within the model editing range.")
    if not wall_windows(model,wall):
        raise InputError(f"No typed window marks were found on the {wall} wall.")
    return wall,float(amount if direction==along[0] else -amount)


def _chat_target(model, name):
    ext=next((o for o in model["openings"] if o["id"]==name),None)
    if ext is not None:
        return ext, None, "x" if ext["wall"] in ("north","south") else "y"
    for part in model.get("partitions",[]):
        door=part.get("doorway")
        if door is not None and door["id"]==name:
            return door,part["id"],part["axis"]
    return None,None,None


def move_context(model, operation):
    """Only keep the last validated committed move's still-matching target."""
    kind=operation.get("type")
    if kind=="courtyard_window_group_move":
        from courtyard_group_shift import group_context as courtyard_context
        return courtyard_context(model,operation)
    if kind=="window_group_shift":
        return group_context(model,operation)
    if kind=="v4_door_offset":
        # "it" only after one still-matching saved offset, never after
        # a context update, midpoint, pair, or unsaved preview.
        steps=operation.get("steps")
        if not isinstance(steps,list) or len(steps)!=1 or not isinstance(steps[0],dict):
            return None
        step=steps[0]
        where=move_context(model,{**step,"type":"partition_doorway_move"})
        return where if where and where["axis"]==step.get("axis") else None
    if kind not in ("opening_center_shift","partition_doorway_move"):
        return None
    opening=operation["opening"]
    target,part,axis=_chat_target(model,opening)
    if target is None or (kind=="opening_center_shift" and part is not None):
        return None
    if kind=="partition_doorway_move" and (part is None or operation["partition_id"]!=part):
        return None
    before,after,delta=(operation.get(k) for k in ("from_mm","to_mm","delta_mm"))
    if not all(type(v) in (int,float) and -1e6<v<1e6 for v in (before,after,delta)):
        return None
    if before==after or delta==0 or abs(before+delta-after)>1e-6 or abs(target["center"]-after)>1e-6:
        return None
    return {"opening":opening,"partition_id":part,"axis":axis}


def _checked_opening_mark(noun, name):
    name=name.upper()
    if noun and noun.lower() in ("door","doorway","window"):
        if not name.startswith("W" if noun.lower()=="window" else "D"):
            raise InputError(f"{name} does not match the stated opening type ({noun.lower()}). Confirm the opening mark.")
    return name


def incomplete_chat_move(instruction, model, previous_operation=None):
    """Ask for exact missing fields without calculating or minting a proposal."""
    if not isinstance(instruction,str) or len(instruction)>200:
        return None
    text=instruction.strip()
    candidates = [(p,r,s,False) for p,r,s in _CHAT_INCOMPLETE]
    candidates += [(p,r,s,True) for p,r,s in _CHAT_IT_INCOMPLETE]
    for pattern,required,shape,referential in candidates:
        if not (m:=pattern.fullmatch(text)):
            continue
        if referential:
            context=move_context(model,previous_operation or {})
            if not context or "opening" not in context:
                raise InputError("There is no current opening for ‘it’. Name the opening explicitly, e.g. Move D01 100 mm east.")
            name=context["opening"]
            rest=m.groups()
        else:
            noun,mark,*rest=m.groups()
            name=_checked_opening_mark(noun,mark)
        target,part,axis=_chat_target(model,name)
        if target is None:
            raise InputError(f"Opening {name} was not found in this project revision.")
        allowed=("east","west") if axis=="x" else ("north","south")
        direction=(rest[0] if shape=="direction" else rest[1] if shape=="number" else None)
        if direction and direction.lower() not in allowed:
            raise InputError(f"{name} must move along its host: {allowed[0]} or {allowed[1]}.")
        if shape in ("number","amount") and not 0<Decimal(rest[0])<1_000_000:
            raise InputError("Enter a positive move within the model editing range.")
        if shape=="amount":
            multiplier=_UNIT.get(rest[1].lower())
            if multiplier is None:
                raise InputError("Use a supported distance unit, such as mm, cm, m, or inches.")
            if Decimal(rest[0])*multiplier>=1_000_000:
                raise InputError("Enter a positive move within the model editing range.")
        if shape=="number" and direction is None:
            required=("unit","direction")
        return name,part,required,allowed
    return None


def parse_chat_move(instruction, model, previous_operation):
    """Resolve a single explicit label or an unambiguous project-local pronoun."""
    if not isinstance(instruction,str) or len(instruction)>200:
        raise InputError("Enter one opening move of at most 200 characters.")
    text=instruction.strip()
    m=_CHAT_EXPLICIT.fullmatch(text)
    if m:
        noun,name,value,unit,direction=m.groups()
        name=_checked_opening_mark(noun,name)
    elif m:=_CHAT_FOLLOW_UP.fullmatch(text):
        context=move_context(model,previous_operation)
        if context is None or "opening" not in context:
            raise InputError("There is no current opening for ‘it’. Name the opening explicitly, e.g. Move D01 100 mm east.")
        name=context["opening"]
        value,unit,direction=m.groups()
    else:
        raise InputError("Use one opening move, e.g. Move D01 300 mm east or Move it another 100 mm east.")
    target,part,axis=_chat_target(model,name)
    if target is None:
        raise InputError(f"Opening {name} was not found in this project revision.")
    along=("east","west") if axis=="x" else ("north","south")
    direction=direction.lower()
    if direction not in along:
        raise InputError(f"{name} must move along its host: {along[0]} or {along[1]}.")
    multiplier=_UNIT.get(unit.lower())
    if multiplier is None:
        raise InputError("Use a supported distance unit, such as mm, cm, m, or inches.")
    amount=Decimal(value)*multiplier
    if not 0<amount<1_000_000:
        raise InputError("Enter a positive move within the model editing range.")
    return name,float(amount if direction==along[0] else -amount),part


_CHAT_KEEP_EXTERIOR=re.compile(r"(?:please\s+)?keep\s+the\s+exterior\s+unchanged\s*\.?\s*",re.I)

def is_exterior_lock_instruction(instruction):
    """Only the explicit positive rule is supported; never infer an unlock."""
    return (isinstance(instruction,str) and len(instruction)<=200
            and _CHAT_KEEP_EXTERIOR.fullmatch(instruction.strip()) is not None)


def is_drawing_set_request(instruction):
    return (isinstance(instruction,str) and len(instruction)<=200
            and re.fullmatch(r"(?:please\s+|can\s+you\s+)?(?:create|make|generate)\s+dimensioned\s+drawings\s*[.?]?",instruction.strip(),re.I) is not None)


def is_assumptions_question(instruction):
    return (isinstance(instruction,str) and len(instruction)<=200
            and re.fullmatch(r"what\s+assumptions\s+are\s+we\s+using\s*\??",instruction.strip(),re.I) is not None)


_WINDOW_STYLE_MARK=re.compile(r"(?:please\s+)?apply\s+timber[ -]grid\s+to\s+(W[0-9]{1,4})\s*\.?",re.I)
_WINDOW_STYLE_WALL=re.compile(
    r"(?:please\s+)?apply\s+timber[ -]grid\s+to\s+(?:all\s+)?(?:the\s+)?windows\s+on\s+(?:the\s+)?"
    r"(north|south|east|west)\s+wall\s*\.?",re.I)


def parse_window_style(instruction, model):
    if not isinstance(instruction,str) or len(instruction)>200:
        return None
    text=instruction.strip()
    if m:=_WINDOW_STYLE_MARK.fullmatch(text):
        mark=m[1].upper()
        target=next((o for o in model["openings"] if o["id"]==mark),None)
        if target is None:
            raise InputError(f"Window {mark} was not found in this project revision.")
        return target["wall"],[mark]
    if m:=_WINDOW_STYLE_WALL.fullmatch(text):
        wall=m[1].lower()
        targets=wall_windows(model,wall)
        if not 1<=len(targets)<=2:
            raise InputError("Apply timber grid to one or two existing windows on the same wall.")
        return wall,[o["id"] for o in targets]
    return None


_ENTRY_COURTESY=(r"(?:please\s+|(?:can|could|would)\s+(?:you|we)\s+(?:please\s+)?"
                 r"|i\s+(?:want|need|would\s+like)\s+to\s+|i[’']d\s+like\s+to\s+|let[’']s\s+)?")
_ENTRY_DESIRE=r"(?:i\s+(?:want|need|would\s+like)|i[’']d\s+like)\s+"
_ENTRY_NOUN=r"(?:the\s+)?(?:(?:front|exterior|external)\s+)?(?:entrance|entry)(?:\s+door)?|(?:the\s+)?(?:front|exterior|external)\s+door"
_ENTRY_TARGET=r"(?:"+_ENTRY_NOUN+r")"
_ENTRY_DIRECTIVE=r"(?:move|relocate|place|put|shift|change)\s+"+_ENTRY_TARGET
_ENTRY_END=r"(?:\s*,?\s+please)?\s*[.?]?"
_ENTRY_SIDE=(r"\s+(?:to|on|onto)\s+(?:the\s+)?(north|east|south|west)"
             r"(?:(?:ern|-facing)?\s+(?:side|wall|facade|façade))?(?:\s+instead)?")
_COURTYARD_ENTRY=re.compile(
    r"(?:"+_ENTRY_COURTESY+_ENTRY_DIRECTIVE+r"|"+_ENTRY_DESIRE+_ENTRY_TARGET+r"(?:\s+(?:moved|relocated))?)"
    +_ENTRY_SIDE+_ENTRY_END,re.I)


def parse_courtyard_entry(instruction):
    if not isinstance(instruction,str) or len(instruction)>200:
        return None
    match=_COURTYARD_ENTRY.fullmatch(instruction.strip())
    return match[1].lower() if match is not None else None


_UNSPECIFIED_COURTYARD_ENTRY=re.compile(
    _ENTRY_COURTESY+r"(?:"+_ENTRY_DIRECTIVE+r"(?:\s+(?:to|on|onto)\s+(?:a\s+different|another)\s+(?:side|wall))?|change\s+"+_ENTRY_TARGET+r"\s+(?:location|position)"
    r"|change\s+the\s+(?:location|position)\s+of\s+"+_ENTRY_TARGET
    +r"|change\s+which\s+(?:side|wall)\s+"+_ENTRY_TARGET+r"\s+is\s+on"
    +r"|change\s+where\s+"+_ENTRY_TARGET+r"\s+is(?:\s+located)?)"
    +_ENTRY_END,re.I)


def is_unspecified_courtyard_entry(instruction):
    return (isinstance(instruction,str) and len(instruction)<=200
            and _UNSPECIFIED_COURTYARD_ENTRY.fullmatch(instruction.strip()) is not None)


_CONCEPT_ROOM_ROOF=re.compile(r"(?:please\s+)?apply\s+the\s+concept\s+room\s+roof\s*\.?",re.I)


def is_courtyard_roof_request(instruction):
    return (isinstance(instruction,str) and len(instruction)<=110
            and _CONCEPT_ROOM_ROOF.fullmatch(instruction.strip()) is not None)


def operation_summary(operation):
    if operation.get("type")=="layer_lock_update":
        from layer_locks import GROUPS
        target=operation["target"]
        label=GROUPS.get(target["id"],target["id"].replace("_"," ").title()) if target["kind"]=="group" else target["id"].replace("_"," ").title()
        return f"{label} {'locked' if operation['locked'] else 'unlocked'}. Geometry unchanged."
    """Reconstruct a display message from safe typed data, never a raw input."""
    kind=operation["type"]
    if kind=="courtyard_interior_screen_add":
        screen=operation["screen"]
        return f"Added freestanding concept screen P01 inside the {screen['room'].removeprefix('room_')} room. Existing enclosure and walk unchanged."
    if kind=="courtyard_interior_passage_move":
        return f"Moved screen passage D01 from station {operation['from_station_mm']:g} to {operation['to_station_mm']:g} mm. Existing enclosure and walk unchanged."
    if kind=="courtyard_room_roof_apply":
        return "Added four concept room-roof wings. Rooms, covered walk and open courtyard stay unchanged."
    if kind=="courtyard_window_glaze":
        return f"Added six inset glazing sheets to {operation['opening']}. The aperture and timber frame stay unchanged."
    if kind=="courtyard_window_group_move":
        wall=operation["host"].removeprefix("outside_")
        delta=operation["delta_mm"]
        direction=(("east" if delta>0 else "west") if wall in ("north","south") else ("north" if delta>0 else "south"))
        marks=", ".join(row["opening"] for row in operation["members"])
        return f"Moved {marks} on the {wall} wall {abs(delta):.12g} mm {direction}."
    if kind=="courtyard_window_frame_apply":
        return f"Applied a timber-grid frame to {operation['opening']}: six open panes, no glazing."
    if kind=="courtyard_window_width":
        return (f"Changed {operation['opening']} from {operation['from_width_mm']:.12g} to "
                f"{operation['to_width_mm']:.12g} mm wide. Centre, sill and head stay fixed.")
    if kind=="courtyard_window_add":
        return f"Added courtyard aperture {operation['opening']} on the {operation['host'].removeprefix('outside_')} wall."
    if kind=="courtyard_entry_window_batch":
        move,window=operation["steps"]
        return (f"Moved the entrance from {move['from_side']} to {move['to_side']}, then added {window['opening']} "
                f"on the {window['host'].removeprefix('outside_')} wall in one revision.")
    if kind=="courtyard_entry_relocate":
        return f"Moved the courtyard entrance from {operation['from_side']} to {operation['to_side']}."
    if kind=="door_aperture_add":
        door=operation["aperture"]
        return f"Cut concept door opening {door['id']} in the {door['wall']} wall."
    if kind=="window_aperture_add":
        window=operation["aperture"]
        return f"Cut unfilled window opening {window['id']} in the {window['wall']} wall."
    if kind=="window_assembly_apply":
        marks=", ".join(operation["openings"])
        return f"Applied timber grid to {marks} on the {operation['wall']} wall (3 by 2 frame only; no glazing or aperture change)."
    if kind=="window_group_shift":
        members=operation["members"]
        marks=", ".join(row["opening"] for row in members)
        wall,delta=operation["wall"],operation["delta_mm"]
        direction=(("east" if delta>0 else "west") if wall in ("north","south")
                   else ("north" if delta>0 else "south"))
        noun="window" if len(members)==1 else "windows"
        return f"Moved {len(members)} {noun} on the {wall} wall {abs(delta):.12g} mm {direction}: {marks}."
    if kind=="design_context_update":
        return "Updated project design context."
    if kind=="rules_update":
        return "Enabled Keep exterior unchanged." if operation["exterior_locked"] else "Disabled Keep exterior unchanged."
    if kind=="import":
        return "Created the project."
    if kind=="courtyard_room_link_add":
        a,b=(k.removeprefix("room_") for k in operation["nodes"])
        return f"Added an open passage between the {a} and {b} rooms. The enclosure and covered walk stay fixed."
    if kind=="courtyard_court_resize":
        l,d=operation["to_mm"]
        return f"Resized the open court to {l:g} × {d:g} mm. Room and walk boundaries change; the outside enclosure stays fixed."
    if kind=="courtyard_underlay_add":
        return "Attached a read-only DXF control outline. Model geometry and native exports are unchanged."
    if kind=="courtyard_restore":
        return f"Restored geometry from revision {operation['restored_from']}. Current project context and locks stay in place."
    if kind=="restore":
        return f"Restored revision {operation['restored_from']}."
    if kind in ("v4_door_center","v4_door_recenter"):
        step=operation["steps"][0]
        return f"Center {step['opening']} on {step['partition_id']} at {step['to_mm']:g} mm. Walls and exterior unchanged."
    if kind in ("v4_door_pair","v4_door_offset"):
        def describe(step):
            direction={"x":("west","east"),"y":("south","north")}[step["axis"]][step["delta_mm"]>0]
            return f"{step['opening']} on {step['partition_id']} {abs(step['delta_mm'])} mm {direction}"
        return "Move "+" and ".join(map(describe,operation["steps"]))+". Walls and exterior unchanged."
    if kind=="v4_spanning_shift":
        delta=operation["delta_mm"]
        direction={"x":("west","east"),"y":("south","north")}[operation["shift_axis"]][delta>0]
        return (f"Move {operation['partition_id']} {abs(delta)} mm {direction} with doorway {operation['opening']}. "
                f"Adjust the {operation['branch_endpoint']} of {operation['branch_id']} to meet it. "
                f"{operation['branch_opening']} stays in place. Exterior locked.")
    if kind=="partition_add":
        return f"Added partition {operation['partition_id']}."
    if kind=="partition_remove":
        return f"Removed partition {operation['partition_id']}."
    opening=operation["opening"]
    target=f"{opening} in partition {operation['partition_id']}" if kind=="partition_doorway_move" else opening
    return f"Moved {target} along its wall: {operation['from_mm']:.12g} → {operation['to_mm']:.12g} mm."
