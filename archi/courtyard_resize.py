"""Resize the open-to-sky court of an independent measured courtyard."""
from decimal import Decimal
import re

from courtyard_ring import make_graph, validate_graph
from intake import InputError

KEYS=("court_length","court_depth")
TYPE="courtyard_court_resize"
_FACTORS={"mm":1,"cm":10,"m":1000,"in":Decimal("25.4"),"ft":Decimal("304.8")}
_NUM=r"([0-9]{1,5}(?:\.[0-9]{1,4})?)\s*(mm|cm|m|in|ft)"
_RX=re.compile(rf"(?:please\s+)?resize\s+the\s+(?:open\s+)?court\s+to\s+{_NUM}\s+"
               rf"east\s*[-–]\s*west\s+by\s+{_NUM}\s+north\s*[-–]\s*south\s*\.?",re.I)


_WIDTH=re.compile(rf"(?:please\s+)?resize\s+the\s+(?:open\s+)?court\s+to\s+{_NUM}\s+"
                  rf"east\s*[-–]\s*west\s+wide\s*\.?",re.I)
_ALT=re.compile(rf"(?:please\s+)?compare\s+court\s+widths\s+of\s+{_NUM}\s+and\s+{_NUM}\s+"
                rf"east\s*[-–]\s*west\s*,\s*keeping\s+the\s+footprint\s*\.?",re.I)


def _mm(n,u):
    return Decimal(n)*_FACTORS[u.lower()]


def recognize(instruction, model=None):
    if isinstance(instruction,str) and len(instruction)<=200:
        if match:=_RX.fullmatch(instruction.strip()):
            return [float(_mm(n,u)) for n,u in zip(match.groups()[::2],match.groups()[1::2])]
        if model is not None and (match:=_WIDTH.fullmatch(instruction.strip())):
            return [float(_mm(*match.groups())),dims(model)[1]]
    return None


def recognize_alternatives(instruction):
    if isinstance(instruction,str) and len(instruction)<=220:
        match=_ALT.fullmatch(instruction.strip())
        if match:
            widths=[(_mm(n,u),f"Resize the open court to {n} {u.lower()} east-west wide")
                    for n,u in zip(match.groups()[::2],match.groups()[1::2])]
            if abs(widths[0][0]-widths[1][0])<=Decimal("0.000001"):
                raise InputError("Compare two distinct explicit east-west court widths.")
            return [(float(w),command) for w,command in widths]
    return None


def require_eligible(before):
    if "court_center_mm" in before["input"]:
        raise InputError("Court resize is not yet supported for measured off-center projects.")
    if before.get("room_link"):
        raise InputError("Court resize is unavailable with an existing room link; it would move that reviewed divider.")
    if before.get("room_roof"):
        raise InputError("Court resize is unavailable once a room roof is present; the inner roof edge would also change.")


def dims(model):
    return [model["input"]["dimensions_mm"][key] for key in KEYS]


def unchanged_baseline(before,after):
    a,b=before["input"],after["input"]
    return (a["room_names"]==b["room_names"] and a.get("court_center_mm")==b.get("court_center_mm")
            and {k:v for k,v in a["dimensions_mm"].items() if k not in KEYS}
              =={k:v for k,v in b["dimensions_mm"].items() if k not in KEYS})


def prepare(before,requested):
    require_eligible(before)
    original=dims(before)
    if max(abs(a-b) for a,b in zip(original,requested))<=1e-6:
        raise InputError("The court already has those dimensions.")
    src=before["input"]
    d={**src["dimensions_mm"],**dict(zip(KEYS,requested))}
    candidate=make_graph(d,src["room_names"],src["entry_side"])
    for key in ("windows","window_assemblies","glazing","interior_screen"):
        if key in before:
            candidate[key]=before[key]
    candidate=validate_graph(candidate)
    check_scope(before,candidate)
    return candidate,{"type":TYPE,"from_mm":original,"to_mm":dims(candidate)}


def check_scope(before,after):
    from layer_locks import changed_layer_ids
    if (not unchanged_baseline(before,after) or before["input"]["entry_side"]!=after["input"]["entry_side"]
            or before["portals"][-1]!=after["portals"][-1]
            or any(before.get(k)!=after.get(k) for k in ("windows","window_assemblies","glazing","interior_screen","room_roof"))):
        raise InputError("Court resize would change the reviewed enclosure, entry or contents.")
    ids=changed_layer_ids(before,after)
    if (not any(k.startswith("floor_") for k in ids)
            or any(not k.startswith(("floor_","canopy_","walk_wall_","room_divider_")) for k in ids)):
        raise InputError("Could not verify that only the courtyard fabric changes.")
    return ids


def verify_native(before,after,revision,*,before_shapes=None,after_shapes=None):
    from model import solids
    from revision_diff import compare_revisions

    keys=check_scope(before,after)
    a=solids(before) if before_shapes is None else before_shapes
    b=solids(after) if after_shapes is None else after_shapes
    if a.keys()!=b.keys():
        raise InputError("Court resize must preserve all native layer identities.")
    diff=compare_revisions(a,b,from_revision=revision,to_revision=revision)
    changed=[q for q in diff["layers"] if q["status"]!="unchanged"]
    if (any(q["status"]!="modified" for q in changed)
            or {q["layer"] for q in changed}!=keys):
        raise InputError("Could not verify the exact changed and unchanged native CAD layers for this resize.")
    return b,changed


def tradeoffs(before,after,op):
    old,new=op["from_mm"],op["to_mm"]
    return {"from_mm":old,"to_mm":new,"from_area_mm2":old[0]*old[1],"to_area_mm2":new[0]*new[1],
            "rooms":[{"room":x["id"],"from_area_mm2":x["area_mm2"],"to_area_mm2":y["area_mm2"]}
                     for x,y in zip(before["rooms"],after["rooms"])]}


def preview(before,after,op,revision):
    from model import mesh_data
    b,changed=verify_native(before,after,revision)
    ordered=sorted(q["layer"] for q in changed)
    meshes=mesh_data({k:b[k] for k in ordered})
    return {"model":after,"base_revision":revision,"units":"mm","layer_id":ordered[0],
            "mesh":meshes[0],"meshes":meshes,"changes":changed,"change":tradeoffs(before,after,op)}
