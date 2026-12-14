"""Explicit U-patio profile within the measured v2 localhost listener."""
import hmac
import hashlib
from io import StringIO
import re
from pathlib import Path
import secrets
import time

import ezdxf
from measured_l_app import encoded, digest, InputError, mesh_data
from measured_l_geometry import Refusal as StepRefusal
from measured_l_v2_step_seal import sealed_step
from measured_l_v2_store import bundle, unpack, hash_bytes
import measured_u_partition_v2_routes as partition
from measured_u_patio_geometry import Refusal, shell, ortho_loop
import u_dxf_picker as picker

SCHEMA="measured_orthogonal_u_patio_v1"
PROFILE="measured-v2-explicit-u-patio"
MEASURES={"units","outer","inner","outer_closed","inner_closed","thickness","height","slab"}

def record_for(measures,pid=None,source=None):
    if not isinstance(measures,dict) or set(measures)!=MEASURES or measures["units"]!="mm":
        raise InputError("Supply the two explicitly closed eight-edge U contours and exact millimetre dimensions.")
    try:
        shapes,origin=shell(measures["outer"],measures["inner"],**{k:measures[k] for k in
            ("outer_closed","inner_closed","thickness","height","slab")})
    except Refusal as e: raise InputError(str(e)) from None
    clean={**measures,**{k:[list(p) for p in ortho_loop(measures[k],True)] for k in ("outer","inner")}}
    record={"schema":SCHEMA,"measurements":clean,"inputs_sha256":digest(clean),
        "source_origin_mm":list(origin),"revision":1,"exterior_locked":True,
        "layers":["wall_band","slab"],"capabilities":{"view_3d":True,"step":True,
        "plan_dxf":True,"write_geometry":False,"ifc":False,"history":False,"drawing_sheets":False}}
    if source is not None: record["dxf_source"]=picker.validate_provenance(source)
    if pid is not None: record["id"]=pid
    return record,shapes

def plan(record):
    m=record["measurements"]
    px,py=record["source_origin_mm"]
    d=ezdxf.new("R2018");d.units=4;d.header["$MEASUREMENT"]=1
    for role in ("outer","inner"):
        layer="ARCHI_U_"+role.upper()
        d.layers.new(layer)
        d.modelspace().add_lwpolyline([(x-px,y-py) for x,y in m[role]],close=True,dxfattribs={"layer":layer})
    out=StringIO();d.write(out)
    return out.getvalue().encode("ascii")

def read_u(h,pid,*,raw=None):
    if raw is None: raw=h.archive_read(pid+".r1.json")
    record,artifacts=unpack(raw,{"step","plan-dxf"})
    if record.get("schema")!=SCHEMA: raise FileNotFoundError
    expected,shapes=record_for(record.get("measurements"),pid,record.get("dxf_source"))
    if record!=expected:
        raise InputError("Invalid U-patio R1 record.")
    return record,shapes,artifacts

def token(h,nonce,record,raw):
    # Canonical record binds geometry; raw measures additionally bind exact selected
    # entry order and closure evidence, even when two choices describe same shape.
    return hmac.new(h.server.l_signing_key,encoded([PROFILE,nonce,record,raw]),hashlib.sha256).hexdigest()

