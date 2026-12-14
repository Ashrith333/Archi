"""One reviewed immutable U-only partition revision, no broader edit scope."""
import hashlib
import hmac
import re
import secrets
import time

from measured_l_app import InputError,encoded,mesh_data
from measured_l_geometry import Refusal as StepRefusal
from measured_l_v2_step_seal import sealed_step
from measured_l_v2_store import bundle,unpack,hash_bytes
from measured_u_partition_geometry import build,Refusal,LAYER

SCHEMA="measured_orthogonal_u_patio_partition_v1"
PROFILE="measured-v2-u-patio-one-freestanding-partition"

def recipe(pid,parent,base,part):
    try:
        solids,change=build(base["measurements"],part)
    except Refusal as e: raise InputError(str(e)) from None
    out={**base,"schema":SCHEMA,"revision":2,"parent_revision":1,
         "parent_sha256":parent,"id":pid,"partition":part,"change":change,
         "layers":[*base["layers"],LAYER],
         "capabilities":{**base["capabilities"],"plan_dxf":False,"history":True}}
    return out,solids

def read_r2(h,pid,base,parent):
    rec,artifacts=unpack(h.archive_read(pid+".r2.json"),{"step"})
    if rec.get("schema")!=SCHEMA: raise FileNotFoundError
    checked,shapes=recipe(pid,parent,base,rec.get("partition"))
    if rec!=checked: raise InputError("Saved U revision does not match its exact archived parent and partition.")
    return rec,shapes,artifacts

def r2_exists(h,pid):
    try: h.server.l_archive.entry_stat(pid+".r2.json")
    except FileNotFoundError: return False
    except ValueError as e: raise InputError(str(e)) from None
    return True

def tag(h,pid,nonce,parent,record):
    return hmac.new(h.server.l_signing_key,encoded([PROFILE,pid,nonce,parent,record]),hashlib.sha256).hexdigest()

def edit(h,pid,action,read_parent):
    h.guard_post()
    body=h.get_json(unique_keys=True,limit=8192)
    proposed=action=="propose"
    if type(body.get("revision")) is not int or body["revision"]!=1:
        return h.json({"error":"Only U revision 1 can propose one freestanding partition."},409)
    if set(body)!=({"revision","partition"} if proposed else {"revision","partition","ticket"}):
        raise InputError("Supply one manual partition and its exact signed ticket for cancel or save.")
    with h.server.l_lock:
        raw=h.archive_read(pid+".r1.json")
        base,_,_=read_parent(h,pid,raw=raw)
        parent=hash_bytes(raw)
        if r2_exists(h,pid):
            read_r2(h,pid,base,parent)
            return h.json({"error":"A U partition revision already exists. No changes were made.","revision":2},409)
        next_record,shapes=recipe(pid,parent,base,body["partition"])
        now=time.monotonic()
        leases=h.server.l_u_partition_reviews
        for key in [k for k,d in leases.items() if d<=now]: del leases[key]
        if proposed:
            if len(leases)>=128: raise InputError("U partition review limit reached. Cancel one pending review.")
            nonce=secrets.token_hex(16)
            leases[pid,nonce]=now+900
            return h.json({"kind":"u_freestanding_partition_review","id":pid,"revision":1,
                "committed":False,"review":next_record,"mesh":mesh_data(shapes),
                "ticket":{"nonce":nonce,"signature":tag(h,pid,nonce,parent,next_record)}})
        ticket=body["ticket"]
        if not isinstance(ticket,dict) or set(ticket)!={"nonce","signature"}:
            raise InputError("Supply the exact U partition review ticket.")
        nonce,sig=ticket["nonce"],ticket["signature"]
        if (not isinstance(nonce,str) or not re.fullmatch("[a-f0-9]{32}",nonce) or
            not isinstance(sig,str) or not re.fullmatch("[a-f0-9]{64}",sig) or (pid,nonce) not in leases or
            not hmac.compare_digest(sig,tag(h,pid,nonce,parent,next_record))):
            raise InputError("The U partition, parent revision or review ticket changed, expired or was canceled.")
        if action=="cancel":
            del leases[pid,nonce]
            return h.json({"cancelled":True})
        try:
            data=bundle(next_record,{"step":sealed_step(shapes,2)})
            # Every route uses create-only archives. A second process can seal a
            # competing R2 during generation, but cannot overwrite an R1 or R2.
            if h.archive_read(pid+".r1.json")!=raw:
                raise InputError("The original U archive no longer matches review.")
            published=h.server.l_archive.publish(pid+".r2.json",data)
        except (ValueError,StepRefusal) as e: raise InputError(str(e)) from None
        del leases[pid,nonce]
        if not published:
            return h.json({"error":"A U partition revision already exists. No changes were made.","revision":2},409)
        return h.json(next_record,201)
