"""One measured partition aperture from two explicitly chosen native pieces."""
from collections import Counter
from hashlib import sha256
from math import isclose

import dxf_shell_review as shell
import dxf_inspection as source_dxf
from intake import InputError
from partition import valid_partition_door_mark, valid_partition_mark

ORIGIN="dxf_selection"
PROFILE="two-rectangles-doorway-v1"


def from_rectangles(a,b,origin,part,door,height,door_height):
    if a["index"]==b["index"] or a["layer"]!=b["layer"]:
        raise InputError("Select two distinct closed rectangles on the same wall layer.")
    if not valid_partition_mark(part) or not valid_partition_door_mark(door):
        raise InputError("Supply exact available P and D marks.")
    if not shell._int(height,1800,6500) or not shell._int(door_height,1200,height-1):
        raise InputError("Enter explicit whole-millimetre wall and doorway heights.")
    a,b=sorted([a["bounds_mm"],b["bounds_mm"]])
    items=[]
    for i,axis in ((0,"x"),(1,"y")):
        j=1-i
        first,second=sorted([a,b],key=lambda r:r[i])
        if first[j]==second[j] and first[j+2]==second[j+2] and first[i+2]<second[i]:
            half=2*origin[i]
            items.append({"id":part,"axis":axis,"start":first[i]-origin[i],"end":second[i+2]-origin[i],
                          "centerline":(first[j]+first[j+2]-2*origin[j])/2,
                          "thickness":first[j+2]-first[j],"height":height,
                          "doorway":{"id":door,"center":(first[i+2]+second[i]-half)/2,
                                     "width":second[i]-first[i+2],"height":door_height}})
    if len(items)!=1 or not 40<=items[0]["thickness"]<=600 or not 450<=items[0]["doorway"]["width"]<=2400:
        raise InputError("Pieces need one exact common wall axis, matching thicknesses and one clear 450–2,400 mm gap.")
    return items[0]


def record(raw,part,source):
    fields={"profile","pieces","source_sha256"}
    if not isinstance(raw,dict) or raw.keys()!=fields or raw["profile"]!=PROFILE:
        raise InputError("Invalid saved measured partition selection.")
    src=source.get("dxf_shell_review")
    if not isinstance(src,dict) or source.get("kind")!="dxf" or raw["source_sha256"]!=source.get("sha256"):
        raise InputError("The selection belongs to the original reviewed shell only.")
    if not isinstance(raw["pieces"],list) or len(raw["pieces"])!=2:
        raise InputError("Save exactly two partition pieces.")
    a,b=map(shell._contour,raw["pieces"])
    if (a["index"]>=b["index"] or {a["index"],b["index"]}&{src["outer"]["index"],src["inner"]["index"]}):
        raise InputError("Selected pieces cannot reuse shell contours.")
    if not isinstance(part,dict) or not isinstance(part.get("doorway"),dict):
        raise InputError("A measured partition requires exactly one doorway.")
    door=part["doorway"]
    expected=from_rectangles(a,b,src["outer"]["bounds_mm"][:2],part.get("id"),door.get("id"),
                             part.get("height"),door.get("height"))
    if expected!=part:
        raise InputError("Saved partition measurements disagree with the picked pieces.")
    return {**raw,"pieces":[a,b]}


def pick(request,source):
    data=shell._bytes(request["dxf_base64"])
    digest=sha256(data).hexdigest()
    if digest!=source.get("sha256") or "dxf_shell_review" not in source:
        raise InputError("Choose the exact original DXF behind this reviewed shell.")
    indices=request["piece_indices"]
    if not isinstance(indices,list) or len(indices)!=2 or not all(shell._int(i,1,shell.MAX_ENTITIES) for i in indices):
        raise InputError("Choose two explicit native rectangle pieces.")
    report=source_dxf.inspect(data)
    options={row["index"]:shell._contour(row) for row in report["whole_mm_rectangles"]}
    if not all(i in options for i in indices):
        raise InputError("Choose supported visible, exact whole-millimetre rectangles.")
    a,b=(options[i] for i in sorted(indices))
    hidden={row["name"] for row in report["layers"] if row["source_off"] or row["source_frozen"]}
    if a["layer"] in hidden or b["layer"] in hidden:
        raise InputError("Use visible and thawed source wall pieces.")
    selected={a["index"],b["index"]}
    entities=source_dxf._records(source_dxf._sections(data)["ENTITIES"])
    if any(i in selected and source_dxf._int(source_dxf._one(tags,62,"256"))<0
           for i,(_,tags) in enumerate(entities,1)):
        raise InputError("Use only visible source entities with supported colors.")
    counts=Counter(tuple(r["bounds_mm"]) for r in options.values())
    if any(counts[tuple(row["bounds_mm"])]!=1 for row in (a,b)):
        raise InputError("Choose two nonduplicated wall pieces.")
    whole=[min(a["bounds_mm"][0],b["bounds_mm"][0]),min(a["bounds_mm"][1],b["bounds_mm"][1]),
           max(a["bounds_mm"][2],b["bounds_mm"][2]),max(a["bounds_mm"][3],b["bounds_mm"][3])]
    # A third overlapping same-layer rectangle would make a real void ambiguous.
    for i,row in options.items():
        if i in selected or row["layer"]!=a["layer"]:
            continue
        q=row["bounds_mm"]
        if all(min(whole[d+2],q[d+2])>max(whole[d],q[d]) for d in (0,1)):
            raise InputError("A third same-layer rectangle overlaps the picked span or gap.")
    part=from_rectangles(a,b,source["dxf_shell_review"]["outer"]["bounds_mm"][:2],
                         request["partition_id"],request["door_id"],request["height_mm"],request["door_height_mm"])
    evidence=record({"profile":PROFILE,"pieces":[a,b],"source_sha256":digest},part,source)
    return part,evidence


def check_preview(change,part):
    door=part["doorway"]
    volume=((part["end"]-part["start"])*part["height"]-door["width"]*door["height"])*part["thickness"]
    if change["status"]!="added" or change["removed_mm3"]!=0 or not isclose(change["added_mm3"],volume,rel_tol=0,abs_tol=.01):
        raise InputError("The CAD kernel could not verify exactly the selected partition and its one gap.")
