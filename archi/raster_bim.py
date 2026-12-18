"""Bounded, measured top-down PNG review for one exact rectangular BIM graph."""
import base64
from binascii import Error as InvalidBase64
from collections import deque
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
import re
import struct

from intake import InputError
from model import validate, validate_sheet_window

PROFILE = "calibrated-raster-rectangular-bim-v1"
SOURCE = "raster"
PLANNER = "Measured top-down raster BIM"
LIMIT = 1024**2
MAX_BODY = (LIMIT+2)//3*4+8192
MEASURE = {"width_mm", "depth_mm", "wall_height_mm", "slab_thickness_mm", "doorway_height_mm"}
WARNINGS = (
    "Concept geometry from a clean top-down binary plan and independently supplied width and depth; perspective photos and unlabeled scale are not measured.",
    "Only the visible rectangular shell and one explicitly confirmed partition gap were used. Vertical dimensions are reviewed inputs or defaults, not read from the PNG. No windows, structure, rooms, or hidden geometry were inferred.",
    "Exterior starts locked. Native BIM marks refer to the reviewed geometry, not a survey or construction drawing.",
)


def deny(message):
    raise InputError(message)


def num(x, low, hi):
    return type(x) is int and low<=x<=hi


def _read_png(encoded,crop_px):
    if not isinstance(encoded,str) or not 0<len(encoded)<=(LIMIT+2)//3*4:
        deny("Select one PNG up to 1 MiB.")
    try:
        raw=base64.b64decode(encoded,validate=True)
    except (InvalidBase64,ValueError):
        deny("Select one valid PNG.")
    if not 45<=len(raw)<=LIMIT or raw[:8]!=b"\x89PNG\r\n\x1a\n":
        deny("Use a genuine bounded top-down PNG.")
    off=8
    chunks=[]
    for _ in range(256):
        if off+12>len(raw):break
        n=int.from_bytes(raw[off:off+4],"big")
        tag=raw[off+4:off+8]
        if off+n+12>len(raw) or tag not in (b"IHDR",b"IDAT",b"IEND"):
            deny("Use a simple lossless PNG without transparency, metadata or animation.")
        chunks.append(tag)
        off+=n+12
        if tag==b"IEND":break
    if (off!=len(raw) or not chunks or chunks[0]!=b"IHDR" or chunks[-1]!=b"IEND"
            or not chunks[1:-1] or set(chunks[1:-1])!={b"IDAT"}
            or raw[8:12]!=b"\0\0\0\x0d" or raw[-12:-8]!=b"\0\0\0\0"):
        deny("The PNG structure is incomplete or unsupported.")
    w,h,d,c,a,b,i=struct.unpack(">IIBBBBB",raw[16:29])
    if not 30<=w<=1200 or not 30<=h<=1200 or w*h>900000 or (d,c,a,b,i) not in ((1,0,0,0,0),(8,0,0,0,0),(8,2,0,0,0)):
        deny("Use a bounded unrotated 1-bit or 8-bit grayscale or 8-bit RGB PNG, without interlace.")
    if crop_px is not None:
        _crop_bounds(crop_px,w,h)
    try:
        from PIL import Image
        with Image.open(BytesIO(raw),formats=["PNG"]) as image:
            if image.size!=(w,h) or image.mode != {(1,0):"1",(8,0):"L",(8,2):"RGB"}[(d,c)]:
                raise ValueError
            image.verify()
        with Image.open(BytesIO(raw),formats=["PNG"]) as image:
            if crop_px is not None:
                image=image.crop(tuple(crop_px))
            p=(image.convert("L") if image.mode=="1" else image).tobytes()
            if image.mode=="RGB":
                red=p[::3]
                if red!=p[1::3] or red!=p[2::3]:
                    raise ValueError
                p=red
            if len(p)!=(w*h if crop_px is None else (crop_px[2]-crop_px[0])*(crop_px[3]-crop_px[1])) or set(p)!={0,255}:
                raise ValueError
    except (ImportError,ValueError,OSError,RuntimeError):
        deny("The supported profile uses only exact black wall pixels on a white background, without labels or antialiasing.")
    return raw,p,w,h


def parse_png(encoded):
    return _read_png(encoded,None)


def _rect(raw,w,h):
    return (isinstance(raw,list) and len(raw)==4 and all(type(v) is int for v in raw)
            and 0<=raw[0]<raw[2]<=w and 0<=raw[1]<raw[3]<=h)


def _crop_bounds(crop,w,h):
    if (not _rect(crop,w,h) or min(crop[2]-crop[0],crop[3]-crop[1])<30
            or crop==[0,0,w,h]):
        deny("Choose a smaller crop of at least 30 by 30 pixels inside the original image.")
    return crop[2]-crop[0],crop[3]-crop[1]


