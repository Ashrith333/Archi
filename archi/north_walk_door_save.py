"""One explicit North walk doorway Save using existing local lineage authority."""
import hmac
import re
import tempfile
from pathlib import Path

from intake import InputError
from north_split_adapter import json_bytes
from north_walk_door_move import HOST,LIMIT,FORMAT,move,operation,native_host
from five_room_followon_store import FiveRoomRegistry,geometry
from five_room_divider_save import source_reference,stage_native_revision,publish_native_revision
from project_library import _MAX_ENTRIES
from section_view import cut_section

def exact_source(root,pid,op):
    current=FiveRoomRegistry(root,pid,committed_reference=source_reference)
    if (not current._split or current._at().stage not in ("split","divider-edit","door-edit")
        or current.latest>=_MAX_ENTRIES or current.used("door-edit")>=LIMIT):
        raise InputError("Choose the current saved North split with its one walk-door move still available.")
    try:
        opening,delta=operation(op,current.latest)
        candidate=move(current.read()["model"],opening,delta)
    except (ValueError,TypeError,KeyError) as exc:
        raise InputError(str(exc)) from None
    return current,candidate,opening

def token(key,pid,operation,source):
    return hmac.digest(key,json_bytes(["five_room_north_walk_door_v1",pid,operation,source.head_ref]),"sha256").hex()

def native(source,candidate):
    _,bodies=geometry(source,source.latest)
    bodies={**bodies,HOST:native_host(candidate)}
    cut=cut_section(bodies,axis="z",coordinate_mm=1000,revision=source.latest)
    cut.pop("source_revision",None)
    cut.update(scope="unsaved_candidate",base_revision=source.latest)
    return {"graph":candidate,"section":cut},bodies

def preview(root,pid,body,key,lock):
    if type(body) is not dict or body.keys()!={"operation"}:
        raise InputError("Choose an exact measured North walk doorway move.")
    op=body["operation"]
    with lock: original,candidate,opening=exact_source(root,pid,op)
    result,_=native(original,candidate)
    with lock:
        check,_,_=exact_source(root,pid,op)
        if check.head_ref!=original.head_ref:raise InputError("The saved source changed. Review it again.")
    def portal(graph):
        return next(p for p in graph["portals"] if p["id"]==opening)
    return {"kind":"five_room_door_preview","committed":False,"project_id":pid,"base_revision":original.latest,
            "operation":op,"prior_door":portal(original.read()["model"]),"door":portal(candidate),
            "section":result["section"],"changed_layers":[HOST],"review_token":token(key,pid,op,original)}

def apply(root,pid,body,key,lock):
    if (type(body) is not dict or body.keys()!={"operation","review_token"} or type(body["review_token"]) is not str
        or re.fullmatch(r"[0-9a-f]{64}",body["review_token"]) is None):
        raise InputError("Approve the exact separately reviewed North walk doorway move.")
    op=body["operation"]
    with lock:
        source,candidate,_=exact_source(root,pid,op)
        if not hmac.compare_digest(body["review_token"],token(key,pid,op,source)):
            raise InputError("The approval does not match the project, source revision and exact doorway move.")
    result,bodies=native(source,candidate)
    with tempfile.TemporaryDirectory(dir=root,prefix=".five-room-door-") as temp:
        work=Path(temp)/"next";work.mkdir()
        after=stage_native_revision(pid,work,op,source,candidate,result,bodies,FORMAT)
        return publish_native_revision(root,pid,work,after,source,lock,lambda:exact_source(root,pid,op)[0])
