"""Signed-review ingredients for two explicit untagged DXF shell contours."""
import base64
from binascii import Error as Base64Error
from collections import Counter
from hashlib import sha256

from dxf_inspection import MAX_BYTES, MAX_ENTITIES, MAX_MM, UNITS, VERSIONS, _NAME, inspect
from intake import InputError
from model import validate, validate_sheet_window

PROFILE="selected-dxf-rectangular-shell-v1"
MAX_ENCODED=((MAX_BYTES+2)//3)*4
MAX_BODY=MAX_ENCODED+4096
WARNINGS=[
    "Only the two selected DXF contours were used. The walls are solid: no door, window, interior layout, roof or source geometry was inferred.",
    "Wall height and slab thickness are user-entered, not measured from the DXF. Source coordinates are normalized to a local southwest origin and finished floor 0.",
    "Exterior starts locked. The model is concept geometry, not a structure, survey or construction check.",
]
PLANNER="Reviewed two-contour DXF shell"


def _int(x,lo,hi):
    return type(x) is int and lo<=x<=hi


def _contour(row):
    if not isinstance(row,dict) or set(row)!={"index","layer","bounds_mm"}:
        raise InputError("Malformed DXF contour selection.")
    index,layer,bounds=(row[k] for k in ("index","layer","bounds_mm"))
    if (not _int(index,1,MAX_ENTITIES) or not isinstance(layer,str) or not _NAME.fullmatch(layer)
            or not isinstance(bounds,list) or len(bounds)!=4 or not all(_int(v,-MAX_MM,MAX_MM) for v in bounds)
            or not bounds[0]<bounds[2] or not bounds[1]<bounds[3]):
        raise InputError("The DXF contour must be an exact whole-millimetre rectangle.")
    return {"index":index,"layer":layer,"bounds_mm":list(bounds)}


def _graph(outer,inner,height,slab):
    if outer["index"]==inner["index"]:
        raise InputError("Select two different drawing contours for the wall faces.")
    if not _int(height,1800,6500) or not _int(slab,40,600):
        raise InputError("Enter whole-millimetre wall height (1,800–6,500) and slab thickness (40–600).")
    x,y,X,Y=outer["bounds_mm"]
    a,b,A,B=inner["bounds_mm"]
    offsets=(a-x,b-y,X-A,Y-B)
    if len(set(offsets))!=1 or not 40<=offsets[0]<=1000 or min(A-a,B-b)<500:
        raise InputError("Use one strictly inner rectangle with the same 40–1,000 mm offset on every side and 500 mm minimum clear spans.")
    model={"length":X-x,"depth":Y-y,"thickness":offsets[0],"height":height,"slab":slab,"openings":[]}
    validate(model)
    validate_sheet_window(model)
    return model


def _bytes(encoded):
    if not isinstance(encoded,str) or not 0<len(encoded)<=MAX_ENCODED:
        raise InputError("Select one ASCII DXF up to 1 MiB.")
    try:
        data=base64.b64decode(encoded,validate=True)
    except (Base64Error,ValueError):
        raise InputError("Select a valid ASCII DXF before review.") from None
    return data


def review(request):
    data=_bytes(request["dxf_base64"])
    report=inspect(data)
    wanted=[request["outer_index"],request["inner_index"]]
    if not all(_int(i,1,MAX_ENTITIES) for i in wanted):
        raise InputError("Explicitly select an outer and an inner drawing contour.")
    options={r["index"]:r for r in report["whole_mm_rectangles"]}
    if any(i not in options for i in wanted):
        raise InputError("Choose two exact axis-aligned closed rectangular polylines in whole millimetres; no snapping or inference.")
    outer,inner=(_contour(options[i]) for i in wanted)
    counts=Counter(tuple(r["bounds_mm"]) for r in options.values())
    if any(counts[tuple(row["bounds_mm"])]!=1 for row in (outer,inner)):
        raise InputError("The selected contour is duplicated in the drawing. Remove the duplicate rather than guessing.")
    height,slab=request["wall_height_mm"],request["slab_thickness_mm"]
    model=_graph(outer,inner,height,slab)
    evidence={"profile":PROFILE,"dxf_version":report["version"],"insunits_code":report["insunits_code"],
              "source_length_unit":report["original_units"],"outer":outer,"inner":inner,
              "wall_height_mm":height,"slab_thickness_mm":slab}
    return model,evidence,sha256(data).hexdigest()


def provenance(raw,model,*,initial=False):
    """Validate saved hints against the shell without trusting a browser record."""
    fields={"profile","dxf_version","insunits_code","source_length_unit","outer","inner",
            "wall_height_mm","slab_thickness_mm"}
    if not isinstance(raw,dict) or raw.keys()!=fields:
        raise InputError("Invalid saved DXF shell review fields.")
    unit=raw["insunits_code"]
    if (raw["profile"]!=PROFILE or raw["dxf_version"] not in VERSIONS.values()
            or type(unit) is not int or unit not in UNITS or raw["source_length_unit"]!=UNITS[unit][0]):
        raise InputError("Invalid saved DXF shell unit or profile.")
    outer,inner=(_contour(raw[k]) for k in ("outer","inner"))
    expected=_graph(outer,inner,raw["wall_height_mm"],raw["slab_thickness_mm"])
    if any(model.get(k)!=expected[k] for k in ("length","depth","thickness","height","slab")):
        raise InputError("Saved DXF shell dimensions disagree with its review.")
    if initial and model!=expected:
        raise InputError("A reviewed DXF shell starts without openings or interior geometry.")
    return {**raw,"outer":outer,"inner":inner}
