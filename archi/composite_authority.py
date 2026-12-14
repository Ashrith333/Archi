"""Private terminal six-room directory authority. Not registered as an application route."""
from copy import deepcopy
from dataclasses import dataclass
import hmac
import os
from pathlib import Path
import re
import secrets
import tempfile
from time import monotonic

from courtyard_lineage import Entry, LineageError, Registry, matching_ref, ref, seals, strict_int
from courtyard_local_authority import (HEAD, PENDING, PENDING_PATH, MAX, Interrupted, atomic_record,
      committed_reference, exists, pointer_visibility, read_pointer, recover_locked, writer)
from intake import InputError
from north_split_adapter import Refused, json_bytes
from north_split_review import prepare as prepare_north
from north_split_save import fsync_dir, write_sync
from north_split_store import ASSETS, digest, parsed, raw
from project_library import _MAX_ENTRIES, _ASSET_LIMITS, _current, _directory, _read_regular, _root
from six_room_preview import audit, compose
from stage_assets import artifacts, reopen_checked
from six_north_move import move

FORMAT="archi-north-west-composite-save:v1"
PROFILE="courtyard-north-west-six-room.v1"
OP="courtyard_north_west_composite_save"
DOMAIN="archi-approval:north-west-composite-save:view-export-only:v1"
ACK="acknowledge_composite_view_export_only"
OPT="archi-six-consent-one-north:v1"
MOVED="archi-six-completed-one-north:v1"
SCHEMAS={FORMAT:PROFILE,OPT:"courtyard-six-one-north-eligible.v1",MOVED:"courtyard-six-one-north-complete.v1"}
OPS={FORMAT:OP,OPT:"consent_one_north_move",MOVED:"translate_six_north_divider"}
ACKS={FORMAT:ACK,OPT:"approve_six_room_with_one_north_edit",MOVED:"approve_exact_north_move"}
SCOPES={FORMAT:"terminal_view_export_only",OPT:"one_reviewed_north_move_available",MOVED:"final_north_move_view_export_only"}

def derive(base,prior,request,fmt):
    if fmt!=MOVED:
        graph,bodies,previous=preflight(base,request)
        return graph,bodies,previous,None
    try:
        graph,bodies,previous,receipt=move(base,*preflight(base,prior["request"]),request,prior["revision"])
        graph["base"]={"revision":prior["revision"],"sha256":digest(json_bytes(prior))}
        return graph,bodies,previous,receipt
    except (ValueError,TypeError,KeyError,RuntimeError) as exc:
        raise InputError(str(exc)) from exc

KEYS={"format","id","revision","previous","operation","request","model","source","policy","assets"}
ASSET_NAMES={**ASSETS}
REVIEW_PATTERN=re.compile(r"[0-9a-f]{112}")

class CommitOutcomeUnknown(RuntimeError):
    """A pointer transition was attempted; never blindly repeat the save."""

def source_ref(project,pid):
    pointer=_read_regular(project,"current",MAX)[0]
    if pointer.startswith(b"{"):return committed_reference(project,pid)
    n=_current(project)
    if not 1<=n<=_MAX_ENTRIES:raise LineageError("Invalid revision count.")
    return pointer_visibility(project,pid,ref(n,raw(project,n)[0]))

def preflight(parent,request):
    if type(request) is not dict or set(request)!={"north","west"} or any(type(x) is not dict for x in request.values()):
        raise InputError("Choose exact North and West measurements on the current locked four-room source.")
    base,packet=prepare_north(parent,request["north"])
    try:
        graph,bodies,prior=compose(parent,base,packet,request["west"])
    except (Refused,ValueError,TypeError,KeyError,RuntimeError) as e:
        raise InputError("The independently measured wings do not combine on this source.") from e
    return graph,bodies,prior

def sealed_model(graph,fmt=FORMAT):
    return {**graph,"schema":SCHEMAS[fmt]}

