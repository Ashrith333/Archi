"""Bounded in-memory ASCII DXF linework inspection; no CAD import or object loading."""
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
import math
import re

from intake import InputError

MAX_BYTES=1024**2
MAX_TAGS=25_000
MAX_ENTITIES=250
MAX_POINTS=3_000
MAX_MM=1_000_000
VERSIONS={"AC1024":"R2010","AC1027":"R2013","AC1032":"R2018"}
UNITS={1:("in",Decimal("25.4")),2:("ft",Decimal("304.8")),4:("mm",Decimal(1)),
       5:("cm",Decimal(10)),6:("m",Decimal(1000))}
SECTIONS={"HEADER","CLASSES","TABLES","BLOCKS","ENTITIES","OBJECTS"}
EXTERNAL={"IMAGE","IMAGEDEF","IMAGEDEF_REACTOR","PDFUNDERLAY","PDFDEFINITION","DGNUNDERLAY",
          "DGNDEFINITION","DWFUNDERLAY","DWFDEFINITION","OLE2FRAME","OLEFRAME","POINTCLOUD",
          "POINTCLOUDDEF","UNDERLAY","UNDERLAYDEFINITION","ACAD_PROXY_ENTITY","ACAD_PROXY_OBJECT"}
FORMATS={"LINE","LWPOLYLINE","CIRCLE","ARC"}
_NAME=re.compile(r"[A-Za-z0-9_.$ -]{1,64}")
_NUM=re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?")
_HEX=re.compile(r"[A-Fa-f0-9]{1,16}")
COMMON={5,6,8,48,60,62,67,100,210,220,230,284,330,347,370,390,410,420,430,440}


def _sections(data):
    if not isinstance(data,bytes) or not 0<len(data)<=MAX_BYTES:
        raise InputError("Inspect one ASCII DXF no larger than 1 MiB.")
    try:
        text=data.decode("ascii")
    except UnicodeDecodeError:
        raise InputError("Only ASCII-encoded DXF is supported for drawing inspection.") from None
    if any(ord(c)<32 and c not in "\r\n\t" or ord(c)==127 for c in text):
        raise InputError("Binary DXF and control characters are unsupported.")
    lines=text.rstrip("\r\n\t ").splitlines()
    if not lines or len(lines)%2 or len(lines)//2>MAX_TAGS or any(len(line)>4096 for line in lines):
        raise InputError("Malformed or oversized ASCII DXF tag stream.")
    tags=[]
    for a,b in zip(lines[::2],lines[1::2]):
        raw=a.strip()
        if not re.fullmatch(r"[0-9]{1,4}",raw) or int(raw)>1071:
            raise InputError("Invalid ASCII DXF group code.")
        key,value=int(raw),b.strip()
        if key==0 and value.upper() in EXTERNAL:
            raise InputError("External, linked or proxy drawing records are not supported.")
        if key!=999:  # DXF comments are not geometry or executable content.
            tags.append((key,value))
    result={}
    i=0
    while i<len(tags)-1:
        if tags[i]!=(0,"SECTION") or tags[i+1][0]!=2:
            raise InputError("Invalid ASCII DXF section structure.")
        section=tags[i+1][1]
        if section not in SECTIONS or section in result:
            raise InputError("Duplicate or unsupported ASCII DXF section.")
        j=i+2
        while j<len(tags) and tags[j]!=(0,"ENDSEC"):
            if tags[j] in ((0,"SECTION"),(0,"EOF")):
                raise InputError("Invalid nested or truncated ASCII DXF section.")
            j+=1
        if j==len(tags):
            raise InputError("Invalid ASCII DXF section terminator.")
        result[section]=tags[i+2:j]
        i=j+1
    if i!=len(tags)-1 or not tags or tags[-1]!=(0,"EOF") or not {"HEADER","TABLES","ENTITIES"}<=result.keys():
        raise InputError("Drawing inspection requires HEADER, TABLES, ENTITIES and final EOF.")
    return result


def _records(tags):
    i=0
    while i<len(tags):
        kind=tags[i][1]
        if tags[i][0]!=0:
            raise InputError("Invalid DXF record structure.")
        j=i+1
        while j<len(tags) and tags[j][0]!=0:
            j+=1
        yield kind,tags[i+1:j]
        i=j


