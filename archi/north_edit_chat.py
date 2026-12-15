"""One narrow sealed North edit composer preview. No writer or apply route."""
from copy import deepcopy
import re

from courtyard_lineage import LineageError,sha
from five_room_followon_store import FiveRoomRegistry,OP as DIVIDER_OP,MAX_DIVIDER_MOVES
from intake import InputError
from north_divider_intent import answer as divider_intent
from north_split_adapter import GRAPH,DIVIDER
import north_width_goal as width_goal
import north_revision_compare
import north_compound_review as compound
from revision_compare_chat import request as compare_request
from north_walk_door_intent import resolve as door_intent
import north_walk_door_move as door
import north_walk_door_save as door_save
import five_room_divider_save as divider_save
from project_library import _MAX_ENTRIES

def _source(root,pid,n):
    try:
        reader=FiveRoomRegistry(root,pid,committed_reference=divider_save.source_reference)
        if reader.latest!=n:
            raise InputError("The saved revision changed. Reopen the latest project before previewing.")
        row=reader._at()
        head=reader.read()
        ref=reader.head_ref
        graph=head["model"]
        if (not reader._split or row.stage not in ("split","divider-edit","door-edit") or row.schema!=GRAPH or
            head["id"]!=pid or type(head["revision"]) is not int or head["revision"]!=n or
            ref.get("revision")!=n or not sha(ref.get("sha256")) or
            head["policy"]!={"exterior_locked":True} or graph.get("schema")!=GRAPH or
            graph.get("exterior_locked") is not True or len(graph["rooms"])!=5):
            raise InputError("Open the latest saved five-room North revision with the exterior locked.")
        return reader,head,deepcopy(ref)
    except (LineageError,KeyError,TypeError) as exc:
        raise InputError("This saved project is not an editable five-room North lineage.") from exc

def preview(root,pid,body,divider_key,door_key,lock,divider_slots=None):
    """Call one existing preview, or no action. Use existing lock and signing domains.

    Forward the result for a divider clarification only to its original
    token/answer endpoint. The protocol does not accept short doorway
    follow-ups, user-provided graph/tokens or an apply command.
    """
    if (type(pid) is not str or not re.fullmatch(r"[0-9a-f]{32}",pid) or type(body) is not dict or
        body.keys()!={"base_revision","instruction"} or type(body["base_revision"]) is not int or
        not 3<=body["base_revision"]<=_MAX_ENTRIES or type(body["instruction"]) is not str or
        not 0<len(body["instruction"])<=260 or not body["instruction"].strip() or
        any(ord(c)<32 for c in body["instruction"])):
        raise InputError("Supply this saved revision and one North divider or named walk-door instruction.")
    n,text=body["base_revision"],body["instruction"]
    scope=(str(root),pid)
    def packet(kind,**data):
        return {"kind":kind,"project_id":pid,"base_revision":n,"committed":False,**data}
    def no(reason):
        return packet("north_chat_no_action",reason=reason)
    if compound.recognizes(text):
        with lock:
            reader,head,ref=_source(root,pid,n)
        if n>=_MAX_ENTRIES or reader.used("divider-edit")>=MAX_DIVIDER_MOVES or reader.used("door-edit")>=door.LIMIT:
            return no("Both measured moves must be available for this preview. No edits saved.")
        try:
            changed,result=compound.model_review(text,head["model"],n)
            compound.check_native(reader,n,changed,result)
        except compound.CompoundRefused as exc:
            reason=str(exc)
            return no(reason if reason.endswith("No edits saved.") else reason.rstrip(".")+". No edits saved.")
        with lock:
            _,_,now=_source(root,pid,n)
            if ref!=now:raise InputError("The sealed source changed. Preview the latest project again.")
        return packet("north_chat_compound_review",result={**result,"source_sha256":ref["sha256"]})
    with lock:
        reader,head,ref=_source(root,pid,n)
        if endpoints:=compare_request(text,n):
            result=north_revision_compare.compare(reader,pid,*endpoints)
            return packet("north_chat_compare",result=result)
        if divider_slots is not None:divider_slots.replace(scope)
        if n>=_MAX_ENTRIES: return no("This project has reached its saved revision limit.")
        binding=(pid,n,ref["sha256"])
        # Classify even at a quota limit, so an otherwise valid door command
        # cannot ever fall through to a divider route or vice versa.
        try:
            measured=width_goal.resolve(text,head["model"],n)
        except width_goal.WidthRefused as exc:
            return no(str(exc))
        if measured is None:
            direct=divider_intent(text,{**head,"current_revision":n,"profile":"saved-north-split",
                                        "lineage_read_only":True},pid,n)
            named=door_intent(text,binding,binding,head["model"],door_remaining=1)
        else:
            direct=measured[0]
            named=None
        divider=direct.get("type")==DIVIDER_OP or direct.get("kind")=="clarification"
        if bool(named)==divider:
            return no("Use one exact named North divider or walk-door move, with whole millimetres and east or west. The exterior stays locked.")
        if named:
            if reader.used("door-edit")>=door.LIMIT: return no("The one saved North walk doorway move has already been used.")
            kind="door";op=named
        else:
            if reader.used("divider-edit")>=MAX_DIVIDER_MOVES: return no("No further saved North divider moves are available.")
            if direct.get("kind")=="clarification":
                detail=dict(direct)
                if (divider_slots is not None and detail.get("required") in (["unit"],["direction"])):
                    detail["clarification_token"]=divider_slots.open(scope,ref,text)
                return packet("north_chat_clarification",edit_kind="divider",result=detail)
            kind="divider";op=direct
    if kind=="door":
        result=door_save.preview(root,pid,{"operation":op},door_key,lock)
        review_kind,layers="five_room_door_preview",[door.HOST]
    else:
        result=divider_save.preview(root,pid,{"operation":op},divider_key,lock)
        review_kind,layers="five_room_divider_preview",[DIVIDER]
    with lock:
        _,_,now=_source(root,pid,n)
        if ref!=now:raise InputError("The sealed source changed. Preview the latest project again.")
    if (type(result) is not dict or result.get("kind")!=review_kind or result.get("project_id")!=pid or
        type(result.get("base_revision")) is not int or result["base_revision"]!=n or
        result.get("committed") is not False or result.get("operation")!=op or
        result.get("changed_layers")!=layers or not sha(result.get("review_token"))):
        raise InputError("The native review did not match the exact edit and source.")
    if measured is not None:
        try:
            width_goal.verify(measured[1],result)
        except width_goal.WidthRefused as exc:
            raise InputError(str(exc)) from None
        return packet("north_chat_preview",edit_kind=kind,result=result,width_goal=measured[1])
    return packet("north_chat_preview",edit_kind=kind,result=result)
