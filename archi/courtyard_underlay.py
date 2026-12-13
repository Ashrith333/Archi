"""Strict local ASCII DXF control-outline reference, not an authoring import."""
import base64
import binascii
from decimal import Decimal
import hashlib
import io
import re

import ezdxf

from dxf_import import UNITS, _open_geometry, _prescan
from intake import InputError

PROFILE="courtyard-control-outline-v1"
LAYER="ARCHI_CONTROL_OUTLINE"
MAX_FILE=256*1024
MAX_BODY=370*1024
SCALE=1_000_000  # integer grid in millionths of one millimetre
MAX_WORLD=1_000_000_000
WARNINGS=[
    "One DXF control outline only. It does not change solids, drawings or native CAD exports and is not a verified survey.",
    "The supplied datum transform is applied as entered. No automatic alignment or legal boundary is inferred.",
]


def _micro(value,factor=1):
    try:
        d=Decimal(str(value))*factor
        if not d.is_finite() or abs(d)>MAX_WORLD:
            raise ValueError
        n=d*SCALE
        if n!=n.to_integral_value():
            raise ValueError
        return int(n)
    except (ArithmeticError,ValueError,TypeError) as exc:
        raise InputError("Coordinate is outside the bounded one-millionth-mm precision profile.") from exc


def _point(row):
    if (not isinstance(row,list) or len(row)!=2
            or any(type(v) not in (int,float) for v in row)):
        raise InputError("Supply a finite pair of X/Y coordinates in millimetres.")
    return tuple(_micro(v) for v in row)


def _float(point):
    return [float(n/SCALE) for n in point]


def normalize_transform(raw):
    if (not isinstance(raw,dict) or raw.keys()!={"rotation_deg","translation_mm"}
            or type(raw["rotation_deg"]) is not int or raw["rotation_deg"] not in (0,90,180,270)):
        raise InputError("Provide an explicit 0°, 90°, 180° or 270° datum rotation and XY translation in mm.")
    return {"rotation_deg":raw["rotation_deg"],"translation_mm":_float(_point(raw["translation_mm"]))}


