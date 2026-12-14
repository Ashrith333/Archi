"""Exactly one checked move from a sealed saved West split; same pointer and CAD gates."""
import hmac,json,os,re,tempfile
from pathlib import Path

from courtyard_lineage import LineageError,ref
from courtyard_local_authority import (HEAD,PENDING,PENDING_PATH,atomic_record,
                                      committed_reference,recover_locked,writer,exists)
from intake import InputError
from model import export_step,mesh_data,glb
from north_split_adapter import json_bytes
from north_split_save import verify_step,write_sync,fsync_dir
from north_split_store import ASSETS,digest
from section_view import cut_section
from west_split_review import derive,DIVIDER
from west_split_save import cold_open,WestRegistry,west_plan,MOVE_FORMAT
from west_divider_move import operation,shift
from project_library import _MAX_ENTRIES

def source(reader,typed):
    if reader.latest!=reader.west or reader.latest>=_MAX_ENTRIES:
        raise InputError("This West split has already used its one divider move.")
    current=reader.read()
    prior=reader.read(reader.west-1)
    delta=operation(typed,reader.latest)
    try: model=shift(current["model"],delta)
    except (ValueError,TypeError,KeyError) as exc:raise InputError(str(exc)) from None
    _,native=derive(prior,current["request"])
    native[DIVIDER]=native[DIVIDER].translate((0,delta,0))
    return model,native

def tag(key,pid,head,op):
    return hmac.digest(key,json_bytes(["west-divider-v1",pid,head,op]),"sha256").hex()

def preview(root,pid,body,key,lock):
    if type(body) is not dict or body.keys()!={"operation"}:
        raise InputError("Supply one explicit measured West divider move.")
    op=body["operation"]
    with lock:
        current=cold_open(root,pid);model,bodies=source(current,op)
    cut=cut_section(bodies,axis="z",coordinate_mm=1000,revision=current.latest)
    cut.pop("source_revision",None)
    cut.update(scope="unsaved_candidate",base_revision=current.latest)
    with lock:
        check=cold_open(root,pid)
        if check.head_ref!=current.head_ref:
            raise InputError("The exact West source changed. Open the current revision.")
    return {"kind":"west_divider_move_preview","project_id":pid,"base_revision":current.latest,
            "operation":op,"committed":False,"section":cut,"rooms":model["rooms"][-2:],
            "review_token":tag(key,pid,current.head_ref,op)}

def apply(root,pid,body,key,lock):
    if (type(body) is not dict or body.keys()!={"operation","review_token"}
        or type(body["review_token"]) is not str or not re.fullmatch(r"[0-9a-f]{64}",body["review_token"])):
        raise InputError("Approve the exact West divider move from Preview first.")
    op=body["operation"]
    with lock:
        incoming=cold_open(root,pid);model,bodies=source(incoming,op)
        if not hmac.compare_digest(body["review_token"],tag(key,pid,incoming.head_ref,op)):
            raise InputError("The approval does not match the selected West revision and measured shift.")
    n=incoming.latest+1
    with tempfile.TemporaryDirectory(dir=root,prefix=".west-divider-") as tmp:
        work=Path(tmp)/"complete";work.mkdir()
        path=work/"model.step";export_step(bodies,path);verify_step(bodies,path)
        with path.open("rb") as f:os.fsync(f.fileno())
        mesh=mesh_data(bodies)
        write_sync(work/"mesh.json",json.dumps(mesh,separators=(",",":"),allow_nan=False).encode())
        write_sync(work/"model.glb",glb(mesh))
        write_sync(work/"plan-z1000.svg",west_plan(model,bodies,n))
        seals={}
        for k,limit in ASSETS.items():
            asset=work/k
            if not 0<asset.stat().st_size<=limit:raise InputError("Native West divider export exceeds bounds.")
            seals[k]=digest(asset.read_bytes())
        before=incoming.head_ref
        old=incoming.read()
        row={"format":MOVE_FORMAT,"id":pid,"revision":n,"previous":before,"split":before,"operation":op,
             "source":old["source"],"policy":old["policy"],"model":model,"assets":seals}
        data=json_bytes(row);write_sync(work/"revision.json",data);fsync_dir(work)
        after=ref(n,data)
        with lock,writer(root,pid) as folder:
            recover_locked(folder,pid)
            registry=WestRegistry(root,pid,committed_reference=committed_reference)
            if registry.head_ref!=before or registry.latest!=registry.west or exists(folder,f"revision-{n}"):
                raise InputError("This West divider preview is stale or already saved.")
            atomic_record(root/pid,folder,PENDING_PATH,{"format":PENDING,"id":pid,"before":before,"after":after})
            os.rename(work,f"revision-{n}",dst_dir_fd=folder);os.fsync(folder)
            try:
                got=registry._entry(folder,n)
                if got.raw!=data:raise LineageError("Staged West move changed before save.")
            except (ValueError,TypeError,KeyError):
                recover_locked(folder,pid)
                raise
            atomic_record(root/pid,folder,"current",{"format":HEAD,"id":pid,"committed":after})
            recover_locked(folder,pid)
    return n
