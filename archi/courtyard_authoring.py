"""Local measured Archi Courtyard Authoring V1 DXF. No presentation fallback."""
import base64
import binascii
from decimal import Decimal
import hashlib
import io
import re
import math

import ezdxf

from courtyard_ring import SIDES, make_graph, validate_graph
from courtyard_window import validate_windows
from dxf_import import UNITS, _open_geometry, _prescan
from intake import InputError

PROFILE="ARCHI COURTYARD AUTHORING V1"
PROFILE_OFFSET="ARCHI COURTYARD AUTHORING V2"
PROFILES=(PROFILE,PROFILE_OFFSET)
SOURCE="courtyard_dxf"
MAX_FILE=256*1024
MAX_BODY=370*1024
NOTES="ARCHI_NOTES"
OUTSIDE="ARCHI_ENVELOPE"
COURT="ARCHI_COURT"
WALK="ARCHI_WALK_OUTER"
_FIELDS={"FFL","WALL_HEIGHT","SLAB_THICKNESS","CANOPY_DEPTH","CANOPY_UNDERSIDE","DOOR_HEIGHT"}
_NUMBER=r"(?:\d{1,12}(?:\.\d{1,12})?|\.\d{1,12})"
_MARK=r"W[0-9]{1,4}"
_TOL=0.000001
WARNINGS=[
    "Measured DXF plan verified against the bounded centred four-room courtyard profile. Exterior is locked by default.",
    "Source southwest was converted to a local datum in millimetres. Height and finished-floor values were supplied as typed notes.",
    "No georeferencing, surveyed levels, frame/glazing, construction compliance or original DXF file is carried.",
]


def _source_mm(value,factor):
    mm=Decimal(str(value))*factor
    if not mm.is_finite() or abs(mm)>1_000_000_000:
        raise InputError("DXF source values must be finite and within the supported WCS datum limits.")
    return mm


def _rect(entity,factor):
    if (not entity.closed or len(entity)!=4 or entity.dxf.elevation!=0 or tuple(entity.dxf.extrusion)!=(0,0,1)
            or entity.dxf.const_width!=0 or entity.dxf.thickness!=0):
        raise InputError("Every measured plan shape must be a closed, axis-aligned four-vertex LWPOLYLINE in WCS XY.")
    result=[]
    for x,y,a,b,k in entity.get_points("xyseb"):
        if a!=0 or b!=0 or k!=0:
            raise InputError("Measured rectangles cannot use bulges or line widths.")
        result.append((_source_mm(x,factor),_source_mm(y,factor)))
    xs=sorted({a for a,b in result});ys=sorted({b for a,b in result})
    if (len(xs)!=2 or len(ys)!=2 or len(set(result))!=4
            or any((a==A)==(b==B) for (a,b),(A,B) in zip(result,result[1:]+result[:1]))):
        raise InputError("Measured plan rectangle is diagonal, retraced or degenerate.")
    return xs[0],ys[0],xs[1],ys[1]


def _local(row,origin):
    return [float(v-origin[i%2]) for i,v in enumerate(row)]


def _same(box,expected,label):
    if not all(abs(x-y)<=_TOL for x,y in zip(box,expected)):
        raise InputError(f"Measured {label} conflicts with the exact supported courtyard geometry.")


def _match(rect,host,axis):
    i=0 if axis=="x" else 1
    other=1-i
    return (abs(host[other]-rect[other])<=_TOL and abs(host[other+2]-rect[other+2])<=_TOL
            and host[i]-_TOL<=rect[i]<rect[i+2]<=host[i+2]+_TOL)


def _hints(notes,factor):
    fields={};rooms={};windows={};markers=[]
    def store(mapping,key,item):
        if key in mapping:
            raise InputError("Repeated measured DXF note or room/window mark.")
        mapping[key]=item
    for text in notes:
        if text in PROFILES:
            markers.append(text)
        elif m:=re.fullmatch(rf"([A-Z_]+)\s*=\s*({_NUMBER})",text):
            key,num=m.groups()
            if key not in _FIELDS:
                raise InputError("Unknown measured courtyard elevation note.")
            store(fields,key,float(_source_mm(num,factor)))
        elif m:=re.fullmatch(r"ROOM (NORTH|EAST|SOUTH|WEST)\s*=\s*([A-Za-z0-9 ]{1,32})",text):
            cardinal,name=m.groups()
            store(rooms,cardinal.lower(),name.strip())
        elif m:=re.fullmatch(rf"WINDOW ({_MARK}) SILL\s*=\s*({_NUMBER}) HEIGHT\s*=\s*({_NUMBER})",text):
            mark,s,h=m.groups()
            store(windows,mark,(float(_source_mm(s,factor)),float(_source_mm(h,factor))))
        else:
            raise InputError("Unknown DXF note in the measured courtyard authoring profile.")
    if len(markers)!=1 or set(fields)!=_FIELDS or fields["FFL"]!=0 or set(rooms)!=set(SIDES):
        raise InputError("Provide one authoring profile marker, exact FFL=0, all explicit height notes and four room names.")
    return markers[0],fields,rooms,windows


