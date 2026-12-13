"""Import an ASCII DXF conforming to the explicit Archi Envelope V1 profile."""
from decimal import Decimal
from io import StringIO
import math
import re

import ezdxf
from ezdxf.lldxf.const import DXFError

from model import InputError, validate

MAX_FILE = 8 * 1024**2
MAX_TAGS = 160_000
MAX_ENTITIES = 200
MAX_ABS_MM = 1_000_000
XY_TOL_MM = 1e-6  # Only floating-point noise, not a drafting snap tolerance.
UNITS = {
    1: ("in", Decimal("25.4")),
    2: ("ft", Decimal("304.8")),
    4: ("mm", Decimal(1)),
    5: ("cm", Decimal(10)),
    6: ("m", Decimal(1000)),
}
OPENING_ID = r"[DW][0-9]{1,4}"
NUMBER = r"[+-]?(?:\d{1,12}(?:\.\d{1,22})?|\.\d{1,22})"
OUTLINE = "ARCHI_OUTLINE"
NOTES = "ARCHI_NOTES"
OPENING = re.compile(rf"ARCHI_OPENING_({OPENING_ID})")
MARK_NOTE = re.compile(rf"OPENING\s+({OPENING_ID})\s+HOST=(NORTH|SOUTH|EAST|WEST)\s+HEIGHT=({NUMBER})\s+SILL=({NUMBER})", re.I)
SHELL_NOTE = re.compile(rf"(FFL|WALL_THICKNESS|WALL_HEIGHT|SLAB_THICKNESS)\s*=\s*({NUMBER})", re.I)
SHELL_FIELDS = {"FFL", "WALL_THICKNESS", "WALL_HEIGHT", "SLAB_THICKNESS"}


def _prescan(text):
    """Inspect raw tags to distinguish explicit units from library fallbacks."""
    lines = text.splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if len(lines) % 2 or not lines or len(lines)//2 > MAX_TAGS:
        raise InputError("Invalid or oversized ASCII DXF tag stream.")
    if any(len(line)>16_384 for line in lines):
        raise InputError("DXF tag values exceed the local intake limit.")
    codes = []
    for code_line in lines[::2]:
        code = code_line.strip()
        if not re.fullmatch(r"[0-9]{1,4}", code) or int(code)>1071:
            raise InputError("Invalid ASCII DXF group code.")
        codes.append(int(code))
    values = [s.strip() for s in lines[1::2]]
    if codes[-1] != 0 or values[-1] != "EOF":
        raise InputError("Invalid ASCII DXF: missing final EOF.")
    section = None
    seen = set()
    raw_units = []
    raw_entities = 0
    for i, (code, value) in enumerate(zip(codes, values)):
        if code == 0 and value == "SECTION":
            if section is not None or i + 1 >= len(codes) or codes[i + 1] != 2:
                raise InputError("Invalid DXF section structure.")
            section = values[i + 1]
            if section in seen:
                raise InputError("Duplicate ASCII DXF section.")
            seen.add(section)
        elif code == 0 and value == "ENDSEC":
            if section is None:
                raise InputError("Invalid DXF section terminator.")
            section = None
        elif code == 0 and value == "EOF":
            if section is not None or i != len(codes)-1:
                raise InputError("Invalid ASCII DXF EOF.")
        elif section == "HEADER" and code == 9 and value == "$INSUNITS":
            if i + 1 >= len(codes) or codes[i+1] != 70 or not re.fullmatch(r"[0-9]{1,3}",values[i+1]):
                raise InputError("Invalid $INSUNITS declaration.")
            raw_units.append(int(values[i+1]))
        elif section=="ENTITIES" and code==0:
            if value not in ("LWPOLYLINE","LINE","TEXT","VIEWPORT"):
                raise InputError("Unsupported DXF entity type in Envelope V1.")
            if value!="VIEWPORT":
                raw_entities+=1
                if raw_entities>MAX_ENTITIES:
                    raise InputError("Too many DXF entities for Envelope V1.")
    if not {"HEADER", "ENTITIES"} <= seen:
        raise InputError("ASCII DXF must contain HEADER and ENTITIES sections.")
    if len(raw_units) != 1:
        raise InputError("DXF requires one explicit $INSUNITS declaration; units are not inferred.")
    unit_code = raw_units[0]
    if unit_code not in UNITS:
        raise InputError("Unsupported $INSUNITS: use millimetres, centimetres, metres, inches, or feet (not unitless).")
    return unit_code,raw_entities


def _mm(raw, factor):
    # str preserves exact decimal file units for notes and stable values for
    # float coordinates produced by ezdxf.
    n = float(Decimal(str(raw))*factor)
    if not math.isfinite(n) or abs(n)>MAX_ABS_MM:
        raise InputError("DXF dimensions and coordinates must be finite and within the local CAD limits.")
    return n