def dispatch_u(h,method,path):
    if method=="GET" and (path in ("/workspace","/workspace/app.js") or
                          re.fullmatch(r"/workspace/p/[0-9a-f]{32}",path)):
        h.no_get_body()
        is_script=path=="/workspace/app.js"
        name,mime=("measured_u_v2_browser.js","application/javascript; charset=utf-8") if is_script else (
            "measured_u_v2_browser.html","text/html; charset=utf-8")
        return h.send_bytes(Path(__file__).with_name(name).read_bytes(),mime,headers={"Referrer-Policy":"no-referrer"})

    if method=="POST" and path in ("/inspect-dxf","/review","/review-dxf","/create","/cancel"):
        h.guard_post()
        body=h.get_json(unique_keys=True,limit=8192 if path=="/review" else picker.MAX_BODY)
        source=None
        if path=="/inspect-dxf":
            if set(body)!={"dxf_base64"}: raise InputError("Choose one ASCII DXF.")
            return h.json(picker.inspect_drawing(picker._bytes(body["dxf_base64"])))
        if path in ("/review","/review-dxf"):
            if path=="/review-dxf": raw,source=picker.recover(body)
            else: raw=body
            record,shapes=record_for(raw,source=source)
            nonce=secrets.token_hex(16)
            with h.server.l_lock:
                now=time.monotonic()
                leases=h.server.l_u_reviews
                for n in [n for n,v in leases.items() if v[0]<=now]: del leases[n]
                if len(leases)>=128: raise InputError("U review limit reached. Cancel a pending review.")
                leases[nonce]=(now+900,False)
            return h.json({"committed":False,"review":record,"mesh":mesh_data(shapes),
                "ticket":{"nonce":nonce,"signature":token(h,nonce,record,raw)}})
        if set(body) not in ({"measurements","ticket"},{"dxf","ticket"}) or not isinstance(body["ticket"],dict) or set(body["ticket"])!={"nonce","signature"}:
            raise InputError("Review these exact U measurements first.")
        if "dxf" in body: raw,source=picker.recover(body["dxf"])
        else:
            raw=body["measurements"]
            if int(h.headers["Content-Length"])>8192: raise InputError("The measured U recipe is too large.")
        record,shapes=record_for(raw,source=source)
        nonce,sig=body["ticket"]["nonce"],body["ticket"]["signature"]
        if (not isinstance(nonce,str) or not re.fullmatch("[0-9a-f]{32}",nonce)
            or not isinstance(sig,str) or not re.fullmatch("[0-9a-f]{64}",sig)
            or not hmac.compare_digest(sig,token(h,nonce,record,raw))):
            raise InputError("The U-patio review does not match these measurements.")
        with h.server.l_lock:
            l=h.server.l_u_reviews.get(nonce)
            if l is None or l[0]<=time.monotonic():
                raise InputError("The U-patio review is cancelled or expired.")
            if path=="/cancel":
                if l[1]: raise InputError("The U project is already saved.")
                del h.server.l_u_reviews[nonce]
                return h.json({"cancelled":True})
            pid=hashlib.sha256(encoded([PROFILE,nonce,sig])).hexdigest()[:32]
            record["id"]=pid
            try:
                earlier,_,_=read_u(h,pid)
                if earlier!=record: raise InputError("Saved U-patio revision does not match review.")
                return h.json(record,200)
            except FileNotFoundError:
                pass
            try:
                archived=bundle(record,{"step":sealed_step(shapes,1),"plan-dxf":plan(record)})
                new=h.server.l_archive.publish(pid+".r1.json",archived)
            except (ValueError,StepRefusal) as e: raise InputError(str(e)) from None
            if not new:
                earlier,_,_=read_u(h,pid)
                if earlier!=record: raise InputError("Saved U-patio revision does not match review.")
            h.server.l_u_reviews[nonce]=(l[0],True)
            return h.json(record,201 if new else 200)
    if method=="POST" and (p:=re.fullmatch(r"/p/([0-9a-f]{32})/interior/(propose|apply|cancel)",path)):
        return partition.edit(h,*p.groups(),read_u)
    if method=="GET" and (p:=re.fullmatch(r"/p/([0-9a-f]{32})/history",path)):
        h.no_get_body()
        pid=p.group(1)
        raw=h.archive_read(pid+".r1.json")
        base,_,_=read_u(h,pid,raw=raw)
        has_r2=partition.r2_exists(h,pid)
        if has_r2: partition.read_r2(h,pid,base,hash_bytes(raw))
        return h.json({"id":pid,"revisions":[1,2] if has_r2 else [1],"current_revision":2 if has_r2 else 1})
    m=re.fullmatch(r"/p/([0-9a-f]{32})/r/([12])/(model|mesh|step|plan-dxf)",path)
    if method=="GET" and m:
        h.no_get_body()
        pid,rev,kind=m.groups()
        raw=h.archive_read(pid+".r1.json")
        rec,shapes,assets=read_u(h,pid,raw=raw)
        if rev=="2": rec,shapes,assets=partition.read_r2(h,pid,rec,hash_bytes(raw))
        if kind=="model": return h.json(rec)
        if kind=="mesh": return h.json(mesh_data(shapes))
        if kind not in assets: raise FileNotFoundError
        mime,suffix=("application/step","step") if kind=="step" else ("application/dxf","plan.dxf")
        return h.send_bytes(assets[kind],mime,headers={"Content-Disposition":
             f'attachment; filename="measured-u-patio-r{rev}.{suffix}"'})
    raise FileNotFoundError
