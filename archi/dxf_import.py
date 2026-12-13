"""Import explicit ASCII Archi Envelope V1, V2, V3 or V4."""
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
PARTITION_ID = r"P[0-9]{1,4}"
INTERIOR_DOOR_ID = r"D[0-9]{1,4}"
NUMBER = r"[+-]?(?:\d{1,12}(?:\.\d{1,22})?|\.\d{1,22})"
OUTLINE = "ARCHI_OUTLINE"
NOTES = "ARCHI_NOTES"
OPENING = re.compile(rf"ARCHI_OPENING_({OPENING_ID})")
MARK_NOTE = re.compile(rf"OPENING\s+({OPENING_ID})\s+HOST=(NORTH|SOUTH|EAST|WEST)\s+HEIGHT=({NUMBER})\s+SILL=({NUMBER})", re.I)
PROFILE = re.compile(r"ARCHI\s+ENVELOPE\s+V([1234])",re.I)
PARTITION = re.compile(rf"ARCHI_PARTITION_({PARTITION_ID})")
INTERIOR_OPENING = re.compile(rf"ARCHI_PARTITION_OPENING_({INTERIOR_DOOR_ID})")
PARTITION_NOTE = re.compile(rf"PARTITION\s+({PARTITION_ID})\s+THICKNESS=({NUMBER})\s+HEIGHT=({NUMBER})",re.I)
INTERIOR_DOOR_NOTE = re.compile(rf"INTERIOR_DOOR\s+({INTERIOR_DOOR_ID})\s+HOST=({PARTITION_ID})\s+HEIGHT=({NUMBER})",re.I)
SPANNING_NOTE = re.compile(rf"SPANNING_PARTITION\s+({PARTITION_ID})",re.I)
BRANCH_NOTE = re.compile(rf"BRANCH_PARTITION\s+({PARTITION_ID})\s+HOST=({PARTITION_ID})",re.I)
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
                raise InputError("Unsupported DXF entity type in the Archi Envelope profile.")
            if value!="VIEWPORT":
                raw_entities+=1
                if raw_entities>MAX_ENTITIES:
                    raise InputError("Too many DXF entities for the Archi Envelope profile.")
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
            raise InputError("Unsupported paper-space drawing entities in the Archi Envelope profile.")
    for block in doc.blocks:
        if block.name.upper() in ("*MODEL_SPACE", "*PAPER_SPACE") or block.name.upper().startswith("*PAPER_SPACE"):
            continue
        if len(block) or block.block.is_xref or block.block.is_xref_overlay:
            raise InputError("Unsupported DXF block definitions or external references in the Archi Envelope profile.")
    modelspace = doc.modelspace()
    if len(modelspace)>MAX_ENTITIES:
        raise InputError("Too many DXF entities for the Archi Envelope profile.")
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


def _axis_line(entity, factor, mark, *, strict=False):
    p=tuple(_mm(n,factor) for n in entity.dxf.start)
    q=tuple(_mm(n,factor) for n in entity.dxf.end)
    if (not _zero(p[2]) or not _zero(q[2]) or not _zero(_mm(entity.dxf.get("thickness",0),factor))
            or tuple(entity.dxf.get("extrusion",(0,0,1)))!=(0,0,1)):
        raise InputError(f"{mark} requires a planar WCS LINE at Z=0.")
    constant_x,constant_y=(p[0]==q[0],p[1]==q[1]) if strict else (_near(p[0],q[0]),_near(p[1],q[1]))
    if constant_x==constant_y:
        raise InputError(f"{mark} requires a nonzero axis-aligned X or Y LINE.")
    axis,i=("y",1) if constant_x else ("x",0)
    start,end=sorted((p[i],q[i]))
    return axis,start,end,(p[1-i],q[1-i])


