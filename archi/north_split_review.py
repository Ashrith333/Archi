"""Exact, typed preview for one bounded North room split. Never writes."""
from intake import InputError
from north_split_adapter import Refused, authority, render_checked, REQUEST
from rules import policy_for
from project_library import _MAX_ENTRIES
from courtyard_ring import METHOD

FIELDS={"revision","fingerprint","divider","rooms"}

def eligible(doc):
    if (not 1<=doc["revision"]<_MAX_ENTRIES
        or doc.get("current_revision",doc["revision"])!=doc["revision"]
        or doc.get("source",{}).get("kind")!="brief" or doc["source"].get("method")!=METHOD
        or any(key in doc for key in ("underlay","authoring_provenance","snapshot_provenance"))):
        return None
    policy=policy_for(doc)
    if not policy["exterior_locked"] or policy.get("layer_locks"):
        return None
    base={"project_id":doc["id"],"revision":doc["revision"],"model":doc["model"],
          "exterior_locked":True,"protected_layers":[]}
    try:
        _,digest=authority(base)
    except (Refused, InputError):
        return None
    return base,digest

def prepare(doc,draft):
    data=eligible(doc)
    if not data:
        raise InputError("North split review is only available on the latest eligible locked four-room brief.")
    if set(draft)!=FIELDS:
        raise InputError("Only an explicit divider and two named doors can be reviewed.")
    base,digest=data
    if type(draft["revision"]) is not int or draft["revision"]!=base["revision"] or draft["fingerprint"]!=digest:
        raise InputError("This review source changed. Reopen the latest project.")
    return base,{"schema":REQUEST,"base_id":base["project_id"],"base_revision":base["revision"],
                 "base_sha256":digest,"divider":draft["divider"],"rooms":draft["rooms"]}

def native_review(base,packet):
    try:
        return render_checked(base,packet)
    except Refused as e:
        raise InputError(str(e)) from None

def review(base,result):
    graph=result["graph"]
    return {"kind":"north_split_read_only","revision":base["revision"],"fingerprint":graph["base"]["sha256"],
            "committed":False,"rooms":graph["rooms"][-2:],"court":graph["court"],
            "walk":next(b for b in graph["circulation"]["bands"] if b["id"]=="walk_north"),
            "doors":[p for p in graph["portals"] if p["host"]=="walk_wall_north"],
            "section":result["section"],"native_change":result["native_change"]}