class CompositeRegistry(Registry):
    """Strict V1 prefix followed by at most one terminal composite."""
    saved=None
    def _entry(self,project,n):
        blob,_=raw(project,n)
        record=parsed(blob)
        fmt=record.get("format")
        if self.saved is not None and fmt!=MOVED:
            raise LineageError("A composite revision is terminal; successors are not supported.")
        if "format" not in record:
            old=super()._entry(project,n)
            if old.stage!="legacy":raise LineageError("Unexpected composite predecessor.")
            return old
        if (type(fmt) is not str or fmt not in SCHEMAS or set(record)!=KEYS or record["id"]!=self.pid
            or not strict_int(record["revision"],n) or n<2 or len(self._entries)!=n-1):
            raise LineageError("Invalid terminal composite record.")
        prior=self._entries[-1]
        if fmt==MOVED:
            if n<3 or prior.doc.get("format")!=OPT:raise LineageError("No opted-in North source.")
            installed(project,n-1,prior.doc)
        elif prior.stage!="legacy":raise LineageError("Expected locked four-room source.")
        if (not matching_ref(record["previous"],n-1,prior.raw)
            or record["policy"]!={"exterior_locked":True} or record["policy"]!=prior.doc["policy"]
            or record["source"]!=prior.doc["source"]
            or record["operation"]!={"type":OPS[fmt],"base_revision":n-1}):
            raise LineageError("Composite lineage does not match its locked predecessor.")
        seals(record,ASSET_NAMES)
        try:
            base=self._entries[-2].doc if fmt==MOVED else prior.doc
            graph,_,_,_=derive(base,prior.doc,record["request"],fmt)
        except (InputError,TypeError,ValueError,KeyError) as e:
            raise LineageError("Cannot derive the exact saved composite.") from e
        if json_bytes(sealed_model(graph,fmt))!=json_bytes(record["model"]):
            raise LineageError("Saved composite graph differs from the checked measurements.")
        self.saved=n
        return Entry(blob,SCHEMAS[fmt],"composite",record,record["assets"])

    def asset(self,n,name):
        item=self._at(n); limits=ASSET_NAMES if item.stage=="composite" else _ASSET_LIMITS
        if name not in limits:raise LineageError("The selected revision does not offer that asset.")
        with _root(self.root) as root,_directory(self.pid,root) as project:
            if source_ref(project,self.pid)[0]!=self.head_ref or raw(project,n)[0]!=item.raw:
                raise LineageError("Requested revision changed during archive read.")
            with _directory(f"revision-{n}",project) as folder:
                data,_=_read_regular(folder,name,limits[name])
        if item.stage=="composite" and digest(data)!=item.assets.get(name):
            raise LineageError("Composite asset seal mismatch.")
        return data

def exact_registry(root,pid):
    return CompositeRegistry(root,pid,committed_reference=source_ref)

def legacy_source(root,pid):
    author=exact_registry(root,pid)
    if author.saved is not None or author.latest>=_MAX_ENTRIES or author._at().stage!="legacy":
        raise InputError("Use the latest eligible four-room project, not a saved split.")
    return author

@dataclass(frozen=True)
class Record:
    pid:str
    before:dict
    packet:bytes
    shape:str
    until:float

class Leases:
    """Ephemeral and bounded. All callers use the same application lock."""
    def __init__(self,fmt=FORMAT):
        self.fmt=fmt
        self.key=secrets.token_bytes(32); self.rows={}
    def mac(self,nonce,r):
        return hmac.digest(self.key,json_bytes([DOMAIN,self.fmt,nonce,r.pid,r.before,r.packet.hex(),r.shape]),"sha256").hex()
    def open(self,pid,before,request,model):
        now=monotonic()
        for k in tuple(self.rows):
            if self.rows[k].until<=now:del self.rows[k]
        if len(self.rows)>=32:raise InputError("Too many pending composite reviews.")
        nonce=secrets.token_hex(24)
        row=Record(pid,deepcopy(before),json_bytes(request),digest(json_bytes(model)),now+180)
        self.rows[nonce]=row
        return nonce+self.mac(nonce,row)
    def lookup(self,token,pid):
        if type(token) is not str or not REVIEW_PATTERN.fullmatch(token):raise InputError("Prepare the exact composite Save first.")
        nonce=token[:48]; row=self.rows.get(nonce)
        if row is None or row.pid!=pid or not hmac.compare_digest(token[48:],self.mac(nonce,row)):
            raise InputError("Composite approval does not match this project or process.")
        if monotonic()>=row.until:
            self.rows.pop(nonce,None)
            raise InputError("Composite approval expired.")
        return row
    def cancel(self,token,pid):
        self.lookup(token,pid)
        del self.rows[token[:48]]
    def validate(self,token,pid,before,request,model):
        record=self.lookup(token,pid)
        if (before!=record.before or not hmac.compare_digest(json_bytes(request),record.packet)
            or not hmac.compare_digest(digest(json_bytes(model)),record.shape)):
            raise InputError("Composite approval no longer matches this source or draft.")
        return record

def eligible(root,pid,fmt):
    if fmt!=MOVED:
        r=legacy_source(root,pid)
        if fmt==OPT and r.latest+2>_MAX_ENTRIES:raise InputError("Insufficient revision capacity.")
        return r
    r=exact_registry(root,pid)
    if r.read().get("format")!=OPT or r.latest>=_MAX_ENTRIES:
        raise InputError("Only a newly opted-in six-room revision permits one North move.")
    with _root(root) as store,_directory(pid,store) as project:
        if exists(project,PENDING_PATH):raise InputError("Reopen after recovery.")
        installed(project,r.latest,r.read())
    return r

def measured(r,safe,fmt):
    head=r.read()
    base=r.read(r.latest-1) if fmt==MOVED else head
    if fmt==MOVED:
        _,bodies,_=preflight(base,head["request"])
        reopen_checked(r.asset(r.latest,"model.step"),bodies)
    graph,bodies,previous,receipt=derive(base,head,safe,fmt)
    return base,graph,bodies,previous,receipt or audit(graph,bodies,previous,base["model"])