def _partitions(markers, annotations, door_markers, door_annotations, factor, *, spanning=None, branch=None):
    if not markers:
        raise InputError("Envelope V2 requires at least one partition; use Envelope V1 for a shell-only model.")
    if set(markers)!=set(annotations):
        raise InputError("Every partition requires one centerline LINE and a matching thickness/height note.")
    if set(door_markers)!=set(door_annotations):
        raise InputError("Every interior doorway requires one LINE and a matching host/height note.")
    if branch is not None:
        mark,host=branch
        if mark==host or host!=spanning or set(markers)!={spanning,mark} or len(door_markers)!=2:
            raise InputError("Envelope V4 requires the declared main and branch partitions, each with a doorway.")
    elif spanning is not None and (set(markers)!={spanning} or len(door_markers)!=1):
        raise InputError("Envelope V3 requires exactly the declared spanning partition and one doorway.")
    parts={}
    for mark,line in sorted(markers.items()):
        axis,start,end,normal=_axis_line(line,factor,mark,strict=spanning is not None)
        thickness,height=annotations[mark]
        parts[mark]=dict(id=mark,axis=axis,start=start,end=end,centerline=sum(normal)/2,
                         thickness=thickness,height=height)
        if mark==spanning:
            parts[mark]["topology"]="spanning"
        elif branch is not None and mark==branch[0]:
            parts[mark].update(topology="branch",host=branch[1])
    for mark,line in sorted(door_markers.items()):
        host,height=door_annotations[mark]
        part=parts.get(host)
        if part is None:
            raise InputError(f"{mark} references an unknown interior partition host.")
        if "doorway" in part:
            raise InputError(f"{host} permits only one interior doorway.")
        axis,start,end,normal=_axis_line(line,factor,mark,strict=spanning is not None)
        same=(lambda c:c==part["centerline"]) if spanning is not None else (lambda c:_near(c,part["centerline"]))
        if axis!=part["axis"] or not all(same(c) for c in normal):
            raise InputError(f"{mark} doorway LINE must follow its declared host {host} centerline and axis.")
        part["doorway"]=dict(id=mark,center=(start+end)/2,width=end-start,height=height)
    return list(parts.values())