def _one(tags,code,default=None):
    seq=[value for group,value in tags if group==code]
    if not seq and default is not None:
        return default
    if len(seq)!=1:
        raise InputError("A required DXF field is missing or repeated.")
    return seq[0]


def _int(raw):
    if not re.fullmatch(r"[+-]?[0-9]{1,7}",raw):
        raise InputError("A DXF integer field is invalid.")
    return int(raw)


def _decimal(raw):
    if len(raw)>40 or not _NUM.fullmatch(raw):
        raise InputError("DXF geometry requires finite decimal coordinates.")
    return Decimal(raw)


def _mm(raw,factor):
    n=float(_decimal(raw)*factor)
    if not math.isfinite(n) or abs(n)>MAX_MM:
        raise InputError("DXF coordinates exceed the inspection range.")
    return n


def _required_header(tags,variable,expected_group):
    rows=[i for i,tag in enumerate(tags) if tag==(9,variable)]
    if len(rows)!=1 or rows[0]+1>=len(tags) or tags[rows[0]+1][0]!=expected_group:
        raise InputError(f"Drawing inspection requires exactly one explicit {variable}.")
    return tags[rows[0]+1][1]


def _tables(tags):
    table=None
    seen=set()
    layers={}
    blocks={}
    handles=set()
    for kind,rows in _records(tags):
        if kind=="TABLE":
            if table is not None:
                raise InputError("DXF symbol tables cannot be nested.")
            table=_one(rows,2)
            if table in seen:
                raise InputError("Duplicate DXF symbol table.")
            seen.add(table)
        elif kind=="ENDTAB":
            if table is None or rows:
                raise InputError("Invalid DXF symbol table terminator.")
            table=None
        elif kind!=table:
            raise InputError("DXF symbol record does not match its table.")
        elif table=="LAYER":
            name=_one(rows,2)
            flags=_int(_one(rows,70))
            col=_int(_one(rows,62,"7"))
            if not _NAME.fullmatch(name) or name.casefold() in layers or flags<0 or flags&~71 or not 1<=abs(col)<=255:
                raise InputError("Unsupported, external, or duplicate DXF layer declaration.")
            layers[name.casefold()]={"name":name,"source_off":col<0,"source_frozen":bool(flags&1)}
            if len(layers)>96:
                raise InputError("Drawing inspection supports at most 96 declared layers.")
        elif table=="BLOCK_RECORD":
            name=_one(rows,2).casefold()
            ref=_one(rows,5).upper()
            if name in blocks or ref in handles or not _HEX.fullmatch(ref):
                raise InputError("Ambiguous DXF model-space ownership.")
            blocks[name]=ref
            handles.add(ref)
    if table is not None or "*model_space" not in blocks or not layers:
        raise InputError("DXF inspection requires explicit layers and model-space ownership.")
    return layers,blocks


def _empty_space_blocks(tags,records):
    current=None
    seen=set()
    for kind,rows in _records(tags):
        if kind=="BLOCK" and current is None:
            name=_one(rows,2).casefold()
            if (_one(rows,3,name).casefold()!=name or name in seen or name not in records
                    or not re.fullmatch(r"\*(?:model_space|paper_space[0-9]*)",name)
                    or _int(_one(rows,70,"0"))!=0 or _one(rows,1,"")
                    or _one(rows,330).upper()!=records[name]):
                raise InputError("Custom blocks, external references and xrefs are not supported.")
            if any(_decimal(_one(rows,c,"0"))!=0 for c in (10,20,30)):
                raise InputError("Shifted space definitions are unsupported.")
            current=name
            seen.add(name)
        elif kind=="ENDBLK" and current is not None and _one(rows,330).upper()==records[current]:
            current=None
        else:
            raise InputError("Drawing inspection does not expand blocks or paper-space content.")
    if tags and (current is not None or seen!=records.keys()):
        raise InputError("Invalid or incomplete DXF space declarations.")
    if not tags and set(records)-{"*model_space"}:
        raise InputError("Unresolved DXF block or paper-space records.")