def _entities(data):
    if not 0<len(data)<=MAX_FILE:
        raise InputError("Supply one ASCII authoring DXF file up to 256 KiB.")
    try:
        text=data.decode("ascii")
        if any(ord(c)<32 and c not in "\r\n\t" for c in text):
            raise InputError("The authoring DXF must be ASCII text.")
        code,count=_prescan(text)
        tags=text.splitlines()
        external={"INSERT","IMAGE","IMAGEDEF","PDFUNDERLAY","DWFUNDERLAY","DGNUNDERLAY",
                  "PDFDEFINITION","DWFDEFINITION","DGNDEFINITION","OLEFRAME","OLE2FRAME","ACAD_PROXY_ENTITY","ACAD_PROXY_OBJECT"}
        if any(a.strip()=="0" and b.strip().upper() in external for a,b in zip(tags[::2],tags[1::2])):
            raise InputError("Authoring DXF cannot include external references or embedded objects.")
        doc=ezdxf.read(io.StringIO(text))
        layout=_open_geometry(doc)
        if doc.dxfversion<"AC1015" or doc.units!=code or len(layout)!=count or not 35<=count<=49:
            raise InputError("Use R2000-or-later ASCII modelspace with exactly the required measured courtyard entities.")
        unit,factor=UNITS[code]
        geometry={};notes=[]
        for e in layout:
            name=e.dxf.layer
            layer=doc.layers.get(name)
            if (e.dxf.invisible or layer.is_off() or layer.is_frozen()
                    or e.xdata is not None or e.appdata is not None or e.has_extension_dict):
                raise InputError("All authored entities must be visible and free of embedded data.")
            if e.dxftype()=="TEXT" and name==NOTES:
                if e.dxf.insert.z!=0 or tuple(e.dxf.extrusion)!=(0,0,1) or len(e.dxf.text)>100:
                    raise InputError("Authoring notes must be bounded plain text in WCS XY.")
                notes.append(e.dxf.text.strip())
            elif e.dxftype()=="LWPOLYLINE" and name not in geometry:
                geometry[name]=_rect(e,factor)
            else:
                raise InputError("Unexpected, duplicate or unsupported measured DXF entity.")
    except InputError:
        raise
    except (ValueError,KeyError,TypeError,AttributeError,ArithmeticError,IndexError,ezdxf.DXFError) as exc:
        raise InputError("The local measured DXF could not be validated.") from exc
    return unit,factor,geometry,notes,count


