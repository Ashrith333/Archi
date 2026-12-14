"""Bounded explicit same-project divider edits of a sealed five-room split."""
import hmac
import json
import os
import secrets
import time
from pathlib import Path
import tempfile

from courtyard_lineage import LineageError,ref
from courtyard_local_authority import (HEAD,PENDING,PENDING_PATH,MAX,Interrupted,atomic_record,
                                       committed_reference,pointer_visibility,recover_locked,writer,exists)
from five_room_followon_store import (FORMAT,OP,MAX_DIVIDER_MOVES,FiveRoomRegistry,physical_operation,geometry)
from intake import InputError
from model import export_step,mesh_data,glb
from north_divider_move import shift
from north_divider_intent import answer as parse_north_divider
from north_split_adapter import DIVIDER,json_bytes
from north_split_save import plan_svg,verify_step,write_sync,fsync_dir
from north_split_store import ASSETS,digest,raw
from project_library import (_root,_directory,_current,_read_regular,_MAX_ENTRIES)
from section_view import cut_section

def source_reference(project,pid):
    """Only the signed transition can read an integer split as an authority seed."""
    data=_read_regular(project,"current",MAX)[0]
    if data.startswith(b"{"):return committed_reference(project,pid)
    n=_current(project)
    return pointer_visibility(project,pid,ref(n,raw(project,n)[0]))

def editable_head(root,pid):
    lineage=FiveRoomRegistry(root,pid,committed_reference=source_reference)
    if lineage._at().stage not in ("split","divider-edit") or lineage.latest>=_MAX_ENTRIES:
        raise InputError("Only the current sealed five-room graph supports this divider edit.")
    if not lineage._split or lineage.latest-lineage._split>=MAX_DIVIDER_MOVES:
        raise InputError(f"This five-room profile has reached its {MAX_DIVIDER_MOVES} saved divider moves.")
    return lineage

def exact_source(root,pid,operation):
    lineage=editable_head(root,pid)
    head=lineage._at()
    try:
        delta=physical_operation(operation,lineage.latest)
        model=shift(head.doc["model"],side="east" if delta>0 else "west",mm=abs(delta))
    except (LineageError,ValueError,TypeError) as exc:
        raise InputError(str(exc)) from None
    return lineage,model,delta

def approval(key,pid,operation,source):
    return hmac.digest(key,json_bytes(["five_room_divider_save_v1",pid,operation,source.head_ref]),"sha256").hex()

def proposed_native(lineage,model,delta):
    _,prior=geometry(lineage,lineage.latest)
    derived={**prior,DIVIDER:prior[DIVIDER].translate((delta,0,0))}
    cut=cut_section(derived,axis="z",coordinate_mm=1000,revision=lineage.latest)
    cut.pop("source_revision",None)
    cut.update(scope="unsaved_candidate",base_revision=lineage.latest)
    return {"graph":model,"section":cut},derived

class PendingSlots:
    """Bounded, one-use memory leases; never a Save credential or file."""
    def __init__(self):
        self.items={}
    def replace(self,scope):
        for k in tuple(self.items):
            if k==scope or self.items[k][0]<=time.monotonic(): del self.items[k]
    def open(self,scope,head_ref,instruction):
        if len(self.items)>=64:
            raise InputError("Too many pending questions. Cancel one or try again shortly.")
        token=secrets.token_hex(24)
        self.items[scope]=(time.monotonic()+180,token,head_ref,instruction)
        return token
    def take(self,scope,token):
        rec=self.items.get(scope)
        if (type(token) is not str or len(token)!=48 or
            any(c not in "0123456789abcdef" for c in token) or rec is None or
            not hmac.compare_digest(token,rec[1])):
            raise InputError("This clarification is no longer current. Start a new divider review.")
        del self.items[scope]
        if rec[0]<=time.monotonic():
            raise InputError("This clarification expired. Start a new divider review.")
        return rec[2:]

