"""Private POSIX consistency proof for one atomic, app-owned committed lineage reference."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import secrets
import stat

from courtyard_lineage import FORMAT,Registry,LineageError,ref,sha,matching_ref
from north_split_adapter import json_bytes
from north_split_save import write_sync
from north_split_store import raw,parsed,digest
from project_library import (_root,_directory,_current,_read_regular,_require_id,_owned,_MAX_ENTRIES)

HEAD="archi-local-lineage-head-v1"
PENDING="archi-local-lineage-pending-v1"
PENDING_PATH=".lineage-pending.json"
MAX=1024
class Interrupted(RuntimeError): pass

def exists(fd,name):
    try: os.stat(name,dir_fd=fd,follow_symlinks=False); return True
    except FileNotFoundError: return False

def endpoint(v):
    return (type(v) is dict and set(v)=={"revision","sha256"} and type(v["revision"]) is int
            and 1<=v["revision"]<=_MAX_ENTRIES and sha(v["sha256"]))

def read_pointer(project,pid):
    pointer=parsed(_read_regular(project,"current",MAX)[0])
    if (set(pointer)!={"format","id","committed"} or pointer["format"]!=HEAD or pointer["id"]!=pid
        or not endpoint(pointer["committed"])):
        raise LineageError("Invalid committed lineage reference.")
    return pointer["committed"]

def read_pending(project,pid):
    if not exists(project,PENDING_PATH):return None
    pending=parsed(_read_regular(project,PENDING_PATH,MAX)[0])
    if (set(pending)!={"format","id","before","after"} or pending["format"]!=PENDING or pending["id"]!=pid
        or not endpoint(pending["before"]) or not endpoint(pending["after"])
        or pending["after"]["revision"]!=pending["before"]["revision"]+1):
        raise LineageError("Invalid prepared lineage transaction.")
    return pending

def committed_reference(project,pid):
    return pointer_visibility(project,pid,read_pointer(project,pid))

def pointer_visibility(project,pid,current):
    n=current["revision"]
    if not matching_ref(current,n,raw(project,n)[0]):
        raise LineageError("Committed reference and manifest differ.")
    pending=read_pending(project,pid)
    next_folder=None
    if pending is not None:
        before,after=pending["before"],pending["after"]
        m=after["revision"]
        if current==before:
            if exists(project,f"revision-{m}"):
                if not matching_ref(after,m,raw(project,m)[0]):
                    raise LineageError("Unpublished directory does not match its pending transaction.")
                # This is prepared only; never expose it as a saved version.
                next_folder=m
        elif current!=after:
            raise LineageError("Pending transaction is not for the committed head.")
    return current,next_folder

def _registry(root,pid):
    return Registry(root,pid,committed_reference=committed_reference)

def registry(root,pid):
    # One coherent snapshot relative to cooperating publishers/recovery.
    with writer(root,pid,exclusive=False):
        return _registry(root,pid)

@contextmanager
def writer(root,pid,*,exclusive=True):
    _require_id(pid)
    with _root(root) as store,_directory(pid,store) as project:
        flags=(os.O_RDWR|os.O_CREAT if exclusive else os.O_RDONLY)|os.O_NOFOLLOW|os.O_CLOEXEC
        fd=os.open(".lineage-writer.lock",flags,0o600,dir_fd=project)
        try:
            s=os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or not _owned(s) or s.st_nlink!=1:
                raise LineageError("Unsafe lineage writer lock.")
            fcntl.flock(fd,fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            yield project
        finally:
            os.close(fd)

def atomic_record(directory,project,name,payload):
    # Temp file created within this project filesystem; never follows an existing symlink.
    temporary=".lineage-record-"+secrets.token_hex(16)
    try:
        write_sync(directory/temporary,json_bytes(payload))
        os.replace(temporary,name,src_dir_fd=project,dst_dir_fd=project)
        os.fsync(project)
    finally:
        if exists(project,temporary): os.unlink(temporary,dir_fd=project)

def activate(root,pid,expected):
    """Explicit maintenance cutover; all legacy serving processes must first be stopped."""
    with writer(root,pid) as project:
        before=_current(project)  # integer current only; no reactivation or implicit migration
        if not matching_ref(expected,before,raw(project,before)[0]):
            raise LineageError("The frozen pre-cutover source does not match.")
        legacy=Registry(root,pid)
        if legacy.history()[-1]["stage"]!="split":
            raise LineageError("Activate from a complete signed split only.")
        atomic_record(root/pid,project,"current",{"format":HEAD,"id":pid,"committed":expected})

def recover_locked(project,pid,*,read=committed_reference):
    current,hidden=read(project,pid)
    pending=read_pending(project,pid)
    if pending is None:return "clean"
    if current==pending["before"]:
        if hidden is not None:
            # Move only a byte-verified orphan to a private quarantine.
            # Never automatically promote or delete it.
            quarantine=f".lineage-aborted-{hidden}-{secrets.token_hex(12)}"
            os.rename(f"revision-{hidden}",quarantine,src_dir_fd=project,dst_dir_fd=project)
            os.fsync(project)
        outcome="old-kept"
    else:
        outcome="new-kept"
    os.unlink(PENDING_PATH,dir_fd=project)
    os.fsync(project)
    return outcome

def recover(root,pid):
    with writer(root,pid) as project:return recover_locked(project,pid)

def publish(root,pid,expected,prepared,*,interrupt=None):
    """Private strategy only: caller constructed full validated artifacts offline."""
    def cut(point):
        if interrupt==point:raise Interrupted(point)
    with writer(root,pid) as project:
        recover_locked(project,pid)
        source=_registry(root,pid)
        if source.head_ref!=expected:
            raise LineageError("The prepared edit no longer matches the current revision.")
        n=expected["revision"]+1
        if n>_MAX_ENTRIES or exists(project,f"revision-{n}"):
            raise LineageError("Cannot safely allocate the next revision.")
        STAGED_MAX=256*1024
        with _directory(Path(prepared)) as folder:
            staged,_=_read_regular(folder,"revision.json",STAGED_MAX)
            envelope=parsed(staged)
            if envelope.get("format")!=FORMAT or envelope.get("revision")!=n:
                raise LineageError("Prepared revision is not an editable lineage envelope.")
            formats={"revision.json":STAGED_MAX,"model.step":64*1024**2,"model.glb":32*1024**2,"mesh.json":16*1024**2}
            if set(os.listdir(folder))!=set(formats):
                raise LineageError("Unexpected prepared files.")
            for name,size in formats.items():
                data,_=_read_regular(folder,name,size)
                if name!="revision.json" and envelope.get("assets",{}).get(name)!=digest(data):
                    raise LineageError("Prepared asset does not match its declared seal.")
                f=os.open(name,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=folder)
                try:os.fsync(f)
                finally:os.close(f)
            os.fsync(folder)
        after=ref(n,staged)
        pending={"format":PENDING,"id":pid,"before":expected,"after":after}
        atomic_record(root/pid,project,PENDING_PATH,pending)
        cut("after-pending")
        os.rename(prepared,f"revision-{n}",dst_dir_fd=project)
        os.fsync(project)
        cut("before-pointer")
        # Validate exact wrapped next revision in place before publishing it.
        try:
            next_entry=source._entry(project,n)
            if next_entry.raw!=staged:
                raise LineageError("Prepared record changed during validation.")
        except (ValueError,KeyError,TypeError):
            recover_locked(project,pid)
            raise
        atomic_record(root/pid,project,"current",{"format":HEAD,"id":pid,"committed":after})
        cut("after-pointer")
        recover_locked(project,pid)
        return after
