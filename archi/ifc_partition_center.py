"""Narrow one-door midpoint on an exact imported freestanding IFC pair."""
from copy import deepcopy
from hashlib import sha256
from math import isfinite
import re

from intake import InputError
from north_split_store import raw
from project_library import _BadRecord,_directory,_root

KIND="ifc_partition_center_review"
DOMAIN="ifc-freestanding-pair-center-v1"
PART=re.compile(r"P[0-9]{1,4}",re.ASCII)
DOOR=re.compile(r"D[0-9]{1,4}",re.ASCII)
NUMERIC_EPS_MM=1e-7


def need(ok,message="This midpoint review requires the original two registered IFC partitions and doorway identities."):
    if not ok:raise InputError(message)


def exact_head(root,pid,n):
    try:
        with _root(root) as store,_directory(pid,store) as project:
            return sha256(raw(project,n)[0]).hexdigest()
    except (_BadRecord,OSError,ValueError) as exc:
        raise InputError("Could not bind the exact saved IFC revision.") from exc


def mm(v):
    # IFC unit conversion is binary floating point (e.g. 4199.999999999998).
    # Only representation noise is normalized; fractional or half-mm design
    # stations still fail, and all untouched native model values stay exact.
    return type(v) in (int,float) and isfinite(v) and 0<v<1e6 and abs(v-round(v))<=NUMERIC_EPS_MM


def without_center(part):
    fixed=deepcopy(part)
    del fixed["doorway"]["center"]
    return fixed


def pair(model):
    items=model.get("partitions")
    need("schema" not in model and type(items) is list and len(items)==2)
    out={}
    for p in items:
        need(type(p) is dict and type(p.get("id")) is str and PART.fullmatch(p["id"])
             and p["id"] not in out and p.get("axis") in ("x","y")
             and "host" not in p and "topology" not in p
             and type(p.get("doorway")) is dict and type(p["doorway"].get("id")) is str
             and DOOR.fullmatch(p["doorway"]["id"]))
        out[p["id"]]=p
    return out


def resolve(first,head,mark,registry):
    """Return a verified existing host and exact target; never insert a doorway."""
    need(type(mark) is str and DOOR.fullmatch(mark),
         "Choose a registered interior IFC doorway by its exact mark, not a partition or exterior opening.")
    given=first["source"]
    need(first["id"]==head["id"] and first["revision"]==1 and first["operation"].get("type")=="import"
         and first["policy"].get("exterior_locked") is True
         and head["policy"].get("exterior_locked") is True
         and given.get("kind")=="ifc" and head["source"]==given,
         "Use the original IFC pair with the exterior locked on the current revision.")
    origin,active=pair(first["model"]),pair(head["model"])
    proof=given.get("ifc",{})
    pids,dids=proof.get("partition_global_ids"),proof.get("partition_opening_global_ids")
    need(type(pids) is dict and type(dids) is dict and set(origin)==set(active)==set(pids)
         and {p["doorway"]["id"] for p in origin.values()}==set(dids) and len(dids)==2
         and set(origin)<=registry["parts"] and set(dids)<=registry["doors"]
         and all(without_center(active[key])==without_center(p) for key,p in origin.items()))
    model=head["model"]
    need({k:v for k,v in model.items() if k!="partitions"}==
         {k:v for k,v in first["model"].items() if k!="partitions"},
         "The current exterior no longer matches the registered IFC shell.")
    hits=[row for row in active.values() if row["doorway"]["id"]==mark]
    need(len(hits)==1 and mark in dids,"Select one of the two original interior IFC doorways.")
    part=hits[0]
    a,b,c=part["start"],part["end"],part["doorway"]["center"]
    need(all(mm(v) for v in (a,b,c)) and a<c<b and (round(a)+round(b))%2==0,
         "This IFC partition does not provide an exact whole-millimetre midpoint.")
    target=(round(a)+round(b))//2
    need(round(c)!=target,"This IFC doorway is already centered. Nothing changed.")
    return part,{"axis":part["axis"],"start_mm":round(a),"end_mm":round(b),"center_mm":target},[pids[part["id"]],dids[mark]]


def verify(base,changed,op,part,expected):
    """Only the chosen doorway center may differ."""
    fixed=deepcopy(base)
    hit=next(p for p in fixed["partitions"] if p["id"]==part["id"])
    hit["doorway"]["center"]=expected["center_mm"]
    need(fixed==changed and op["type"]=="partition_doorway_move" and op["partition_id"]==part["id"]
         and op["opening"]==part["doorway"]["id"] and op["from_mm"]==part["doorway"]["center"]
         and op["to_mm"]==expected["center_mm"] and op["delta_mm"]==op["to_mm"]-op["from_mm"],
         "The native proposal did not preserve the IFC exterior and the other hosted doorway.")