def prepare(root,pid,request,lock,leases):
    safe=deepcopy(request)
    fmt=leases.fmt
    with lock:
        current=eligible(root,pid,fmt)
        _,graph,_,_,receipt=measured(current,safe,fmt)
        if eligible(root,pid,fmt).head_ref!=current.head_ref:raise InputError("Current source changed.")
        token=leases.open(pid,current.head_ref,safe,sealed_model(graph,fmt))
    return {"kind":"six_room_signed_review","committed":False,"project_id":pid,"base_revision":current.latest,
            "rooms":graph["rooms"],"approval":token,"receipt":receipt,"scope":SCOPES[fmt]}

def cancel(pid,token,lock,leases):
    with lock: leases.cancel(token,pid)
    return {"kind":"six_room_review_cancelled","committed":False}

def installed(project,n,record):
    with _directory(f"revision-{n}",project) as folder:
        if set(os.listdir(folder))!=set(ASSET_NAMES)|{"revision.json"}:
            raise LineageError("Installed composite inventory differs from its manifest.")
        for asset,limit in ASSET_NAMES.items():
            data,_=_read_regular(folder,asset,limit)
            if not data or digest(data)!=record["assets"][asset]:
                raise LineageError("Installed composite asset differs from its seal.")

def apply(root,pid,body,lock,leases,*,interrupt=None):
    """Contract: only the single app-owned writable store service may call this."""
    fmt=leases.fmt
    ack=ACKS[fmt]
    if type(body) is not dict or set(body)!={"draft","approval",ack} or body[ack] is not True:
        raise InputError("Explicitly approve the exact reviewed revision and scope.")
    safe=deepcopy(body["draft"]); token=body["approval"]
    with lock:
        lease=leases.lookup(token,pid)
        source=eligible(root,pid,fmt)
        if lease.before!=source.head_ref or lease.packet!=json_bytes(safe):
            raise InputError("Composite approval is stale or its draft changed.")
        n=source.latest+1; head=source.read()
        head,graph,bodies,prior,_=measured(source,safe,fmt)
        model=sealed_model(graph,fmt)
        leases.validate(token,pid,source.head_ref,safe,model)
        files,hashed,_=artifacts(graph,bodies,prior,head["model"],n)
    record={"format":fmt,"id":pid,"revision":n,"previous":source.head_ref,"assets":hashed,
            "policy":{"exterior_locked":True},"source":head["source"],"request":safe,"model":model,
            "operation":{"type":OPS[fmt],"base_revision":source.latest}}
    data=json_bytes(record); after=ref(n,data)
    def cut(point):
        if point==interrupt:raise Interrupted(point)
    root=Path(root)
    with tempfile.TemporaryDirectory(prefix=".composite-six-",dir=root) as tmp:
        work=Path(tmp)/"revision";work.mkdir(mode=0o700)
        for name,content in files.items():write_sync(work/name,content)
        write_sync(work/"revision.json",data)
        fsync_dir(work)
        with lock,writer(root,pid) as project:
            recover_locked(project,pid,read=source_ref)
            latest=eligible(root,pid,fmt)
            if latest.head_ref!=source.head_ref or exists(project,f"revision-{n}"):
                raise InputError("Composite source changed or is no longer eligible.")
            leases.validate(token,pid,latest.head_ref,safe,model)
            atomic_record(root/pid,project,PENDING_PATH,{"format":PENDING,"id":pid,"before":source.head_ref,"after":after})
            cut("after-pending")
            with _directory(Path(tmp)) as staged_parent:
                os.rename("revision",f"revision-{n}",src_dir_fd=staged_parent,dst_dir_fd=project)
                os.fsync(staged_parent)
                os.fsync(project)
            cut("after-install")
            try:
                found=latest._entry(project,n)
                if found.raw!=data:raise LineageError("Installed composite manifest changed.")
                installed(project,n,found.doc)
                leases.validate(token,pid,latest.head_ref,safe,model)
            except (ValueError,TypeError,KeyError):
                recover_locked(project,pid,read=source_ref)
                raise
            cut("before-pointer")
            try:
                atomic_record(root/pid,project,"current",{"format":HEAD,"id":pid,"committed":after})
            except OSError as exc:
                leases.rows.pop(token[:48],None)
                try: visible=source_ref(project,pid)[0]
                except (OSError,ValueError,TypeError,KeyError):visible=None
                if visible==source.head_ref:
                    raise InputError("Composite Save did not advance the project. Reopen it before a new review.") from exc
                raise CommitOutcomeUnknown("Save durability could not be confirmed. Reopen this project before trying again.") from exc
            leases.rows.pop(token[:48],None)
            cut("after-pointer")
            try:
                recover_locked(project,pid,read=source_ref)
            except (OSError,ValueError,KeyError,TypeError) as exc:
                # A durable pointer wins over a subsequent housekeeping error.
                try:
                    if read_pointer(project,pid)!=after or raw(project,n)[0]!=data:
                        raise LineageError("Cannot re-open committed composite.")
                    installed(project,n,record)
                except (OSError,ValueError,KeyError,TypeError):
                    raise CommitOutcomeUnknown("Save durability could not be confirmed. Reopen this project before trying again.") from exc
    return n