def _layout(raw):
    if not isinstance(raw,dict) or raw.keys()!={"width_px","height_px","outer_px","inner_px","traces_px"}:
        deny("Invalid saved raster evidence.")
    w,h=raw["width_px"],raw["height_px"]
    if not num(w,30,1200) or not num(h,30,1200) or w*h>900000:
        deny("Invalid measured raster size.")
    outer,inner,traces=(raw[k] for k in ("outer_px","inner_px","traces_px"))
    if not all(_rect(v,w,h) for v in (outer,inner)):
        deny("Invalid raster contour bounds.")
    x,y,X,Y=outer
    a,b,A,B=inner
    t=a-x
    if (not (2<=x<X<=w-2 and 2<=y<Y<=h-2) or t<2
            or (b-y,X-A,Y-B)!=(t,t,t)
            or not isinstance(traces,list) or len(traces)!=2
            or not all(_rect(v,w,h) and a<v[0]<v[2]<A and b<v[1]<v[3]<B for v in traces)):
        deny("The raster needs one complete uniform rectangular shell and two isolated interior traces.")
    left,right=traces
    if sorted(traces)!=traces:
        deny("Invalid raster evidence ordering.")
    horizontal=(left[1],left[3])==(right[1],right[3]) and left[2]<right[0]
    vertical=(left[0],left[2])==(right[0],right[2]) and left[3]<right[1]
    if horizontal==vertical:
        deny("The two interior traces must align on one axis and leave one distinct doorway gap.")
    return (x,y,X,Y),t,horizontal


def _inspect_pixels(p,w,h):
    rows=[p[i*w:(i+1)*w] for i in range(h)]
    top,bottom=-1,-1
    left,right=w,0
    for j,row in enumerate(rows):
        a=row.find(0)
        if a<0:continue
        if top<0:top=j
        bottom=j+1
        left=min(left,a)
        right=max(right,row.rfind(0)+1)
    if min(right-left,bottom-top)<12 or min(left,top,w-right,h-bottom)<2:
        deny("Leave white margins around one orthogonal shell. Cropped or sparse input cannot be measured.")
    width=right-left
    thickness=0
    for j in range(top,bottom):
        if rows[j][left:right].count(0)!=width:break
        thickness+=1
    if thickness<2 or min(right-left,bottom-top)<=2*thickness+4:
        deny("The raster needs a complete, uniform rectilinear exterior frame.")
    inner=[left+thickness,top+thickness,right-thickness,bottom-thickness]
    a,b,A,B=inner
    pending=bytearray(w*h)
    for j in range(top,bottom):
        row=rows[j]
        if j<b or j>=B:
            good=row[left:right].count(0)==width
        else:
            good=row[left:a].count(0)==thickness and row[A:right].count(0)==thickness
            if good:
                for x in range(a,A):
                    if row[x]==0:pending[j*w+x]=1
        if not good:
            deny("The outer wall frame is open, skewed, or not uniformly thick.")
    traces=[]
    for seed in range(a+w*b,A+w*B):
        if not pending[seed]:continue
        if len(traces)==2:
            deny("Extra marks or competing interior traces are ambiguous; supply a clean single-partition plan.")
        todo=deque((seed,))
        pending[seed]=0
        x0,x1,y0,y1=w,0,h,0
        count=0
        while todo:
            i=todo.popleft()
            y,x=divmod(i,w)
            count+=1
            x0,x1=min(x0,x),max(x1,x+1)
            y0,y1=min(y0,y),max(y1,y+1)
            for neighbor in (i-1,i+1,i-w,i+w):
                if pending[neighbor]:
                    pending[neighbor]=0
                    todo.append(neighbor)
        if count!=(x1-x0)*(y1-y0):
            deny("An interior trace is skewed, not filled, or has an ambiguous branch.")
        traces.append([x0,y0,x1,y1])
    layout={"width_px":w,"height_px":h,"outer_px":[left,top,right,bottom],
            "inner_px":inner,"traces_px":sorted(traces)}
    _layout(layout)
    return layout


def inspect(encoded):
    raw,p,w,h=parse_png(encoded)
    return _inspect_pixels(p,w,h),sha256(raw).hexdigest()


def inspect_crop(encoded,crop_px):
    if not isinstance(crop_px,list):
        deny("Choose an explicit crop rectangle in whole source-image pixels.")
    raw,p,w,h=_read_png(encoded,crop_px)
    region=crop_evidence(crop_px,w,h,p)
    cw,ch=crop_px[2]-crop_px[0],crop_px[3]-crop_px[1]
    return _inspect_pixels(p,cw,ch),sha256(raw).hexdigest(),region