def _zero(n):
    return abs(n) <= XY_TOL_MM


def _near(a, b):
    return abs(a-b) <= XY_TOL_MM


def _open_geometry(doc):
    if len(doc.layouts) > 12:
        raise InputError("Too many DXF layouts.")
    for layout in doc.layouts:
        if layout.name == "Model":
            continue
        # An unused default layout viewport is common DXF housekeeping; all
        # actual drafting geometry must be in model space for this profile.
        if any(e.dxftype() != "VIEWPORT" for e in layout):
            raise InputError("Unsupported paper-space drawing entities in Envelope V1.")
    for block in doc.blocks:
        if block.name.upper() in ("*MODEL_SPACE", "*PAPER_SPACE") or block.name.upper().startswith("*PAPER_SPACE"):
            continue
        if len(block) or block.block.is_xref or block.block.is_xref_overlay:
            raise InputError("Unsupported DXF block definitions or external references in Envelope V1.")
    modelspace = doc.modelspace()
    if len(modelspace)>MAX_ENTITIES:
        raise InputError("Too many DXF entities for the Envelope V1 profile.")
    return modelspace


def _outline(entity, factor):
    if not entity.closed or len(entity)!=4:
        raise InputError("ARCHI_OUTLINE must be one closed four-vertex LWPOLYLINE.")
    if not _zero(_mm(entity.dxf.elevation,factor)) or tuple(entity.dxf.extrusion)!=(0,0,1):
        raise InputError("ARCHI_OUTLINE must be planar in WCS XY at Z=0.")
    if not _zero(_mm(entity.dxf.get("const_width",0),factor)):
        raise InputError("ARCHI_OUTLINE cannot use a polyline width.")
    points=[]
    for x,y,start,end,bulge in entity.get_points("xyseb"):
        if not _zero(_mm(start,factor)) or not _zero(_mm(end,factor)) or bulge!=0:
            raise InputError("ARCHI_OUTLINE must have straight zero-width segments.")
        points.append((_mm(x,factor),_mm(y,factor)))
    xs,ys=zip(*points)
    lo_x,hi_x=min(xs),max(xs)
    lo_y,hi_y=min(ys),max(ys)
    if not _zero(lo_x) or not _zero(lo_y):
        raise InputError("ARCHI_OUTLINE exterior southwest corner must be WCS (0,0).")
    if hi_x<=XY_TOL_MM or hi_y<=XY_TOL_MM:
        raise InputError("ARCHI_OUTLINE exterior rectangle is degenerate.")
    corners=[]
    for x,y in points:
        ix=0 if _zero(x) else 1 if _near(x,hi_x) else None
        iy=0 if _zero(y) else 1 if _near(y,hi_y) else None
        if ix is None or iy is None:
            raise InputError("ARCHI_OUTLINE must be an axis-aligned rectangle.")
        corners.append((ix,iy))
    if len(set(corners)) != 4 or any(sum(a!=b for a,b in zip(c,d))!=1 for c,d in zip(corners,corners[1:]+corners[:1])):
        raise InputError("ARCHI_OUTLINE must follow the four rectangle edges without diagonals or crossings.")
    return float(hi_x),float(hi_y)


def _opening_span(entity, factor, wall, length, depth, mark):
    p=tuple(_mm(n,factor) for n in entity.dxf.start)
    q=tuple(_mm(n,factor) for n in entity.dxf.end)
    if not _zero(p[2]) or not _zero(q[2]) or not _zero(_mm(entity.dxf.get("thickness",0),factor)):
        raise InputError(f"{mark} opening marker must be a planar LINE at Z=0.")
    if wall in ("south","north"):
        host=0 if wall=="south" else depth
        if not _near(p[1],host) or not _near(q[1],host):
            raise InputError(f"{mark} LINE does not lie on its declared {wall} exterior wall edge.")
        lo,hi=sorted((p[0],q[0]))
    else:
        host=0 if wall=="west" else length
        if not _near(p[0],host) or not _near(q[0],host):
            raise InputError(f"{mark} LINE does not lie on its declared {wall} exterior wall edge.")
        lo,hi=sorted((p[1],q[1]))
    if _near(hi,lo):
        raise InputError(f"{mark} opening LINE has zero width.")
    return (hi+lo)/2,hi-lo


