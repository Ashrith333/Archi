"""Optional revision-pinned labels in a separate private local-store namespace."""
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import hmac
import json
import os
import re
import secrets
import unicodedata

from courtyard_lineage import LineageError
from five_room_followon_store import FiveRoomRegistry
from five_room_divider_save import source_reference
from intake import InputError
from north_split_adapter import GRAPH
from project_library import _directory, _pairs, _read_regular, _require_id, _root, _MAX_ENTRIES, _BadRecord

BUCKET=".archi-north-milestones-v1"
SCHEMA="archi-north-milestone-v1"
VERSION=re.compile(r"[a-f0-9]{32}",re.ASCII)
PIN=re.compile(r"[a-f0-9]{64}",re.ASCII)


class StaleMilestone(ValueError):
    """The observed metadata version or saved snapshot no longer matches."""


def bounded(value,minimum,maximum):
    if (type(value) is not str or not minimum<=len(value)<=maximum or value.strip()!=value
            or any(unicodedata.category(char).startswith("C") for char in value)):
        raise InputError("Use plain bounded milestone text without control characters or leading/trailing spaces.")
    return value


def milestone(value):
    if value is None:
        return None
    if type(value) is not dict or value.keys()!={"title","rationale"}:
        raise InputError("Supply a milestone title and rationale.")
    return {"title":bounded(value["title"],1,72),"rationale":bounded(value["rationale"],0,240)}


def query(body):
    if type(body) is not dict or body.keys()!={"revision","pin","version","milestone"}:
        raise InputError("Supply a saved revision, exact pin, observed version, and milestone or null.")
    n,pin,version=body["revision"],body["pin"],body["version"]
    if (type(n) is not int or not 3<=n<=_MAX_ENTRIES or type(pin) is not str or not PIN.fullmatch(pin)
            or version is not None and (type(version) is not str or not VERSION.fullmatch(version))):
        raise InputError("Invalid milestone revision, pin, or version.")
    return n,pin,version,milestone(body["milestone"])


@contextmanager
def _bucket(root,*,create=False):
    with _root(root) as store:
        try:
            os.stat(BUCKET,dir_fd=store,follow_symlinks=False)
        except FileNotFoundError:
            if not create:
                yield None
                return
            try:
                os.mkdir(BUCKET,mode=0o700,dir_fd=store)
                os.fsync(store)
            except FileExistsError:
                pass
        with _directory(BUCKET,store) as folder:
            if os.fstat(folder).st_mode & 0o077:
                raise _BadRecord("Milestone directory is not private.")
            fcntl.flock(folder,fcntl.LOCK_EX if create else fcntl.LOCK_SH)
            yield folder


def _read(folder,pid,n,pin):
    if folder is None:
        return None,None
    name=f"{pid}-r{n}.json"
    try:
        st=os.stat(name,dir_fd=folder,follow_symlinks=False)
    except FileNotFoundError:
        return None,None
    if st.st_mode & 0o077:
        raise _BadRecord("Milestone file is not private.")
    raw,_=_read_regular(folder,name,4096)
    record=json.loads(raw.decode("utf-8"),object_pairs_hook=_pairs)
    if (type(record) is not dict or record.keys()!={"schema","id","revision","pin","version","milestone"}
            or record["schema"]!=SCHEMA or record["id"]!=pid or type(record["revision"]) is not int
            or record["revision"]!=n or record["pin"]!=pin or type(record["version"]) is not str
            or not VERSION.fullmatch(record["version"])):
        raise _BadRecord("Invalid pinned milestone record.")
    return milestone(record["milestone"]),record["version"]


def _registry(root,pid):
    _require_id(pid)
    try:
        reader=FiveRoomRegistry(root,pid,committed_reference=source_reference)
        if not reader._split:
            raise LineageError("No native North split.")
        return reader
    except (LineageError,_BadRecord,KeyError,TypeError) as exc:
        raise InputError("Open a saved five-room North project to use local milestones.") from exc


def _pin(reader,n):
    if not reader._split<=n<=reader.latest:
        raise InputError("Choose a saved revision from the five-room North split onward.")
    row=reader._at(n)
    if (row.schema!=GRAPH or row.stage not in ("split","divider-edit","door-edit")
            or row.doc["id"]!=reader.pid or row.doc["revision"]!=n):
        raise InputError("The selected revision does not belong to the verified North project.")
    return sha256(row.raw).hexdigest()


def _row(pid,n,pin,available,value,version):
    return {"revision":n,"pin":pin,"available":available,"milestone":value,"version":version,
            "open_url":f"/?project={pid}&revision={n}"}


_bad=(ValueError,OSError,RecursionError,InputError)


def listing(root,pid,lock):
    with lock:
        reader=_registry(root,pid)
        pins=[(n,_pin(reader,n)) for n in range(reader.latest,reader._split-1,-1)]
        result=[]
        try:
            with _bucket(root) as folder:
                for n,pin in pins:
                    try:
                        value,version=_read(folder,pid,n,pin)
                        result.append(_row(pid,n,pin,True,value,version))
                    except _bad:
                        result.append(_row(pid,n,pin,False,None,None))
        except _bad:
            result=[_row(pid,n,pin,False,None,None) for n,pin in pins]
        return {"project_id":pid,"current_revision":reader.latest,"revisions":result}


def update(root,pid,body,lock):
    n,provided,expected,value=query(body)
    with lock:
        reader=_registry(root,pid)
        pin=_pin(reader,n)
        if not hmac.compare_digest(provided,pin):
            raise StaleMilestone("This is not the exact saved revision. Reopen History before saving.")
        try:
            # If nothing exists and no mutation is wanted, leave even the optional namespace absent.
            with _bucket(root) as folder:
                previous,version=_read(folder,pid,n,pin)
                if version!=expected:
                    raise StaleMilestone("That milestone changed in another tab. Reopen History before saving.")
                if previous==value:
                    return {"project_id":pid,"current_revision":reader.latest,"row":_row(pid,n,pin,True,value,version)}
            with _bucket(root,create=True) as folder:
                previous,version=_read(folder,pid,n,pin)
                if version!=expected:
                    raise StaleMilestone("That milestone changed in another tab. Reopen History before saving.")
                if previous!=value:
                    version=secrets.token_hex(16)
                    # A checked tombstone prevents stale anonymous creation after Remove.
                    data={"schema":SCHEMA,"id":pid,"revision":n,"pin":pin,"version":version,"milestone":value}
                    name,temp=f"{pid}-r{n}.json",".milestone-"+version
                    raw=(json.dumps(data,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(",",":"))+"\n").encode("utf-8")
                    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600,dir_fd=folder)
                    try:
                        with os.fdopen(fd,"wb") as f:
                            f.write(raw)
                            f.flush()
                            os.fsync(f.fileno())
                        os.replace(temp,name,src_dir_fd=folder,dst_dir_fd=folder)
                        os.fsync(folder)
                    finally:
                        try: os.unlink(temp,dir_fd=folder)
                        except FileNotFoundError: pass
                return {"project_id":pid,"current_revision":reader.latest,"row":_row(pid,n,pin,True,value,version)}
        except StaleMilestone:
            raise
        except _bad as exc:
            raise InputError("Local milestone metadata is unavailable or could not be safely saved. Native history is unchanged.") from exc
