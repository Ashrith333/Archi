from collections import deque
from io import BytesIO
from PIL import Image
from hashlib import sha256
from raster_bim import (_read_png, deny, _graph, _layout, crop_evidence,
                        validate_crop_evidence)
from intake import InputError
from model import validate, validate_sheet_window

def _inspect_four(encoded,crop):
    raw,p,w,h=_read_png(encoded,crop)
    region=None if crop is None else crop_evidence(crop,w,h,p)
    # Keep this profile binary even if the single-partition decoder later
    # learns how to normalize subtly shaded source pixels.
    with Image.open(BytesIO(raw),formats=["PNG"]) as source:
        if crop is not None:
            source=source.crop(tuple(crop))
        colors=source.getcolors(maxcolors=2)
        binary={0,255} if source.mode in ("1","L") else {(0,0,0),(255,255,255)}
        if colors is None or {color for _,color in colors}!=binary:
            deny("Two-partition review requires an exact black-and-white PNG.")

    if crop is not None:
        w,h=crop[2]-crop[0],crop[3]-crop[1]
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
        if len(traces)==4:
            deny("Extra marks or competing interior traces are ambiguous.")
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
    if len(traces)!=4:
        deny("Expected exactly four unconnected wall traces.")
    return layout,sha256(raw).hexdigest(),region



def layout_pairs(layout):
    traces=layout["traces_px"]
    acceptable=[]
    for a,b in [((0,1),(2,3)),((0,2),(1,3)),((0,3),(1,2))]:
        pair=[{**layout,"traces_px":[traces[k] for k in option]} for option in (a,b)]
        try:
            desc=[_layout(e) for e in pair]
        except InputError:
            continue
        gaps=[]
        for one,(_,_,h) in zip(pair,desc):
            p,q=one["traces_px"]
            gaps.append([p[2],p[1],q[0],p[3]] if h else [p[0],p[3],p[2],q[1]])
        acceptable.append((pair,gaps))
    if len(acceptable)!=1:
        deny("The four traces do not define exactly two unambiguous hosted gaps.")
    pair,gaps=acceptable[0]
    return pair,gaps

PLANNER="Measured two-partition raster BIM"
PROFILE="calibrated-raster-rectangular-perpendicular-pair-v1"
PARALLEL_PROFILE="calibrated-raster-rectangular-parallel-pair-v1"
PROFILES=(PROFILE,PARALLEL_PROFILE)


def pair_profile(model):
    a,b=model["partitions"]
    return PARALLEL_PROFILE if a["axis"]==b["axis"] else PROFILE


WARNINGS=(
    "Concept geometry from a clean top-down binary image and independent width/depth; no elevation is measured from pixels.",
    "Only one rectangle and two nonmeeting axis-aligned partitions with separately confirmed doorway gaps are modeled.",
    "Heights are reviewed assumptions, not measured or suitable for construction without verification.",
)
BASIS={"plan":"user_confirmed_independent_dimensions","vertical":"reviewed_non_image_values"}

def inspect_four(encoded):
    layout,digest,_=_inspect_four(encoded,None)
    return layout,digest


def inspect(encoded):
    layout,digest=inspect_four(encoded)
    _,gaps=layout_pairs(layout)
    return layout,gaps,digest

def inspect_crop(encoded,crop):
    if not isinstance(crop,list):
        deny("Choose an explicit crop rectangle in whole source-image pixels.")
    layout,digest,region=_inspect_four(encoded,crop)
    _,gaps=layout_pairs(layout)
    return layout,gaps,digest,region


def graph(layout,m,confirmed):
    pair,gaps=layout_pairs(layout)
    if (not isinstance(confirmed,list) or len(confirmed)!=2
        or any(not isinstance(r,list) or len(r)!=4 or any(type(v) is not int for v in r) for r in confirmed)
        or confirmed!=gaps):
        deny("Confirm the exact location of both observed gaps before review.")
    left,ls=_graph(pair[0],m);right,rs=_graph(pair[1],m)
    assert ls==rs
    second=right["partitions"][0]
    second["id"]="P02";second["doorway"]["id"]="D02"
    left["partitions"].append(second)
    validate(left); validate_sheet_window(left)
    return left,ls

def review(encoded,m,confirmed,*,crop=None):
    region=None
    if crop is None:
        layout,gaps,digest=inspect(encoded)
    else:
        layout,gaps,digest,region=inspect_crop(encoded,crop)
    model,scale=graph(layout,m,confirmed)
    evidence={"profile":pair_profile(model),"layout":layout,"measurements":m,"scale":scale,
              "confirmed_gaps_px":gaps,"dimension_basis":dict(BASIS)}
    if region is not None:
        evidence["reviewed_crop"]=region
    return model,evidence,digest

def provenance(value,model,*,initial=False):
    if (not isinstance(value,dict)
        or value.keys()-{"reviewed_crop"}!={"profile","layout","measurements","scale","confirmed_gaps_px","dimension_basis"}
        or value["profile"] not in PROFILES or value["dimension_basis"]!=BASIS):
        deny("Invalid saved two-partition raster evidence.")
    layout=value["layout"]
    if (not isinstance(layout,dict) or layout.keys()!={"width_px","height_px","outer_px","inner_px","traces_px"}
        or not isinstance(layout["traces_px"],list) or len(layout["traces_px"])!=4):
        deny("Invalid saved four-trace raster layout.")
    expected,scale=graph(layout,value["measurements"],value["confirmed_gaps_px"])
    if value["profile"]!=pair_profile(expected):
        deny("Saved raster orientation does not match its reviewed profile.")
    if "reviewed_crop" in value:
        validate_crop_evidence(value["reviewed_crop"],layout)
    if (not isinstance(value["scale"],dict) or any(type(v) is not int for v in value["scale"].values())
        or scale!=value["scale"] or any(expected[k]!=model.get(k) for k in ("length","depth","thickness","height","slab"))
        or (initial and expected!=model)):
        deny("The two-partition project does not match the calibrated original image evidence.")
    return value