def _plane(tags,expected):
    return all(_decimal(_one(tags,c,str(default)))==default for c,default in expected)


def _polyline(tags,factor):
    n=_int(_one(tags,90))
    flags=_int(_one(tags,70,"0"))
    if not 2<=n<=512 or flags not in (0,1) or (flags==1 and n<3):
        raise InputError("Invalid or unsupported DXF polyline topology.")
    if not _plane(tags,((38,0),(39,0),(43,0))):
        raise InputError("Inspect zero-elevation, zero-width DXF polylines only.")
    points=[]
    optional=set()
    for group,value in tags:
        if group==10:
            if points and len(points[-1])!=2:
                raise InputError("Incomplete DXF polyline vertex.")
            points.append([_mm(value,factor)])
            optional.clear()
        elif group==20:
            if not points or len(points[-1])!=1:
                raise InputError("Invalid DXF polyline ordinate.")
            points[-1].append(_mm(value,factor))
        elif group in (40,41,42,91):
            if not points or len(points[-1])!=2 or group in optional or (group!=91 and _decimal(value)!=0):
                raise InputError("Bulges, vertex widths or malformed DXF polylines are unsupported.")
            if group==91:
                _int(value)
            optional.add(group)
    if len(points)!=n or any(len(p)!=2 for p in points):
        raise InputError("DXF polyline vertex count is inconsistent.")
    neighbors=zip(points,points[1:]+([points[0]] if flags else []))
    if any(a==b for a,b in neighbors):
        raise InputError("Zero-length DXF polyline segments are unsupported.")
    return {"points":points,"closed":bool(flags)},points


def _geometry(kind,tags,factor):
    fields={"LINE":{10,20,30,11,21,31,39},"LWPOLYLINE":{10,20,38,39,40,41,42,43,70,90,91},
            "CIRCLE":{10,20,30,39,40},"ARC":{10,20,30,39,40,50,51}}[kind]
    subclass={"LINE":["AcDbLine"],"LWPOLYLINE":["AcDbPolyline"],
              "CIRCLE":["AcDbCircle"],"ARC":["AcDbCircle","AcDbArc"]}[kind]
    if [value for group,value in tags if group==100]!=["AcDbEntity",*subclass]:
        raise InputError("DXF entity subclass does not match its declared geometry.")
    if any(code not in COMMON|fields for code,_ in tags):
        raise InputError(f"Unsupported {kind} entity attribute.")
    if not _plane(tags,((210,0),(220,0),(230,1),(30,0),(31,0),(39,0))):
        raise InputError("Inspect only XY drawing geometry at Z=0 with standard extrusion.")
    if kind=="LWPOLYLINE":
        return _polyline(tags,factor)
    x,y=(_mm(_one(tags,c),factor) for c in (10,20))
    if kind=="LINE":
        end=[_mm(_one(tags,c),factor) for c in (11,21)]
        if [x,y]==end:
            raise InputError("Zero-length DXF lines are unsupported.")
        return {"points":[[x,y],end],"closed":False},[[x,y],end]
    radius=_mm(_one(tags,40),factor)
    if radius<=0:
        raise InputError("A DXF curve needs a positive radius.")
    geom={"center_mm":[x,y],"radius_mm":radius}
    if kind=="CIRCLE":
        return geom,[[x-radius,y-radius],[x+radius,y+radius]]
    a,b=(float(_decimal(_one(tags,c))) for c in (50,51))
    if not (0<=a<360 and 0<=b<360) or a==b:
        raise InputError("DXF arc angles must be distinct and in [0, 360) degrees.")
    sweep=(b-a)%360
    geom.update(start_deg=a,sweep_deg=sweep)
    ext=[[x+radius*math.cos(math.radians(f)),y+radius*math.sin(math.radians(f))] for f in (a,b)]
    ext.extend(p for angle,p in ((0,[x+radius,y]),(90,[x,y+radius]),(180,[x-radius,y]),(270,[x,y-radius]))
               if (angle-a)%360<sweep)
    return geom,ext