def read_authoring(encoded):
    if not isinstance(encoded,str) or len(encoded)>4*((MAX_FILE+2)//3):
        raise InputError("Supply a base64 ASCII authoring DXF file up to 256 KiB.")
    try:
        data=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error) as exc:
        raise InputError("Expected a base64 ASCII authoring DXF file.") from exc
    unit,factor,raw,notes,count=_entities(data)
    profile,fields,names,window_notes=_hints(notes,factor)
    if not {OUTSIDE,COURT,WALK,"ARCHI_ROOM_NORTH","ARCHI_PORTAL_ENTRY"}<=raw.keys():
        raise InputError("Missing measured outline, courtyard, walk, rooms or entrance geometry.")
    origin=raw[OUTSIDE][:2]
    shapes={key:_local(box,origin) for key,box in raw.items()}
    L,D=shapes[OUTSIDE][2:]
    a,b,A,B=shapes[COURT]
    x,y,X,Y=shapes[WALK]
    r=shapes["ARCHI_ROOM_NORTH"]
    thickness=r[0]
    walk=a-x
    entry_box=shapes["ARCHI_PORTAL_ENTRY"]
    boundaries={"north":(0,D-thickness,L,D),"east":(L-thickness,thickness,L,D-thickness),
                "south":(0,0,L,thickness),"west":(0,thickness,thickness,D-thickness)}
    face=lambda side: "x" if side in ("north","south") else "y"
    candidates=[side for side,host in boundaries.items() if _match(entry_box,host,face(side))]
    if len(candidates)!=1:
        raise InputError("Measured entry shall cross one identifiable exterior wall.")
    entry,=candidates
    i=0 if face(entry)=="x" else 1
    center=[(a+A)/2,(b+B)/2] if profile==PROFILE_OFFSET else None
    model=make_graph({"length":L,"depth":D,"court_length":A-a,"court_depth":B-b,"walk":walk,
                      "wall":thickness,"wall_height":fields["WALL_HEIGHT"],"slab":fields["SLAB_THICKNESS"],
                      "canopy_depth":fields["CANOPY_DEPTH"],"canopy_underside":fields["CANOPY_UNDERSIDE"],
                      "door_width":entry_box[i+2]-entry_box[i],"door_height":fields["DOOR_HEIGHT"]},names,entry,court_center=center)
    c,d,C,Dc=model["court"]["rect_mm"]
    expected={OUTSIDE:[0,0,L,D],COURT:[c,d,C,Dc],WALK:[c-walk,d-walk,C+walk,Dc+walk]}
    expected.update({"ARCHI_ROOM_"+room["id"].removeprefix("room_").upper():room["rect_mm"] for room in model["rooms"]})
    walls={row["id"]:row["rect_mm"] for row in model["walls"]}
    expected.update({"ARCHI_WALL_"+key.upper():bounds for key,bounds in walls.items()})
    for p in model["portals"]:
        a,b,A,B=walls[p["host"]]
        lo,hi=p["station_mm"]
        expected["ARCHI_"+p["id"].upper()]=[lo,b,hi,B] if p["axis"]=="x" else [a,lo,A,hi]
    wkeys={name.removeprefix("ARCHI_WINDOW_"):name for name in shapes
           if re.fullmatch(rf"ARCHI_WINDOW_{_MARK}",name)}
    if set(shapes)!=set(expected)|set(wkeys.values()) or set(window_notes)!=set(wkeys):
        raise InputError("Measured DXF has missing, extra or unmatched native plan entities or window notes.")
    for key,want in expected.items():
        _same(shapes[key],want,key)
    windows=[]
    for mark,key in sorted(wkeys.items()):
        rect=shapes[key]
        sides=[side for side in SIDES if _match(rect,walls["outside_"+side],face(side))]
        if len(sides)!=1:
            raise InputError(f"{mark} must span the full depth of one measured exterior host.")
        side,=sides
        axis=face(side); idx=0 if axis=="x" else 1
        lo,hi=rect[idx],rect[idx+2]
        sill,height=window_notes[mark]
        windows.append({"id":mark,"host":"outside_"+side,"axis":axis,"center_mm":(hi+lo)/2,
                        "width_mm":hi-lo,"sill_mm":sill,"height_mm":height})
    if windows:
        model=validate_graph({**model,"windows":validate_windows(model,windows)})
    provenance={"profile":profile,"source_unit":unit,"mm_per_source_unit":float(factor),
                "source_origin_mm":[float(v) for v in origin],"measured_entities":len(shapes)}
    return model,provenance,hashlib.sha256(data).hexdigest()


def import_warnings(model):
    if "court_center_mm" not in model["input"]:
        return list(WARNINGS)
    return ["Measured off-center DXF plan verified against the bounded asymmetric four-room profile. Exterior is locked by default.",
            *WARNINGS[1:]]


def validate_provenance(raw):
    keys={"profile","source_unit","mm_per_source_unit","source_origin_mm","measured_entities"}
    scales={unit:float(scale) for unit,scale in UNITS.values()}
    if (not isinstance(raw,dict) or raw.keys()!=keys or raw["profile"] not in PROFILES
            or not isinstance(raw["source_unit"],str) or raw["source_unit"] not in scales
            or type(raw["mm_per_source_unit"]) not in (int,float) or raw["mm_per_source_unit"]!=scales[raw["source_unit"]]
            or not isinstance(raw["source_origin_mm"],list) or len(raw["source_origin_mm"])!=2
            or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1_000_000_000 for v in raw["source_origin_mm"])
            or type(raw["measured_entities"]) is not int or not 24<=raw["measured_entities"]<=28):
        raise InputError("Invalid archived measured courtyard authoring provenance.")
    return raw
