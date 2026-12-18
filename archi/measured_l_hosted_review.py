"""One explicitly selected hosted wall and aperture: a partial read-only STEP review."""
import math
from collections import Counter
from hashlib import sha256

import cadquery as cq
from OCP.BRepCheck import BRepCheck_Analyzer

import dxf_inspection as src
from dxf_interior_selection import from_rectangles
from dxf_shell_review import _bytes, _contour, _int, MAX_ENTITIES
from intake import InputError
from l_dxf_picker import inspect_drawing
from measured_l_geometry import pairs, loop, inside_strict

PROFILE="measured-l-hosted-doorway-preview-v1"


def candidates(encoded, base):
    data=_bytes(encoded)
    witness=base.get("dxf_source")
    if not witness or sha256(data).hexdigest()!=witness["source_sha256"]:
        raise InputError("Use the exact reviewed geometry-only DXF behind this sealed L shell.")
    inspection=inspect_drawing(data)
    report=src.inspect(data)
    options={r["index"]:_contour(r) for r in report["whole_mm_rectangles"]}
    shell_ids={witness[k]["index"] for k in ("outer","inner")}
    excluded=set(range(1,inspection["entity_count"]+1))-shell_ids-options.keys()
    if excluded:
        raise InputError("Unclassified source evidence: only the two shell faces and exact closed rectangles are supported.")
    options={i:r for i,r in options.items() if i not in shell_ids}
    counts=Counter(tuple(r["bounds_mm"]) for r in options.values())
    if any(n>1 for n in counts.values()):
        raise InputError("Duplicate source rectangles make wall evidence ambiguous.")
    return options,witness


def inherits_endpoint_faces(bounds, inner, axis):
    """Require exactly the two complete end faces to lie on the native inset."""
    x,y,X,Y=bounds
    start,end,lo,hi=(x,X,y,Y) if axis==0 else (y,Y,x,X)
    count={start:0,end:0}
    normal=1-axis
    for a,b in pairs(inner):
        if max(min(a[0],b[0]),x)>min(max(a[0],b[0]),X) or max(min(a[1],b[1]),y)>min(max(a[1],b[1]),Y):
            continue
        if (a[axis]!=b[axis] or a[axis] not in count
                or not min(a[normal],b[normal])<lo<hi<max(a[normal],b[normal])):
            raise InputError("A selected wall must have flush end faces only, away from the notch and corners.")
        count[a[axis]]+=1
    if list(count.values())!=[1,1] or not inside_strict(inner,((x+X)/2,(y+Y)/2)):
        raise InputError("Both complete wall endpoints must meet exact opposing interior shell faces.")


def preview(body,base,base_shapes):
    rows,witness=candidates(body["dxf_base64"],base)
    indexes=body["piece_indices"]
    if (not isinstance(indexes,list) or len(indexes)!=2
            or any(not _int(i,1,MAX_ENTITIES) or i not in rows for i in indexes)
            or indexes!=sorted(set(indexes))):
        raise InputError("Select two different exact wall rectangle indices in ascending source order.")
    a,b=(rows[i] for i in indexes)
    origin=base["source_origin_mm"]
    part=from_rectangles(a,b,origin,"P01","D01",body["height_mm"],body["door_height_mm"])
    if part["height"]>base["measurements"]["height"]:
        raise InputError("Partition height cannot exceed the reviewed shell height.")
    allbounds=[a["bounds_mm"],b["bounds_mm"]]
    bounds=[min(q[0] for q in allbounds),min(q[1] for q in allbounds),
            max(q[2] for q in allbounds),max(q[3] for q in allbounds)]
    if any(all(min(bounds[d+2],r["bounds_mm"][d+2])>=max(bounds[d],r["bounds_mm"][d]) for d in (0,1))
           for i,r in rows.items() if i not in indexes):
        raise InputError("Another source rectangle touches or crosses the picked span or gap; resolve competing or junction evidence.")
    inner=loop(base["measurements"]["inner"],True)
    axis=0 if part["axis"]=="x" else 1
    inherits_endpoint_faces(bounds,inner,axis)
    x,y,X,Y=(v-origin[i%2] for i,v in enumerate(bounds))
    h,t,door=part["height"],part["thickness"],part["doorway"]
    start=door["center"]-door["width"]/2
    if axis==0:
        tool=cq.Solid.makeBox(door["width"],t,door["height"],cq.Vector(start,y,0))
    else:
        tool=cq.Solid.makeBox(t,door["width"],door["height"],cq.Vector(x,start,0))
    shape=cq.Solid.makeBox(X-x,Y-y,h,cq.Vector(x,y,0)).cut(tool)
    volume=((part["end"]-part["start"])*h-door["width"]*door["height"])*t
    if (len(shape.Solids())!=1 or not BRepCheck_Analyzer(shape.wrapped,True).IsValid()
            or not math.isclose(shape.Volume(),volume,rel_tol=0,abs_tol=.01)
            or any(abs(s.intersect(shape).Volume())>.01 for s in base_shapes.values())
            or abs(tool.intersect(shape).Volume())>.01):
        raise InputError("Cannot verify one valid hosted partition and one exact doorway void.")
    evidence={"profile":PROFILE,"partial":True,"reviewed_source_sha256":witness["source_sha256"],
              "selected_pieces":[a,b],"source_origin_mm":origin,"native_partition":part,
              "shell_endpoint_contacts":"two exact inset end faces; zero material overlap",
              "expected_partition_volume_mm3":volume,"unresolved_rectangle_indices":sorted(rows.keys()-set(indexes)),
              "limitations":["No other walls, openings, room or junction geometry is modeled.",
                             "Vertical values are explicitly supplied, not obtained from the source plan.",
                             "Coordination preview only; no access, fire or construction claim."]}
    return {**base_shapes,"hosted_partition_p01":shape},evidence