def parse_dxf(data, *, include_provenance=False):
    """Return model, warnings and planner, optionally including typed unit provenance."""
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
            raise InputError("The Archi Envelope profile requires ASCII DXF R2000–R2018.")
        if doc.units!=unit_code:
            raise InputError("The DXF parser and the explicit $INSUNITS declaration disagree.")
        modelspace=_open_geometry(doc)
        if len(modelspace)!=raw_entities:
            raise InputError("DXF entity counts do not agree with the source profile.")
        notes={}
        markers={}
        annotations={}
        spanning=None
        branch=None
        partition_markers={}
        partition_annotations={}
        door_markers={}
        door_annotations={}
        boundary=None
        envelope=None
        no_openings=False
        for entity in modelspace:
            layer=entity.dxf.layer.upper()
            if entity.dxf.get("invisible",0):
                raise InputError("Hidden DXF entities are unsupported in the Archi Envelope profile.")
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
                if m:=PROFILE.fullmatch(line):
                    if envelope is not None:
                        raise InputError("Declare exactly one Archi Envelope profile marker.")
                    envelope=int(m[1])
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
                elif m:=SPANNING_NOTE.fullmatch(line):
                    if spanning is not None:
                        raise InputError("Declare exactly one spanning partition.")
                    spanning=m[1].upper()
                elif m:=BRANCH_NOTE.fullmatch(line):
                    if branch is not None:
                        raise InputError("Declare exactly one branch partition.")
                    branch=m[1].upper(),m[2].upper()
                elif m:=PARTITION_NOTE.fullmatch(line):
                    mark=m[1].upper()
                    if mark in partition_annotations:
                        raise InputError(f"Duplicate or conflicting partition annotation: {mark}.")
                    partition_annotations[mark]=(_mm(m[2],factor),_mm(m[3],factor))
                elif m:=INTERIOR_DOOR_NOTE.fullmatch(line):
                    mark=m[1].upper()
                    if mark in door_annotations:
                        raise InputError(f"Duplicate or conflicting interior doorway annotation: {mark}.")
                    door_annotations[mark]=(m[2].upper(),_mm(m[3],factor))
                else:
                    raise InputError("Unsupported, duplicate, or ambiguous ARCHI_NOTES annotation.")
            elif m:=OPENING.fullmatch(layer):
                mark=m[1]
                if kind!="LINE" or mark in markers:
                    raise InputError(f"{layer} must contain exactly one straight LINE.")
                markers[mark]=entity
            elif m:=PARTITION.fullmatch(layer):
                mark=m[1]
                if kind!="LINE" or mark in partition_markers:
                    raise InputError(f"{layer} must contain exactly one straight centerline LINE, not presentation geometry.")
                partition_markers[mark]=entity
            elif m:=INTERIOR_OPENING.fullmatch(layer):
                mark=m[1]
                if kind!="LINE" or mark in door_markers:
                    raise InputError(f"{layer} must contain exactly one doorway LINE.")
                door_markers[mark]=entity
            else:
                raise InputError("Unsupported model-space layer or entity for the Archi Envelope profile; see the documented layer rules.")
    except InputError:
        raise
    except (DXFError, ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError):
        raise InputError("The ASCII DXF could not be parsed reliably as an Archi Envelope.") from None
    if envelope is None:
        raise InputError("Missing ARCHI ENVELOPE V1, V2, V3 or V4 declaration in ARCHI_NOTES.")
    if envelope==1 and any((partition_markers,partition_annotations,door_markers,door_annotations)):
        raise InputError("Envelope V1 cannot contain interior partition or doorway records.")
    if (envelope in (3,4))!=(spanning is not None) or (envelope==4)!=(branch is not None):
        raise InputError("Envelope V3 requires a SPANNING_PARTITION note; V4 additionally requires one hosted BRANCH_PARTITION note.")
    if envelope>=2:
        if any(getattr(entity,"xdata",None) or entity.has_extension_dict for entity in modelspace):
            raise InputError("Envelope V2–V4 does not use extended-data or extension-dictionary payloads.")
        for name in sorted({entity.dxf.layer for entity in modelspace}):
            if not doc.layers.has_entry(name):
                raise InputError("Every used Envelope V2–V4 layer must be explicitly registered in the drawing.")
            layer=doc.layers.get(name)
            if layer.is_off() or layer.is_frozen():
                raise InputError("Envelope V2–V4 does not support off or frozen layers containing drawing records.")
    if boundary is None:
        raise InputError("Missing exterior rectangle on ARCHI_OUTLINE.")
    if SHELL_FIELDS-notes.keys():
        raise InputError("Missing ARCHI_NOTES fields: "+", ".join(sorted(SHELL_FIELDS-notes.keys()))+".")
    if notes["FFL"]!=0:
        raise InputError(f"Envelope V{envelope} requires explicit FFL=0.")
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
    if envelope>=2:
        model["partitions"]=_partitions(partition_markers,partition_annotations,door_markers,door_annotations,factor,spanning=spanning,branch=branch)
    validate(model)
    warnings=[
        f"DXF coordinates and declared elevations normalized from {unit_name} to mm.",
        "Exterior southwest is WCS (0,0); finished floor and slab top are Z=0.",
        "Opening width and centerline come from the LINE endpoints; host, height, and sill are explicit notes.",
    ]
    if envelope>=2:
        warnings.append("Interior partitions and doorway gaps come from native LINE markers and matching explicit height/thickness/host notes.")
    if branch is not None:
        warnings.append("An explicit perpendicular branch meets the spanning divider and the exterior at exact faces; no room names or door leaves are inferred.")
    elif spanning is not None:
        warnings.append("One explicit spanning divider meets opposite inner exterior faces; no room names, wall joins or door leaves are inferred.")
    result=(model,warnings,f"Deterministic ASCII DXF Envelope V{envelope} import")
    if include_provenance:
        return (*result,{"profile":f"ARCHI ENVELOPE V{envelope}","source_length_unit":unit_name,"mm_per_source_unit":float(factor)})
    return result
