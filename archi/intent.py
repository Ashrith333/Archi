"""Bounded natural-language edit planner. Plans cannot commit revisions."""
import re
from decimal import Decimal
from model import InputError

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