def parse_dxf(data):
    """Return the shared (model, warnings, planner) import result."""
    if not data or len(data)>MAX_FILE or b"\x00" in data:
        raise InputError("Use an ASCII text DXF of at most 8 MiB; binary DXF is unsupported.")
    try:
        text=data.decode("ascii")
    except UnicodeError:
        raise InputError("Use an ASCII text DXF with the documented annotation profile.") from None
    if any(ord(c)<32 and c not in "\r\n\t" for c in text):
        raise InputError("Invalid control character in ASCII DXF.")
    unit_code,raw_entities=_prescan(text)
    unit_name,factor=UNITS[unit_code]
    try:
        doc=ezdxf.read(StringIO(text))
        if doc.dxfversion < "AC1015" or doc.dxfversion > "AC1032":
            raise InputError("Envelope V1 requires a supported ASCII DXF version (R2000–R2018).")
        if doc.units!=unit_code:
            raise InputError("The DXF parser and the explicit $INSUNITS declaration disagree.")
        modelspace=_open_geometry(doc)
        if len(modelspace)!=raw_entities:
            raise InputError("DXF entity counts do not agree with the source profile.")
        notes={}
        markers={}
        annotations={}
        boundary=None
        envelope=False
        no_openings=False
        for entity in modelspace:
            layer=entity.dxf.layer.upper()
            if entity.dxf.get("invisible",0):
                raise InputError("Hidden DXF entities are unsupported in Envelope V1.")
            kind=entity.dxftype()
            if layer==OUTLINE:
                if kind!="LWPOLYLINE" or boundary is not None:
                    raise InputError("ARCHI_OUTLINE must contain exactly one LWPOLYLINE.")
                boundary=_outline(entity,factor)
            elif layer==NOTES:
                if kind!="TEXT":
                    raise InputError("ARCHI_NOTES accepts only single-line DXF TEXT annotations.")
                line=str(entity.dxf.text).strip()
                if len(line)>256:
                    raise InputError("Oversized ARCHI_NOTES annotation.")
                if re.fullmatch(r"ARCHI\s+ENVELOPE\s+V1",line,re.I) and not envelope:
                    envelope=True
                elif re.fullmatch(r"OPENINGS\s*=\s*NONE",line,re.I) and not no_openings:
                    no_openings=True
                elif m:=SHELL_NOTE.fullmatch(line):
                    name=m[1].upper()
                    if name in notes:
                        raise InputError(f"Duplicate or conflicting ARCHI_NOTES value: {name}.")
                    notes[name]=_mm(m[2],factor)
                elif m:=MARK_NOTE.fullmatch(line):
                    mark=m[1].upper()
                    if mark in annotations:
                        raise InputError(f"Duplicate or conflicting opening annotation: {mark}.")
                    annotations[mark]=(m[2].lower(),_mm(m[3],factor),_mm(m[4],factor))
                else:
                    raise InputError("Unsupported, duplicate, or ambiguous ARCHI_NOTES annotation.")
            elif m:=OPENING.fullmatch(layer):
                mark=m[1]
                if kind!="LINE" or mark in markers:
                    raise InputError(f"{layer} must contain exactly one straight LINE.")
                markers[mark]=entity
            else:
                raise InputError("Unsupported model-space layer or entity for Envelope V1; see the documented layer profile.")
    except InputError:
        raise
    except (DXFError, ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError):
        raise InputError("The ASCII DXF could not be parsed reliably as Envelope V1.") from None
    if not envelope:
        raise InputError("Missing ARCHI ENVELOPE V1 declaration in ARCHI_NOTES.")
    if boundary is None:
        raise InputError("Missing exterior rectangle on ARCHI_OUTLINE.")
    if SHELL_FIELDS-notes.keys():
        raise InputError("Missing ARCHI_NOTES fields: "+", ".join(sorted(SHELL_FIELDS-notes.keys()))+".")
    if notes["FFL"]!=0:
        raise InputError("Envelope V1 requires explicit FFL=0.")
    if set(markers)!=set(annotations):
        raise InputError("Each opening requires both a matching LINE marker and explicit host, height, and sill annotation.")
    if no_openings and markers or not no_openings and not markers:
        raise InputError("Declare OPENINGS=NONE only when there are no opening markers or notes.")
    length,depth=boundary
    openings=[]
    for mark,line in sorted(markers.items()):
        wall,height,sill=annotations[mark]
        center,width=_opening_span(line,factor,wall,length,depth,mark)
        openings.append(dict(id=mark,wall=wall,center=center,width=width,height=height,base=sill))
    model={
        "length":length,"depth":depth,"thickness":notes["WALL_THICKNESS"],
        "height":notes["WALL_HEIGHT"],"slab":notes["SLAB_THICKNESS"],"openings":openings,
    }
    validate(model)
    warnings=[
        f"DXF coordinates and declared elevations normalized from {unit_name} to mm.",
        "Exterior southwest is WCS (0,0); finished floor and slab top are Z=0.",
        "Opening width and centerline come from the LINE endpoints; host, height, and sill are explicit notes.",
    ]
    return model,warnings,"Deterministic ASCII DXF Envelope V1 import"
