"""Deterministic text-to-rectangle intake; unsupported requests are not inferred."""
from decimal import Decimal
import re

from model import InputError, validate

_MAX_TEXT = 3000
_MAX_UTF8_BYTES = 3072
_NUM = r"[+-]?(?:[0-9]{1,8}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})"
_UNITS = {
    "mm": ("mm","1"), "millimeter": ("mm","1"), "millimeters": ("mm","1"),
    "millimetre": ("mm","1"), "millimetres": ("mm","1"),
    "cm": ("cm","10"), "centimeter": ("cm","10"), "centimeters": ("cm","10"),
    "centimetre": ("cm","10"), "centimetres": ("cm","10"),
    "m": ("m","1000"), "meter": ("m","1000"), "meters": ("m","1000"),
    "metre": ("m","1000"), "metres": ("m","1000"),
    "in": ("in","25.4"), "inch": ("in","25.4"), "inches": ("in","25.4"),
    "ft": ("ft","304.8"), "foot": ("ft","304.8"), "feet": ("ft","304.8"),
}
_UNIT_PATTERN = "|".join(sorted(_UNITS,key=lambda s:(-len(s),s)))


def _dist(name):
    return rf"(?P<{name}>{_NUM})\s*(?P<{name}_unit>{_UNIT_PATTERN})"


_SHELL = re.compile(
    rf"(?:(?:build|create|make)\s+(?:a\s+)?)?rectangular\s+shell(?:\s+with\s+footprint)?\s*:?\s*"
    rf"{_dist('length')}\s*(?:by|x|×)\s*{_dist('depth')}", re.I
)
_WALLS = re.compile(
    rf"(?:exterior\s+)?walls?\s*:?\s*{_dist('thickness')}\s+thick(?:\s+and\s+|\s*,\s*){_dist('height')}\s+(?:high|tall)",
    re.I
)
_SLAB = re.compile(rf"(?:floor\s+)?slab\s*:?\s*{_dist('slab')}\s+thick", re.I)
_OPENING = re.compile(
    rf"(?P<kind>door|window)\s+(?P<label>[DW][0-9]{{1,4}})\s+on\s+(?:the\s+)?"
    rf"(?P<wall>north|south|east|west)\s+wall\s*,\s*"
    rf"(?:center(?:line)?|centre(?:line)?)\s*(?:at\s+|[:=]\s*)?{_dist('center')}\s*,\s*"
    rf"width\s*[:=]?\s*{_dist('width')}\s*,\s*height\s*[:=]?\s*{_dist('height')}\s*,\s*"
    rf"(?:sill|base)\s*[:=]?\s*{_dist('base')}", re.I
)
_NO_OPENINGS = re.compile(r"no\s+openings", re.I)
_CLAUSES = {
    "shell": (_SHELL, ("length","depth")),
    "walls": (_WALLS, ("thickness","height")),
    "slab": (_SLAB, ("slab",)),
}
_HELP = (
    "Use clauses like 'Rectangular shell 7.8 m by 5.2 m; walls 200 mm thick and 3.1 m high; "
    "slab 180 mm thick'. An opening needs ID, wall, center, width, height and sill, each dimension with its own unit."
)


def parse_text_brief(brief):
    """Return (canonical millimetre graph, numeric source evidence and assumptions)."""
    if not isinstance(brief,str) or not 0<len(brief)<=_MAX_TEXT:
        raise InputError(f"Enter a text brief of up to {_MAX_TEXT} characters.")
    try:
        if len(brief.encode("utf-8"))>_MAX_UTF8_BYTES:
            raise InputError("Text brief exceeds the 3 KiB UTF-8 limit.")
    except UnicodeError as exc:
        raise InputError("Text brief must contain valid Unicode text.") from exc
    clauses = [c.strip() for c in re.split(r"[;\n]+", brief) if c.strip()]
    if not 3<=len(clauses)<=23:
        raise InputError("This profile requires a shell, walls, slab, and at most 20 opening clauses. "+_HELP)
    graph = {"openings":[]}
    evidence = {}
    seen = set()
    ids = set()
    no_openings = False

    def dimension(match,name,index,key=None,*,allow_zero=False):
        raw = match[name]
        unit, factor = _UNITS[match[name+"_unit"].lower()]
        mm = Decimal(raw)*Decimal(factor)
        if mm<0 or (mm==0 and not allow_zero) or mm>=1_000_000:
            raise InputError(f"Clause {index} has an invalid dimension for {key or name}. It must fit this local model.")
        value = float(mm)
        evidence[key or name] = {"clause":index,"value_as_written":raw,"unit":unit,"mm":value}
        return value

    for index, raw in enumerate(clauses,1):
        clause=raw[:-1].strip() if raw.endswith(".") else raw
        for kind,(pattern,field_names) in _CLAUSES.items():
            m=pattern.fullmatch(clause)
            if m:
                if kind in seen:
                    raise InputError(f"Multiple {kind} clauses. Use one authoritative set of dimensions.")
                seen.add(kind)
                for field in field_names:
                    graph[field]=dimension(m,field,index)
                break
        else:
            if _NO_OPENINGS.fullmatch(clause):
                if no_openings or graph["openings"]:
                    raise InputError("The opening instructions conflict. Use one opening list or 'no openings'.")
                no_openings=True
                continue
            m=_OPENING.fullmatch(clause)
            if not m:
                raise InputError(f"Clause {index} is outside the supported text format, or is missing a dimension/unit. "+_HELP)
            if no_openings:
                raise InputError("The opening instructions conflict. Use one opening list or 'no openings'.")
            label=m["label"].upper()
            if label[0]!=m["kind"][0].upper():
                # 'window' and 'door' both start with their defined model ID prefix.
                raise InputError(f"{label} does not match the declared opening type.")
            if label in ids:
                raise InputError(f"Opening {label} was defined more than once. Use one set of dimensions.")
            ids.add(label)
            opening={"id":label,"wall":m["wall"].lower()}
            for field in ("center","width","height","base"):
                opening[field]=dimension(m,field,index,f"openings.{label}.{field}",allow_zero=(field=="base"))
            graph["openings"].append(opening)

    if set(_CLAUSES)-seen:
        raise InputError("Missing required clause: "+", ".join(sorted(set(_CLAUSES)-seen))+".")
    validate(graph)
    return graph,{
        "method":"deterministic_text_brief_v1",
        "unit":"mm",
        "evidence":evidence,
        "assumptions":[
            "Only a single rectangular shell, its four equal-thickness full-height exterior walls, and a full-footprint floor slab are modeled.",
            "Footprint is X then Y. The outside southwest corner is (0,0); finished floor and slab top are Z=0.",
            "Centerlines on north/south walls measure east from the west exterior edge; east/west wall centerlines measure north from the south exterior edge.",
            "Openings are cut as voids only; no door/window leaf or assembly is inferred.",
        ]+([] if graph["openings"] else ["No openings are modeled."]),
    }
