"""Portable, untrusted, one-revision courtyard snapshot; no archive extraction."""
from decimal import Decimal
import json
import math
import re

from courtyard_ring import validate_graph
from design_context import context_for, validate_context
from intake import InputError
from rules import policy_for

FORMAT="archi-courtyard-snapshot"
SOURCE="archi_snapshot"
MAX_FILE=48*1024
MAX_BODY=96*1024
_MARK=re.compile(r"W[0-9]{1,4}")
_FIELDS={"format","version","model","policy","design_context","provenance","reserved_window_marks"}
WARNINGS=[
    "This opens a new project at revision 1. Source history, source identity and native project GUIDs are not transferred.",
    "Copied design context and any declared plot limits are transferred assumptions, not destination-verified site or survey evidence.",
]


def _pairs(pairs):
    result=dict(pairs)
    if len(result)!=len(pairs):
        raise InputError("Snapshot JSON fields must not be duplicated.")
    return result


def _constant(_):
    raise InputError("Snapshot numbers must be finite.")


def _tree(value,depth=0):
    if depth>24:
        raise InputError("Snapshot nesting exceeds the supported profile.")
    if isinstance(value,dict):
        for k,v in value.items():
            if not isinstance(k,str) or len(k)>128:
                raise InputError("Invalid snapshot field.")
            _tree(v,depth+1)
    elif isinstance(value,list):
        for v in value:
            _tree(v,depth+1)
    elif type(value) is str:
        if len(value)>300:
            raise InputError("Snapshot text exceeds the supported profile.")
        value.encode("utf-8")
    elif type(value) in (int,float):
        if abs(value)>10**24 or not math.isfinite(value):
            raise InputError("Snapshot numbers must be finite and bounded.")
    elif value is not None and type(value) is not bool:
        raise InputError("Unsupported JSON value in snapshot.")


def canonical_bytes(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")


def _equal(a,b):
    # int/float representations are interchangeable, but booleans never stand
    # in for CAD coordinates and strings/extra fields cannot be normalized away.
    if type(a) in (int,float) and type(b) in (int,float):
        return a==b
    if type(a) is not type(b):
        return False
    if isinstance(a,dict):
        return a.keys()==b.keys() and all(_equal(a[k],b[k]) for k in a)
    if isinstance(a,list):
        return len(a)==len(b) and all(_equal(x,y) for x,y in zip(a,b))
    return a==b


def provenance_for(model,raw):
    if (not isinstance(raw,dict) or raw.keys()!={"basis","declared_plot_bound_mm"}
            or raw["basis"]!="transferred_unverified"):
        raise InputError("Use only typed, unverified transferred plot provenance.")
    bounds=raw["declared_plot_bound_mm"]
    if bounds is not None:
        if (not isinstance(bounds,list) or len(bounds)!=2 or
                any(type(n) not in (int,float) or not 0<n<=30_000 for n in bounds)):
            raise InputError("A transferred declared plot needs two positive dimensions up to 30 metres.")
        dims=model["input"]["dimensions_mm"]
        overhang=2*Decimal(str(model["room_roof"]["overhang_mm"])) if model.get("room_roof") else 0
        if any(Decimal(str(dims[k]))+overhang>Decimal(str(n)) for k,n in zip(("length","depth"),bounds)):
            raise InputError("The snapshot geometry exceeds its transferred declared plot bounds, including any room roof.")
    return {"basis":"transferred_unverified","declared_plot_bound_mm":bounds}


def reserved_marks(marks,model,*,must_include_active=True):
    if (not isinstance(marks,list) or len(marks)>256
            or any(not isinstance(x,str) or not _MARK.fullmatch(x) for x in marks)
            or marks!=sorted(set(marks))):
        raise InputError("Snapshot reserved W marks must be unique, canonical and bounded.")
    active={row["id"] for row in model.get("windows",[])}
    if must_include_active and not active<=set(marks):
        raise InputError("Snapshot reserved W marks must include every active mark.")
    return marks


def read_snapshot(raw):
    try:
        if isinstance(raw,str):
            if len(raw.encode("utf-8"))>MAX_FILE:
                raise InputError("Snapshot exceeds the 48 KiB file limit.")
            raw=json.loads(raw,object_pairs_hook=_pairs,parse_constant=_constant)
        _tree(raw)
        if (not isinstance(raw,dict) or raw.keys()!=_FIELDS or raw["format"]!=FORMAT
                or type(raw["version"]) is not int or raw["version"]!=1):
            raise InputError("Use the supported Archi courtyard snapshot v1 JSON object.")
        if len(canonical_bytes(raw))>MAX_FILE:
            raise InputError("Snapshot exceeds the 48 KiB file limit.")
        model=validate_graph(raw["model"])
        if not _equal(model,raw["model"]):
            raise InputError("Snapshot includes non-canonical geometry values.")
        policy=policy_for({"model":model,"policy":raw["policy"]})
        normalized={**policy,"layer_locks":policy.get("layer_locks",[])}
        if not _equal(normalized,raw["policy"]):
            raise InputError("Snapshot needs canonical exterior and layer lock fields.")
        return {**raw,"model":model,"policy":normalized,"design_context":validate_context(raw["design_context"]),
                "provenance":provenance_for(model,raw["provenance"]),
                "reserved_window_marks":reserved_marks(raw["reserved_window_marks"],model)}
    except InputError:
        raise
    except (ValueError, UnicodeError, TypeError, KeyError, RecursionError, OverflowError) as exc:
        raise InputError("Snapshot is not a valid bounded canonical courtyard JSON file.") from exc


def pack(revision):
    model=revision["model"]
    policy=policy_for(revision)
    bounds=revision.get("courtyard_review",{}).get("plot_bound_mm")
    if "snapshot_provenance" in revision:
        bounds=revision["snapshot_provenance"]["declared_plot_bound_mm"]
    marks=set(revision.get("courtyard_reserved_windows",[]))|{row["id"] for row in model.get("windows",[])}
    return read_snapshot({"format":FORMAT,"version":1,"model":model,
                          "policy":{**policy,"layer_locks":policy.get("layer_locks",[])},
                          "design_context":context_for(revision),
                          "provenance":{"basis":"transferred_unverified","declared_plot_bound_mm":bounds},
                          "reserved_window_marks":sorted(marks)})
