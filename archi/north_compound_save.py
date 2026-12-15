"""One independently signed and atomically published North compound revision."""
import hmac
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from courtyard_lineage import LineageError
from five_room_divider_save import source_reference,stage_native_revision,publish_native_revision
from five_room_followon_store import FiveRoomRegistry,QUOTAS
from intake import InputError
from north_split_adapter import GRAPH,NATIVE_STAGES,json_bytes
import north_compound_review as compound
from project_library import _MAX_ENTRIES

TOKEN=re.compile(r"[0-9a-f]{64}",re.ASCII)


def source(root,pid,n):
    try:
        current=FiveRoomRegistry(root,pid,committed_reference=source_reference)
        head=current._at()
        if (type(n) is not int or not 3<=n<_MAX_ENTRIES or current.latest!=n or not current._split
                or head.stage not in NATIVE_STAGES or head.schema!=GRAPH or
                head.doc["policy"]!={"exterior_locked":True} or head.doc["model"].get("exterior_locked") is not True):
            raise InputError("Open the latest locked North revision before reviewing both changes.")
        if any(current.used(k)>=quota for k,quota in QUOTAS.items()):
            raise InputError("Both the divider and doorway move must still be available.")
        return current
    except (LineageError,KeyError,TypeError) as exc:
        raise InputError("The saved compound source could not be verified.") from exc


def exact_source(root,pid,op):
    if not isinstance(op,dict):raise InputError("Approve one canonical combined North operation.")
    result=source(root,pid,op.get("base_revision"))
    try:
        changed,review=compound.replay(op,result._at().doc["model"],result.latest)
    except compound.CompoundRefused as exc:
        raise InputError(str(exc)) from None
    return result,changed,review


def approval(key,pid,op,current,changed,review):
    return hmac.digest(key,json_bytes(["five_room_north_compound_save_v1",pid,current.head_ref,op,changed,review]),"sha256").hex()


def prepare(root,pid,body,key,lock):
    if (type(body) is not dict or set(body)!={"base_revision","instruction"}
            or type(body["instruction"]) is not str or not 1<=len(body["instruction"])<=260
            or any(ord(c)<32 for c in body["instruction"])):
        raise InputError("Supply one exact width increase and doorway-centering sentence.")
    n=body["base_revision"]
    with lock:
        original=source(root,pid,n)
        try:
            op=compound.parse_operation(body["instruction"],original._at().doc["model"],n)
            changed,review=compound.replay(op,original._at().doc["model"],n)
        except compound.CompoundRefused as exc:
            raise InputError(str(exc)) from None
    try: compound.check_native(original,n,changed,review)
    except compound.CompoundRefused as exc:raise InputError(str(exc)) from None
    with lock:
        again,now,check=exact_source(root,pid,op)
        if again.head_ref!=original.head_ref or (now,check)!=(changed,review):
            raise InputError("The exact saved source changed before the combined review.")
    return {"kind":"north_compound_save_preview","committed":False,"project_id":pid,"base_revision":n,
            "operation":op,"review":{**review,"source_sha256":original.head_ref["sha256"]},
            "review_token":approval(key,pid,op,original,changed,review)}


def apply(root,pid,body,key,lock,*,interrupt=None):
    if (type(body) is not dict or set(body)!={"operation","review_token"}
            or type(body["review_token"]) is not str or not TOKEN.fullmatch(body["review_token"])):
        raise InputError("Approve the exact reviewed combined North change.")
    op=body["operation"]
    with lock:
        original,changed,review=exact_source(root,pid,op)
        if not hmac.compare_digest(body["review_token"],approval(key,pid,op,original,changed,review)):
            raise InputError("The combined approval does not match this project, revision and both verified changes.")
    try: result,bodies=compound.check_native(original,original.latest,changed,review)
    except compound.CompoundRefused as exc:raise InputError(str(exc)) from None
    with TemporaryDirectory(dir=root,prefix=".five-room-compound-") as temp:
        work=Path(temp)/"next";work.mkdir()
        after=stage_native_revision(pid,work,op,original,changed,result,bodies,compound.FORMAT)
        return publish_native_revision(root,pid,work,after,original,lock,
                                       lambda:exact_source(root,pid,op)[0],interrupt=interrupt)
