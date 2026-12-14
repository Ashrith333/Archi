"""One exact, freestanding concept partition on a saved rectangular shell."""
import math
import re

from door_aperture import supported
from model import InputError
from partition import valid_partition_mark

FIELDS={"id","axis","start","end","centerline","thickness","height"}
NUM=r"[0-9]{1,6}(?:\.[0-9]{1,6})?"
EXAMPLE="Add interior partition P67 along x, centerline 3200 mm, start 1800 mm, end 6100 mm, thickness 120 mm, height 2450 mm"
CAVEAT="One modeled interior solid, not a structural design or an inferred room. No doorway, ventilation, access or compliance is verified."
_PATTERN=re.compile(
    rf"(?:please\s+)?add\s+interior\s+partition\s+(P[0-9]{{1,4}})\s+along\s+([xy]),\s*"
    rf"cent(?:er|re)line\s+({NUM})\s+mm,\s*start\s+({NUM})\s+mm,\s*end\s+({NUM})\s+mm,\s*"
    rf"(?:thickness|width)\s+({NUM})\s+mm,\s*height\s+({NUM})\s+mm\s*[.?]?",re.I
)


def typed(raw):
    if (not isinstance(raw,dict) or raw.keys()!=FIELDS or not valid_partition_mark(raw["id"])
        or not isinstance(raw["axis"],str) or raw["axis"] not in ("x","y")
        or any(type(raw[k]) not in (int,float) or not 0<raw[k]<1e6 for k in FIELDS-{"id","axis"})
        or not raw["start"]<raw["end"]):
        raise InputError("Specify one new P mark, x/y axis, and positive increasing measured partition dimensions.")
    return {key:raw[key] for key in ("id","axis","centerline","start","end","thickness","height")}


def parse(instruction):
    if not isinstance(instruction,str) or len(instruction)>200:
        return None
    text=instruction.strip()
    if not re.match(r"(?:please\s+)?add\s+interior\s+partition\b",text,re.I):
        return None
    m=_PATTERN.fullmatch(text)
    if not m:
        raise InputError("Specify exactly one measured interior partition, for example: "+EXAMPLE+".")
    mark,axis,*numbers=m.groups()
    return typed({"id":mark.upper(),"axis":axis.lower(),**dict(zip(("centerline","start","end","thickness","height"),map(float,numbers)))})


def check_preview(change,partition):
    added=(partition["end"]-partition["start"])*partition["thickness"]*partition["height"]
    if (change["status"]!="added" or change["removed_mm3"]!=0 or
            not math.isclose(added,change["added_mm3"],rel_tol=0,abs_tol=.01)):
        raise InputError("The CAD kernel could not verify exactly one new freestanding partition.")
