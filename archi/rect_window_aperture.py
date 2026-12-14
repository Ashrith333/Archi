"""One explicit unfilled rectangular window aperture in an eligible shell."""
import copy
import re

from door_aperture import WALLS, KEYS, supported
from model import InputError, validate

TYPE="window_aperture_add"
REGISTRY="exterior_window_registry"
MARK=re.compile(r"W[0-9]{1,4}")
_LIMIT=256
_NUM=r"[0-9]{1,6}(?:\.[0-9]{1,6})?"
_PARSE=re.compile(
    rf"(?:please\s+)?add\s+window\s+(W[0-9]{{1,4}})\s+(?:on|to)\s+(?:the\s+)?"
    rf"(north|east|south|west)\s+wall,\s*(?:cent(?:er|re)|station)\s+({_NUM})\s+mm,\s*"
    rf"width\s+({_NUM})\s+mm,\s*height\s+({_NUM})\s+mm,\s*sill\s+({_NUM})\s+mm\s*[.?]?",
    re.I,
)
EXAMPLE="Add window W57 to the west wall, center 3150 mm, width 1210 mm, height 1370 mm, sill 860 mm"
HELP=f"Supply one new W mark, cardinal exterior wall and dimensions, for example: {EXAMPLE}."
CAVEAT="Unfilled concept opening only. No frame, leaf, glazing, real operability, airflow, structure or compliance is verified."


def typed(aperture):
    if (not isinstance(aperture,dict) or aperture.keys()!=KEYS or
            not isinstance(aperture["id"],str) or not MARK.fullmatch(aperture["id"]) or
            not isinstance(aperture["wall"],str) or aperture["wall"] not in WALLS or
            any(type(aperture[k]) not in (int,float) or not 0<aperture[k]<1_000_000
                for k in ("center","width","height","base"))):
        raise InputError("A window aperture needs a unique W mark, wall, positive center/width/height and a strictly positive sill.")
    return {k:aperture[k] for k in ("id","wall","center","width","height","base")}


def parse(instruction):
    if not isinstance(instruction,str) or len(instruction)>200:
        return None
    text=instruction.strip()
    if not re.match(r"(?:please\s+)?add\s+window\b",text,re.I):
        return None
    match=_PARSE.fullmatch(text)
    if not match:
        raise InputError(HELP)
    mark,wall,center,width,height,sill=match.groups()
    return typed(dict(id=mark.upper(),wall=wall.lower(),center=float(center),
                      width=float(width),height=float(height),base=float(sill)))


def reservations(doc):
    marks=doc.get(REGISTRY,[])
    if (not isinstance(marks,list) or len(marks)>_LIMIT or
            any(not isinstance(mark,str) or not MARK.fullmatch(mark) for mark in marks) or
            marks!=sorted(set(marks))):
        raise InputError("Saved exterior window mark reservations are invalid.")
    return marks


def prepare(doc,aperture):
    if not supported(doc):
        raise InputError("New window apertures are supported only in written-brief or explicitly reviewed DXF rectangular shells without attached dividers.")
    aperture=typed(aperture)
    used=reservations(doc)
    mark=aperture["id"]
    if mark in used or any(o["id"]==mark for o in doc["model"]["openings"]):
        raise InputError("Choose a new W mark. Existing and previously reserved window marks cannot be reused.")
    if len(used)>=_LIMIT:
        raise InputError("This project has reached its lifetime window-mark limit.")
    model=copy.deepcopy(doc["model"])
    model["openings"].append(aperture)
    validate(model)
    return model,{"type":TYPE,"aperture":aperture},sorted([*used,mark])