def crop_evidence(crop,w,h,pixels):
    return {"crop_px":crop,"source_width_px":w,"source_height_px":h,
            "crop_pixels_sha256":sha256(pixels).hexdigest()}


def validate_crop_evidence(region,layout):
    if not isinstance(region,dict) or region.keys()!={"crop_px","source_width_px","source_height_px","crop_pixels_sha256"}:
        deny("Invalid saved raster crop evidence.")
    w,h=region["source_width_px"],region["source_height_px"]
    digest=region["crop_pixels_sha256"]
    if not num(w,30,1200) or not num(h,30,1200) or w*h>900000 or not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest):
        deny("Invalid saved raster crop dimensions or fingerprint.")
    cw,ch=_crop_bounds(region["crop_px"],w,h)
    if (cw,ch)!=(layout["width_px"],layout["height_px"]):
        deny("The saved crop does not match the reviewed pixel coordinates.")


def _graph(layout,m):
    (x,y,X,Y),t,horizontal=_layout(layout)
    if (not isinstance(m,dict) or set(m)!=MEASURE or not all(num(i,1,100000) for i in m.values())):
        deny("Enter independent outer width and depth plus wall, slab and doorway heights in whole millimetres.")
    L,D=m["width_mm"],m["depth_mm"]
    if L*(Y-y)!=D*(X-x):
        deny("The independent width and depth give different scales. Recheck dimensions or use an unskewed top-down plan.")
    scale=Fraction(L,X-x)
    def value(px):
        v=Fraction(px)*scale
        if v.denominator not in (1,2):
            deny("This scale cannot represent the visible geometry exactly to a half millimetre. Do not round the plan.")
        return int(v) if v.denominator==1 else float(v)
    local=sorted([(a-x,Y-B,A-x,Y-b) for a,b,A,B in layout["traces_px"]],
                 key=lambda box:box[0 if horizontal else 1])
    f,g=local
    axis="x" if horizontal else "y"
    q=0 if horizontal else 1
    r=1-q
    A,B,gL,gR=f[q],g[q+2],f[q+2],g[q]
    cross,line=f[r],f[r+2]
    part={"id":"P01","axis":axis,"start":value(A),"end":value(B),
          "centerline":value(Fraction(cross+line,2)),"thickness":value(line-cross),
          "height":m["wall_height_mm"],
          "doorway":{"id":"D01","center":value(Fraction(gL+gR,2)),"width":value(gR-gL),
                     "height":m["doorway_height_mm"]}}
    graph={"length":L,"depth":D,"thickness":value(t),"height":m["wall_height_mm"],
           "slab":m["slab_thickness_mm"],"openings":[],"partitions":[part]}
    validate(graph)
    validate_sheet_window(graph)
    return graph,{"numerator":scale.numerator,"denominator":scale.denominator}


def review(encoded,measurements,confirm,*,crop=None):
    if confirm is not True:
        deny("Confirm the highlighted gap is one hosted interior doorway before reviewing.")
    region=None
    if crop is None:
        layout,digest=inspect(encoded)
    else:
        layout,digest,region=inspect_crop(encoded,crop)
    graph,scale=_graph(layout,measurements)
    record={"profile":PROFILE,"layout":layout,"measurements":measurements,"scale":scale,
            "confirmed_hosted_doorway":True,
            "dimension_basis":{"plan":"user_confirmed_independent_dimensions","vertical":"reviewed_non_image_values"}}
    if region is not None:
        record["reviewed_crop"]=region
    return graph,record,digest


def provenance(record,model,*,initial=False):
    if (not isinstance(record,dict)
            or record.keys()-{"reviewed_crop"}!={"profile","layout","measurements","scale","confirmed_hosted_doorway","dimension_basis"}
            or record["profile"]!=PROFILE or record["confirmed_hosted_doorway"] is not True
            or record["dimension_basis"]!={"plan":"user_confirmed_independent_dimensions","vertical":"reviewed_non_image_values"}):
        deny("Invalid saved raster BIM provenance.")
    expected,scale=_graph(record["layout"],record["measurements"])
    if "reviewed_crop" in record:
        validate_crop_evidence(record["reviewed_crop"],record["layout"])
    if (not isinstance(record["scale"],dict) or any(type(v) is not int for v in record["scale"].values()) or
            record["scale"]!=scale or any(model.get(k)!=expected[k] for k in ("length","depth","thickness","height","slab"))):
        deny("The calibrated raster evidence and saved shell do not agree.")
    if initial and model!=expected:
        deny("The initial BIM does not match the reviewed raster and doorway.")
    return record