def _orient(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def _on(a,b,p):
    return _orient(a,b,p)==0 and all(min(a[k],b[k])<=p[k]<=max(a[k],b[k]) for k in (0,1))


def _cross(a,b,c,d,proper=False):
    o,p,q,r=_orient(a,b,c),_orient(a,b,d),_orient(c,d,a),_orient(c,d,b)
    if o*p<0 and q*r<0:
        return True
    return not proper and (_on(a,b,c) or _on(a,b,d) or _on(c,d,a) or _on(c,d,b))


def _edges(poly):
    return list(zip(poly,poly[1:]+poly[:1]))


def _inside(p,poly):
    count=0
    for a,b in _edges(poly):
        if _on(a,b,p):
            return False
        if a[1]>b[1]:
            a,b=b,a
        if a[1]<=p[1]<b[1] and _orient(a,b,p)>0:
            count+=1
    return bool(count%2)


def _polygon(points,model):
    n=len(points)
    if not 4<=n<=32 or len(set(points))!=n:
        raise InputError("Use 4–32 distinct DXF vertices without a duplicate closure point.")
    edges=_edges(points)
    for i,(a,b) in enumerate(edges):
        prev=points[(i-1)%n]
        if _orient(prev,a,b)==0 and (_on(prev,a,b) or _on(a,b,prev)):
            raise InputError("Control outline contains retraced segments.")
        for j in range(i+2,n):
            if (i,j)!=(0,n-1) and _cross(a,b,*edges[j]):
                raise InputError("Control outline crosses or touches itself.")
    if abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in edges))<2*10_000*SCALE*SCALE:
        raise InputError("Control outline is degenerate or smaller than the supported minimum area.")
    x,y=min(p[0] for p in points),min(p[1] for p in points)
    X,Y=max(p[0] for p in points),max(p[1] for p in points)
    dims=model["input"]["dimensions_mm"]
    L,D=_micro(dims["length"]),_micro(dims["depth"])
    # The overlay cannot stretch the local plan viewport or hide a bad datum:
    # contain it in a bounded pad, and require real overlap, not just a bbox hit.
    pad=max(L,D)
    if x<-pad or y<-pad or X>L+pad or Y>D+pad:
        raise InputError("Transformed outline is too far from the project plan. Check the explicit datum.")
    rect=[(0,0),(L,0),(L,D),(0,D)]
    if not (any(0<a<L and 0<b<D for a,b in points)
            or any(_inside(p,points) for p in (*rect,(L//2,D//2)))
            or any(_cross(a,b,c,d,proper=True) for a,b in edges for c,d in _edges(rect))):
        raise InputError("Transformed outline does not overlap the project plan area. Check the explicit datum.")
    return _float((x,y,X,Y))


def validate_record(record,model):
    fields={"profile","source_unit","mm_per_source_unit","source_sha256","transform","points_mm","bounds_mm"}
    if (not isinstance(record,dict) or record.keys()!=fields or record["profile"]!=PROFILE
            or not isinstance(record["source_sha256"],str) or not re.fullmatch(r"[0-9a-f]{64}",record["source_sha256"])):
        raise InputError("Invalid stored control outline evidence.")
    unit_scales={key:float(scale) for key,scale in UNITS.values()}
    unit=record["source_unit"]
    if (not isinstance(unit,str) or unit not in unit_scales
            or type(record["mm_per_source_unit"]) not in (int,float)
            or record["mm_per_source_unit"]!=unit_scales[unit]):
        raise InputError("Invalid declared control outline unit.")
    raw=record["points_mm"]
    if not isinstance(raw,list) or not 4<=len(raw)<=32:
        raise InputError("Invalid control outline point list.")
    points=[_point(row) for row in raw]
    bounds=_polygon(points,model)
    if (not isinstance(record["bounds_mm"],list) or any(type(n) not in (int,float) for n in record["bounds_mm"])
            or record["bounds_mm"]!=bounds):
        raise InputError("Stored control outline bounds disagree with the points.")
    transform=normalize_transform(record["transform"])
    return {**record,"transform":transform,"points_mm":[_float(p) for p in points],"bounds_mm":bounds}


def read_reference(encoded, transform, model):
    if not isinstance(encoded,str) or len(encoded)>4*((MAX_FILE+2)//3):
        raise InputError("Supply one base64 ASCII DXF file, up to 256 KiB.")
    try:
        data=base64.b64decode(encoded,validate=True)
        text=data.decode("ascii")
    except (ValueError,binascii.Error) as exc:
        raise InputError("Supply one base64 ASCII DXF file.") from exc
    if not 0<len(data)<=MAX_FILE or any(ord(c)<32 and c not in "\r\n\t" for c in text):
        raise InputError("Supply one ASCII DXF file up to 256 KiB.")
    code,count=_prescan(text)
    if count!=1:
        raise InputError("Control DXF requires exactly one modelspace outline.")
    tags=text.splitlines()
    if any(c.strip()=="0" and v.strip().upper() in {
            "INSERT","IMAGE","IMAGEDEF","PDFUNDERLAY","DWFUNDERLAY","DGNUNDERLAY",
            "PDFDEFINITION","DWFDEFINITION","DGNDEFINITION","OLEFRAME","OLE2FRAME",
            "ACAD_PROXY_ENTITY","ACAD_PROXY_OBJECT","ACAD_TABLE"} for c,v in zip(tags[::2],tags[1::2])):
        raise InputError("Control references cannot contain external resources, inserts or embedded objects.")
    try:
        doc=ezdxf.read(io.StringIO(text))
        ms=_open_geometry(doc)
        if doc.dxfversion<"AC1015" or doc.units!=code or len(ms)!=1:
            raise InputError("Use explicit units and one R2000-or-later modelspace outline.")
        shape=next(iter(ms))
        if (shape.dxftype()!="LWPOLYLINE" or shape.dxf.layer!=LAYER
                or not shape.closed or not 4<=len(shape)<=32 or shape.dxf.invisible
                or shape.dxf.elevation!=0 or tuple(shape.dxf.extrusion)!=(0,0,1)
                or shape.dxf.const_width!=0 or shape.dxf.thickness!=0):
            raise InputError("Use one visible closed zero-width ARCHI_CONTROL_OUTLINE polyline in WCS XY at Z=0.")
        active=doc.layers.get(LAYER)
        if active.is_off() or active.is_frozen() or shape.xdata is not None or shape.appdata is not None or shape.has_extension_dict:
            raise InputError("Control outline must be visible, active and free of embedded CAD reference data.")
        unit,factor=UNITS[code]
        t=normalize_transform(transform)
        dx,dy=_point(t["translation_mm"])
        r=t["rotation_deg"]
        points=[]
        for x,y,a,b,bulge in shape.get_points("xyseb"):
            if a!=0 or b!=0 or bulge!=0:
                raise InputError("Control outline supports straight zero-width segments only.")
            u,v=_micro(x,factor),_micro(y,factor)
            px,py={0:(u,v),90:(-v,u),180:(-u,-v),270:(v,-u)}[r]
            points.append((px+dx,py+dy))
    except InputError:
        raise
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,ezdxf.DXFError) as exc:
        raise InputError("The marked DXF control outline could not be validated.") from exc
    bounds=_polygon(points,model)
    return {"profile":PROFILE,"source_unit":unit,"mm_per_source_unit":float(factor),
            "source_sha256":hashlib.sha256(data).hexdigest(),"transform":t,
            "points_mm":[_float(p) for p in points],"bounds_mm":bounds}