def _bounds(points):
    xs,ys=zip(*points)
    vals=[min(xs),min(ys),max(xs),max(ys)]
    if any(abs(n)>MAX_MM for n in vals):
        raise InputError("DXF bounds exceed the inspection range.")
    return vals


def _rect_candidate(tags,geometry,factor):
    """Recognize only an exact four-edge rectangle, converted without rounding."""
    if not geometry["closed"] or len(geometry["points"])!=4:
        return None
    with localcontext() as context:
        # _decimal bounds lexemes to 40 characters. Do not round a value
        # like 5.000…0001 drawing units into an integer millimetre.
        context.prec=96
        xs=[_decimal(v)*factor for c,v in tags if c==10]
        ys=[_decimal(v)*factor for c,v in tags if c==20]
    if any(n!=n.to_integral_value() or abs(n)>MAX_MM for n in (*xs,*ys)):
        return None
    points=[(int(x),int(y)) for x,y in zip(xs,ys)]
    lo,hi=min(xs),max(xs)
    low,high=min(ys),max(ys)
    wanted={(int(x),int(y)) for x in (lo,hi) for y in (low,high)}
    if len(wanted)!=4 or set(points)!=wanted:
        return None
    if any((a==c)==(b==d) for (a,b),(c,d) in zip(points,points[1:]+points[:1])):
        return None
    return [int(lo),int(low),int(hi),int(high)]


def inspect(data):
    sections=_sections(data)
    version=_required_header(sections["HEADER"],"$ACADVER",1)
    code=_int(_required_header(sections["HEADER"],"$INSUNITS",70))
    if version not in VERSIONS:
        raise InputError("Drawing inspection supports ASCII DXF R2010, R2013 and R2018 only.")
    if code not in UNITS:
        raise InputError("Supply explicit millimetres, centimetres, metres, inches or feet in $INSUNITS; units are not inferred.")
    unit,factor=UNITS[code]
    layers,blocks=_tables(sections["TABLES"])
    _empty_space_blocks(sections.get("BLOCKS",[]),blocks)
    owner=blocks["*model_space"]
    all_points=[]
    layer_points=defaultdict(list)
    layer_types=defaultdict(Counter)
    primitives=[]
    contours=[]
    seen_handles=set()
    for kind,tags in _records(sections["ENTITIES"]):
        if kind not in FORMATS:
            raise InputError("Inspect LINE, straight LWPOLYLINE, CIRCLE or ARC only; no blocks, labels or dimensions.")
        if (len(primitives)>=MAX_ENTITIES or _int(_one(tags,67,"0"))!=0 or _int(_one(tags,60,"0"))!=0
                or _one(tags,410,"Model").casefold()!="model" or _one(tags,330).upper()!=owner):
            raise InputError("Inspection is limited to 250 visible model-space linework entities; no paper-space content.")
        handle=_one(tags,5).upper()
        layer=_one(tags,8).casefold()
        if not _HEX.fullmatch(handle) or handle in seen_handles or layer not in layers:
            raise InputError("A DXF entity has an undeclared layer or invalid/duplicate handle.")
        seen_handles.add(handle)
        geometry,points=_geometry(kind,tags,factor)
        if len(all_points)+len(points)>MAX_POINTS:
            raise InputError("This drawing exceeds the 3,000 inspection point budget.")
        all_points.extend(points)
        layer_points[layer].extend(points)
        layer_types[layer][kind]+=1
        primitives.append({"kind":kind,"layer":layers[layer]["name"],**geometry})
        if kind=="LWPOLYLINE" and (bounds:=_rect_candidate(tags,geometry,factor)) is not None:
            contours.append({"index":len(primitives),"layer":layers[layer]["name"],"bounds_mm":bounds})
    if not primitives:
        raise InputError("No supported model-space linework was found.")
    summary=[{**layers[k],"counts":dict(sorted(layer_types[k].items())),"bounds_mm":_bounds(layer_points[k])}
             for k in sorted(layer_types)]
    return {"kind":"dxf_linework_evidence","committed":False,"version":VERSIONS[version],
            "original_units":unit,"insunits_code":code,"bounds_mm":_bounds(all_points),
            "entity_count":len(primitives),"layers":summary,"primitives":primitives,"whole_mm_rectangles":contours}
