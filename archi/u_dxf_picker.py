"""Only eligible visible whole-mm U contours in a validated bounded ASCII DXF."""
from collections import Counter
from decimal import localcontext
from hashlib import sha256
import re

import dxf_inspection as src
from dxf_shell_review import _bytes, MAX_BODY
from intake import InputError
from measured_u_patio_geometry import Refusal, ortho_loop, shell

PROFILE="explicit-visible-dxf-u-contours-v1"
SELECTION={"dxf_base64","outer_index","inner_index","height","slab"}

def inspect_drawing(data):
    report=src.inspect(data)
    if any(layer["source_off"] or layer["source_frozen"] for layer in report["layers"]):
        raise InputError("Turn on and thaw every used model-space layer before picking U contours.")
    _,factor=src.UNITS[report["insunits_code"]]
    sections=src._sections(data)
    candidates=[]
    for n,(kind,tags) in enumerate(src._records(sections["ENTITIES"]),1):
        if src._int(src._one(tags,62,"256"))<0:
            raise InputError("Hidden or negative-color model-space entities are unsupported.")
        if kind!="LWPOLYLINE" or src._int(src._one(tags,70,"0"))!=1 or src._int(src._one(tags,90))!=8:
            continue
        with localcontext() as ctx:
            ctx.prec=96
            x=[src._decimal(v)*factor for c,v in tags if c==10]
            y=[src._decimal(v)*factor for c,v in tags if c==20]
        if any(v!=v.to_integral_value() or abs(v)>src.MAX_MM for v in x+y):
            continue
        p=[(int(x),int(y)) for x,y in zip(x,y)]
        try: canonical=ortho_loop(p,True)
        except Refusal: continue
        name=report["primitives"][n-1]["layer"]
        candidates.append({"index":n,"layer":name,"points_mm":[list(v) for v in canonical]})
    counts=Counter(tuple(map(tuple,c["points_mm"])) for c in candidates)
    accepted=[c for c in candidates if counts[tuple(map(tuple,c["points_mm"]))]==1]
    return {"source_sha256":sha256(data).hexdigest(),"source_length_unit":report["original_units"],
            "insunits_code":report["insunits_code"],"dxf_version":report["version"],
            "entity_count":report["entity_count"],"ambiguous_contours":len(candidates)-len(accepted),
            "contours":accepted}

def recover(selection):
    if not isinstance(selection,dict) or set(selection)!=SELECTION:
        raise InputError("Select two contours and enter wall height and slab thickness.")
    report=inspect_drawing(_bytes(selection["dxf_base64"]))
    indexes=[selection[n+"_index"] for n in ("outer","inner")]
    by_id={c["index"]:c for c in report["contours"]}
    if any(type(i) is not int or i not in by_id for i in indexes) or indexes[0]==indexes[1]:
        raise InputError("Pick two different eligible contours. Duplicate linework cannot be picked.")
    outer,inner=(by_id[i] for i in indexes)
    op=outer["points_mm"]; ip=inner["points_mm"]
    # For true uniform insets the min-X difference equals wall thickness. Use
    # it only as a candidate and require the native verifier to prove every edge.
    thickness=min(x for x,y in ip)-min(x for x,y in op)
    choices={"units":"mm","outer":op,"inner":ip,"outer_closed":True,"inner_closed":True,
        "thickness":thickness,"height":selection["height"],"slab":selection["slab"]}
    try: shell(op,ip,outer_closed=True,inner_closed=True,thickness=thickness,height=choices["height"],slab=choices["slab"])
    except Refusal as e: raise InputError(str(e)) from None
    provenance={"profile":PROFILE,**{k:report[k] for k in ("source_sha256","source_length_unit","insunits_code","dxf_version")},
        "outer":{"index":outer["index"],"layer":outer["layer"]},"inner":{"index":inner["index"],"layer":inner["layer"]}}
    return choices,provenance

def validate_provenance(raw):
    fields={"profile","source_sha256","source_length_unit","insunits_code","dxf_version","outer","inner"}
    if not isinstance(raw,dict) or set(raw)!=fields or raw["profile"]!=PROFILE:
        raise InputError("Invalid saved DXF U-patio provenance.")
    u=raw["insunits_code"]
    digest=raw["source_sha256"]
    if (not isinstance(digest,str) or not re.fullmatch("[a-f0-9]{64}",digest) or
        type(u) is not int or u not in src.UNITS or raw["source_length_unit"]!=src.UNITS[u][0]
        or raw["dxf_version"] not in src.VERSIONS.values()):
        raise InputError("Invalid saved DXF source version, units or digest.")
    for row in (raw["outer"],raw["inner"]):
        if (not isinstance(row,dict) or set(row)!={"index","layer"} or type(row["index"]) is not int
            or not 1<=row["index"]<=src.MAX_ENTITIES or not isinstance(row["layer"],str)
            or not src._NAME.fullmatch(row["layer"])):
            raise InputError("Invalid saved DXF source contour.")
    if raw["outer"]["index"]==raw["inner"]["index"]:
        raise InputError("Invalid duplicate DXF source contour.")
    return raw
