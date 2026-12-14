"""Opt-in localhost measured-L v2; new separate store and one R2 edit."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from measured_l_app import MeasuredHandler, Server, PREFIX, encoded, reviewed, InputError, mesh_data
from measured_l_geometry import Refusal
from measured_l_v2_step_seal import sealed_step
from measured_l_plan_dxf import export_plan
from measured_l_interior_candidate import build, LAYER
from measured_l_v2_store import Archive, bundle, unpack, hash_bytes
import measured_u_v2_routes as patio

SCHEMA="measured_l_v2_partition"
PID=re.compile(r"[0-9a-f]{32}",re.ASCII)
SIGNATURE=re.compile(r"[0-9a-f]{64}",re.ASCII)
EXPERIMENT="/measured-l-v2"
LEASE=900


class V2Handler(MeasuredHandler):
    def archive_read(self,name):
        try:
            return self.server.l_archive.read(name)
        except ValueError as e:
            raise InputError(str(e)) from None

    def seal_r1(self,pid,record):
        shapes,_=reviewed(record["measurements"])
        try:
            step,plan=sealed_step(shapes,1),export_plan(record)
        except (Refusal,ValueError) as e:
            raise InputError(str(e)) from None
        return bundle(record,{"step":step,"plan-dxf":plan})

    def write_once(self,pid,record):
        # Reused by the existing reviewed create route. Don't regenerate an
        # archive just to acknowledge an idempotent retry.
        name=pid+".r1.json"
        try:
            self.compare_retry(pid,record)
            return False
        except FileNotFoundError:
            pass
        try:
            if self.server.l_archive.publish(name,self.seal_r1(pid,record)):
                return True
        except ValueError as e:
            raise InputError(str(e)) from None
        self.compare_retry(pid,record)
        return False

    def compare_retry(self,pid,record):
        old,_,_,_=self.read_r1(pid)
        if old!=record:
            raise InputError("The project was not sealed from these exact measurements.")

    def read_r1(self,pid):
        raw=self.archive_read(pid+".r1.json")
        record,assets=unpack(raw,{"step","plan-dxf"})
        if record.get("schema")==patio.SCHEMA: raise FileNotFoundError
        inputs=record.get("measurements")
        shapes,origin=reviewed(inputs)
        if record!={"id":pid,**self.contract(inputs,origin,record.get("dxf_source"))}:
            raise InputError("Invalid or incompatible measured-L R1 record.")
        return record,shapes,assets,hash_bytes(raw)

    def r2_recipe(self,pid,r1,parent,part):
        try:
            shapes,evidence=build(r1["measurements"],part)
        except Refusal as e:
            raise InputError(str(e)) from None
        record={"schema":SCHEMA,"id":pid,"revision":2,"parent_revision":1,
                "parent_sha256":parent,"exterior_locked":True,
                "measurements":r1["measurements"],"source_origin_mm":r1["source_origin_mm"],
                "inputs_sha256":r1["inputs_sha256"],"partition":part,"change":evidence,
                "layers":["shell_band","slab",LAYER]}
        if "dxf_source" in r1: record["dxf_source"]=r1["dxf_source"]
        return record,shapes

    def read_r2(self,pid,r1,parent):
        raw=self.archive_read(pid+".r2.json")
        record,assets=unpack(raw,{"step"})
        expected,shapes=self.r2_recipe(pid,r1,parent,record.get("partition"))
        if expected!=record:
            raise InputError("The L v2 revision does not match its exact R1 seal and partition.")
        return record,shapes,assets

    def r2_exists(self,pid):
        try:
            self.server.l_archive.entry_stat(pid+".r2.json")
            return True
        except FileNotFoundError:
            return False
        except ValueError as e:
            raise InputError(str(e)) from None

    def r2_token(self,pid,nonce,parent,record):
        return hmac.new(self.server.l_signing_key,encoded([EXPERIMENT,pid,nonce,parent,record]),
                        hashlib.sha256).hexdigest()

    def edit(self,pid,action):
        self.guard_post()
        body=self.get_json(unique_keys=True,limit=8192)
        is_preview=action=="propose"
        if set(body)!=({"revision","partition"} if is_preview else {"revision","partition","ticket"}):
            raise InputError("Supply the exact R1 partition and only its signed ticket for cancel or save.")
        if type(body["revision"]) is not int or body["revision"]!=1:
            return self.json({"error":"The only supported edit starts at archived revision 1."},409)
        with self.server.l_lock:
            base,_,_,parent=self.read_r1(pid)
            if self.r2_exists(pid):
                return self.json({"error":"A partition revision already exists. No changes were made.","revision":2},409)
            record,shapes=self.r2_recipe(pid,base,parent,body["partition"])
            now=time.monotonic()
            leases=self.server.l_edit_reviews
            for key in [k for k,until in leases.items() if until<=now]:
                del leases[key]
            if is_preview:
                if len(leases)>=128:
                    raise InputError("Review limit reached. Cancel a pending review.")
                nonce=secrets.token_hex(16)
                leases[(pid,nonce)]=now+LEASE
                return self.json({"kind":"measured_l_partition_review","id":pid,"revision":1,"committed":False,
                                  "review":record,"mesh":mesh_data(shapes),
                                  "ticket":{"nonce":nonce,"signature":self.r2_token(pid,nonce,parent,record)}})
            ticket=body["ticket"]
            if not isinstance(ticket,dict) or ticket.keys()!={"nonce","signature"}:
                raise InputError("Supply the exact reviewed revision ticket.")
            nonce,signature=ticket["nonce"],ticket["signature"]
            if (not isinstance(nonce,str) or not PID.fullmatch(nonce) or
                    not isinstance(signature,str) or not SIGNATURE.fullmatch(signature) or
                    (pid,nonce) not in leases or not hmac.compare_digest(signature,self.r2_token(pid,nonce,parent,record))):
                raise InputError("The partition review changed, was canceled, or expired.")
            if action=="cancel":
                del leases[(pid,nonce)]
                return self.json({"cancelled":True})
            try:
                published=self.server.l_archive.publish(pid+".r2.json",bundle(record,{"step":sealed_step(shapes,2)}))
            except (Refusal,ValueError) as e:
                raise InputError(str(e)) from None
            del leases[(pid,nonce)]
            if not published:
                return self.json({"error":"A partition revision already exists. No changes were made.","revision":2},409)
            return self.json(record,201)

    def dispatch(self,method):
        if self.headers.get("Host")!=f"127.0.0.1:{self.server.server_port}":
            return self.json({"error":"Use this exact 127.0.0.1 loopback address."},403)
        url=urlsplit(self.path)
        if url.query or not url.path.startswith(EXPERIMENT+"/"):
            raise FileNotFoundError
        path=url.path[len(EXPERIMENT):]
        if path.startswith("/patio/"):
            return patio.dispatch_u(self,method,path[len("/patio"):])
        if method=="GET" and (path in ("/workspace","/workspace/app.js","/workspace/style.css")
                               or re.fullmatch(r"/workspace/p/[0-9a-f]{32}",path)):
            self.no_get_body()
            # Explicitly serve only three local fixtures, never arbitrary file
            # names, uploaded source or anything from the archive directory.
            name,typ={
                "/workspace/app.js":("measured_l_v2_browser.js","application/javascript; charset=utf-8"),
                "/workspace/style.css":("l_shell_app.css","text/css; charset=utf-8"),
            }.get(path,("measured_l_v2_browser.html","text/html; charset=utf-8"))
            return self.send_bytes(Path(__file__).with_name(name).read_bytes(),typ,
                headers={"Referrer-Policy":"no-referrer"})
        if method=="POST" and path in ("/review","/create","/cancel"):
            # Use the exact existing measurement review and validation; no
            # legacy static routes or old store are reachable from this app.
            self.path=PREFIX+path
            return super().dispatch(method)
        if method=="POST" and (m:=re.fullmatch(r"/p/([0-9a-f]{32})/interior/(propose|apply|cancel)",path)):
            return self.edit(*m.groups())
        if method=="GET" and (m:=re.fullmatch(r"/p/([0-9a-f]{32})/(?:r/([12])/)?(model|mesh|step|plan-dxf|history)",path)):
            self.no_get_body()
            pid,revision,surface=m.groups()
            base,shapes,assets,parent=self.read_r1(pid)
            if surface=="history":
                if revision is not None: raise FileNotFoundError
                second=self.r2_exists(pid)
                if second: self.read_r2(pid,base,parent)
                return self.json({"id":pid,"current_revision":2 if second else 1,"revisions":[1,2] if second else [1]})
            rev=int(revision or (2 if self.r2_exists(pid) else 1))
            model=base
            if rev==2:
                model,shapes,assets=self.read_r2(pid,base,parent)
            if surface=="model": return self.json(model)
            if surface=="mesh": return self.json(mesh_data(shapes))
            if surface not in assets: raise FileNotFoundError
            typ="application/step" if surface=="step" else "application/dxf"
            suffix="step" if surface=="step" else "plan.dxf"
            return self.send_bytes(assets[surface],typ,
                 headers={"Content-Disposition":f'attachment; filename="measured-l-v2-r{rev}.{suffix}"'})
        raise FileNotFoundError


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,required=True,help="new private L v2 archive, not a v1 or standard store")
    parser.add_argument("--port",type=int,default=0)
    args=parser.parse_args()
    try:
        archive=Archive(args.data)
    except (ValueError,OSError) as e:
        parser.error(str(e))
    try:
        with Server(("127.0.0.1",args.port),V2Handler) as server:
            server.l_archive=archive
            server.l_signing_key=secrets.token_bytes(32)
            server.l_reviews={}
            server.l_edit_reviews={}
            server.l_u_reviews={}
            server.l_lock=threading.Lock()
            print(f"http://127.0.0.1:{server.server_port}",flush=True)
            server.serve_forever()
    finally:
        archive.close()


if __name__=="__main__": main()