def preview(root,pid,body,key,lock,slots=None):
    if not isinstance(body,dict): raise InputError("Supply one exact divider move.")
    scope=(str(root),pid)
    with lock:
        expected=None
        fields=set(body)
        if slots is not None and fields=={"cancel_clarification"}:
            slots.take(scope,body["cancel_clarification"])
            return {"kind":"clarification_cancelled","committed":False}
        if slots is not None and fields=={"clarification_token","answer"}:
            expected,instruction=slots.take(scope,body["clarification_token"])
            source=editable_head(root,pid)
            if source.head_ref!=expected:
                raise InputError("The saved revision changed. Start a new divider review.")
            raw=body["answer"]
            if type(raw) is not str:
                raise InputError("Answer only the missing unit or direction.")
            head={**source.read(),"current_revision":source.latest,"profile":"saved-north-split","lineage_read_only":True}
            typed=parse_north_divider(instruction,head,pid,source.latest,slot_answer=raw)
            if typed.get("type")!=OP: return typed
            body={"operation":typed}
        else:
            if slots is not None: slots.replace(scope)
            if fields=={"instruction"}:
                source=editable_head(root,pid)
                head={**source.read(),"current_revision":source.latest,"profile":"saved-north-split","lineage_read_only":True}
                typed=parse_north_divider(body["instruction"],head,pid,source.latest)
                if typed.get("type")!=OP:
                    if (slots is not None and typed.get("kind")=="clarification" and
                            typed.get("required") in (["unit"],["direction"])):
                        typed["clarification_token"]=slots.open(scope,source.head_ref,body["instruction"])
                    return typed
                body={"operation":typed}
        if set(body)!={"operation"}:raise InputError("Supply one exact divider move.")
        operation=body["operation"]
        current,model,delta=exact_source(root,pid,operation)
        if expected is not None and expected!=current.head_ref:
            raise InputError("The saved revision changed. Start a new divider review.")
    result,solids=proposed_native(current,model,delta)
    with lock:
        current_again,_,_=exact_source(root,pid,operation)
        if current_again.head_ref!=current.head_ref:
            raise InputError("The original split changed. Review the current project.")
    return {"kind":"five_room_divider_preview","project_id":pid,"base_revision":current.latest,
            "committed":False,"operation":operation,"rooms":model["rooms"][-2:],
            "prior_rooms":current.read()["model"]["rooms"][-2:],
            "court":model["court"],"section":result["section"],
            "changed_layers":[DIVIDER],"review_token":approval(key,pid,operation,current)}

def stage_revision(pid,work,operation,source,model,delta):
    result,solids=proposed_native(source,model,delta)
    path=work/"model.step"
    export_step(solids,path)
    verify_step(solids,path)
    with path.open("rb") as stream:os.fsync(stream.fileno())
    mesh=mesh_data(solids)
    write_sync(work/"mesh.json",json.dumps(mesh,separators=(",",":"),allow_nan=False).encode())
    write_sync(work/"model.glb",glb(mesh))
    save_n=source.latest+1
    write_sync(work/"plan-z1000.svg",plan_svg(result,save_n))
    seals={}
    for name,max_bytes in ASSETS.items():
        asset=work/name
        if not 0<asset.stat().st_size<=max_bytes:
            raise InputError("A staged divider asset exceeds its supported size.")
        seals[name]=digest(asset.read_bytes())
    current=source._at().doc
    split_ref=ref(source._split,source._at(source._split).raw)
    envelope={"format":FORMAT,"id":pid,"revision":save_n,"previous":source.head_ref,"split":split_ref,
              "operation":operation,"source":current["source"],"policy":current["policy"],"model":model,"assets":seals}
    data=json_bytes(envelope)
    write_sync(work/"revision.json",data)
    fsync_dir(work)
    return ref(save_n,data)

def apply(root,pid,body,key,lock,*,interrupt=None):
    if set(body)!={"operation","review_token"}:
        raise InputError("Approve the exact separately reviewed divider move.")
    ticket=body["review_token"];operation=body["operation"]
    if type(ticket) is not str or len(ticket)!=64 or any(c not in "0123456789abcdef" for c in ticket):
        raise InputError("Review the exact divider move before approving.")
    with lock:
        source,model,delta=exact_source(root,pid,operation)
        if not hmac.compare_digest(ticket,approval(key,pid,operation,source)):
            raise InputError("This approval does not match the project, revision and reviewed move.")
    def cut(event):
        if interrupt==event:raise Interrupted(event)
    with tempfile.TemporaryDirectory(dir=root,prefix=".five-room-edit-") as temp:
        work=Path(temp)/"next";work.mkdir()
        after=stage_revision(pid,work,operation,source,model,delta)
        n=after["revision"]
        # Existing local service write fence and the cross-process publisher lock
        # serialize the compare-and-switch; no preactivation of integer R3.
        with lock,writer(root,pid) as folder:
            latest,_,_=exact_source(root,pid,operation)
            if latest.head_ref!=source.head_ref:
                raise InputError("The divider approval is stale. Reopen the current project.")
            recover_locked(folder,pid,read=source_reference)
            target=f"revision-{n}"
            if exists(folder,target):
                raise InputError("The next revision directory already exists. No overwrite was attempted.")
            before=source.head_ref
            atomic_record(root/pid,folder,PENDING_PATH,{"format":PENDING,"id":pid,"before":before,"after":after})
            cut("after-pending")
            os.rename(work,target,dst_dir_fd=folder)
            os.fsync(folder)
            cut("before-pointer")
            try:
                entry=latest._entry(folder,n)
                if ref(n,entry.raw)!=after:raise LineageError("The staged revision changed before publication.")
            except (ValueError,TypeError,KeyError):
                recover_locked(folder,pid,read=source_reference)
                raise
            try:
                atomic_record(root/pid,folder,"current",{"format":HEAD,"id":pid,"committed":after})
            except OSError:
                # Rename may already be committed even if the subsequent fsync failed;
                # never report a clean failure unless the old head is independently seen.
                live,_=source_reference(folder,pid)
                if live==before:
                    raise InputError("The move was not published; the original split is still current.") from None
                raise
            cut("after-pointer")
            recover_locked(folder,pid,read=source_reference)
    return n
