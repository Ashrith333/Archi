"""Explicit concept aperture in supported rectangular projects."""
import copy
import math
import re

from model import InputError, is_courtyard, validate

TYPE="door_aperture_add"
MARK=re.compile(r"D[0-9]{1,4}")
WALLS=("north","east","south","west")
KEYS={"id","wall","center","width","height","base"}
REGISTRY="exterior_door_registry"
_LIMIT=256
_NUM=r"[0-9]{1,6}(?:\.[0-9]{1,6})?"
_PARSER=re.compile(
    rf"(?:please\s+)?add\s+door\s+(D[0-9]{{1,4}})\s+on\s+(?:the\s+)?"
    rf"(north|east|south|west)\s+wall,\s*(?:cent(?:er|re)|station)\s+({_NUM})\s+mm,\s*"
    rf"width\s+({_NUM})\s+mm,\s*height\s+({_NUM})\s+mm,\s*sill\s+({_NUM})\s+mm\s*[.?]?",re.I
)
EXAMPLE="Add door D62 on the north wall, center 4100 mm, width 925 mm, height 2140 mm, sill 0 mm"
HELP=f"Supply one new door mark, cardinal exterior wall and dimensions, for example: {EXAMPLE}."
CAVEAT="Concept aperture only. No door leaf, frame, hardware, structure, site access or compliance is verified."


def supported(doc):
    model=doc["model"]
    source=doc["source"]
    return (not is_courtyard(model) and not any(p.get("topology") for p in model.get("partitions",[]))
            and (source.get("kind")=="brief" or
                 (source.get("kind")=="dxf" and isinstance(source.get("dxf_shell_review"),dict)
                  and "dxf" not in source)))


def typed(aperture):
    if (not isinstance(aperture,dict) or aperture.keys()!=KEYS
            or not isinstance(aperture["id"],str) or not MARK.fullmatch(aperture["id"])
            or not isinstance(aperture["wall"],str) or aperture["wall"] not in WALLS
            or any(type(aperture[k]) not in (int,float) or not 0<aperture[k]<1_000_000
                   for k in ("center","width","height"))
            or type(aperture["base"]) not in (int,float) or aperture["base"]!=0):
        raise InputError("A door aperture needs a unique D mark, wall, positive center/width/height, and explicit sill 0 mm.")
    return {k:aperture[k] for k in ("id","wall","center","width","height","base")}


def parse(instruction):
    if not isinstance(instruction,str) or len(instruction)>200:
        return None
    text=instruction.strip()
    if not re.match(r"(?:please\s+)?add\s+door\b",text,re.I):
        return None
    m=_PARSER.fullmatch(text)
    if not m:
        raise InputError(HELP)
    label,wall,center,width,height,sill=m.groups()
    return typed(dict(id=label.upper(),wall=wall.lower(),center=float(center),width=float(width),
                      height=float(height),base=float(sill)))


def reservations(doc):
    marks=doc.get(REGISTRY,[])
    if (not isinstance(marks,list) or len(marks)>_LIMIT
            or any(not isinstance(mark,str) or not MARK.fullmatch(mark) for mark in marks)
            or marks!=sorted(set(marks))):
        raise InputError("Saved exterior aperture mark reservations are invalid.")
    partition_marks={p.get("doorway",{}).get("id") for p in doc["model"].get("partitions",[])}
    if partition_marks & set(marks):
        raise InputError("Exterior and interior doorway mark reservations conflict.")
    return marks


def prepare(doc, aperture, partition_history):
    if not supported(doc):
        raise InputError("New door apertures are supported only in written-brief or explicitly reviewed DXF rectangular shells without attached dividers.")
    aperture=typed(aperture)
    used=reservations(doc)
    mark=aperture["id"]
    if mark in used or mark in partition_history or any(o["id"]==mark for o in doc["model"]["openings"]):
        raise InputError("Choose a new D mark. Existing and previously reserved doorway marks cannot be reused.")
    if len(used)>=_LIMIT:
        raise InputError("This project has reached its lifetime aperture-mark limit.")
    model=copy.deepcopy(doc["model"])
    model["openings"].append(aperture)
    validate(model)
    return model,{"type":TYPE,"aperture":aperture},sorted([*used,mark])


def check_preview(change,aperture,wall_thickness):
    removed=wall_thickness*aperture["width"]*aperture["height"]
    if (change["status"]!="modified" or change["added_mm3"]!=0
            or not math.isclose(change["removed_mm3"],removed,rel_tol=0,abs_tol=.01)):
        raise InputError("The CAD kernel could not verify that exactly one rectangular aperture was removed from its host.")
