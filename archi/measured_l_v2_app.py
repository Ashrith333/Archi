"""Opt-in localhost measured-L v2; separate archive and two bounded interior revisions."""
from __future__ import annotations

if __name__ == "__main__":
    from store_lease import preflight_existing_store
    preflight_existing_store(experimental=True, shared=True)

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
from measured_l_v2_step_seal import reopen_verified_step, sealed_step
from measured_l_plan_dxf import export_plan
from measured_l_v2_derived_plan import export_derived_plan
from measured_l_interior_candidate import build, LAYER
from measured_l_v2_store import Archive, bundle, unpack, hash_bytes
import measured_u_v2_routes as patio
import measured_l_hosted_review as hosted
from l_dxf_annotation_check import check as annotation_check
from dxf_shell_review import MAX_BODY as DXF_MAX_BODY
from revision_diff import compare_revisions
from revision_section import compare_sections
from store_lease import writable_store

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
        return record,shapes,assets,hash_bytes(raw)

    def r3_recipe(self,pid,base,r2,parent,target):
        current=r2["partition"]
        if type(target) is not int or not 0<target<=100000 or target==current["centerline_mm"]:
            raise InputError("Enter a different whole-millimetre centerline within the measured shell.")
        moved={**current,"centerline_mm":target}
        try:
            shapes,evidence=build(base["measurements"],moved)
        except Refusal as e:
            raise InputError(str(e)) from None
        shift=target-current["centerline_mm"]
        expected=(current["end_mm"]-current["start_mm"])*current["height_mm"]*min(
            current["thickness_mm"],abs(shift))
        evidence.update(added_mm3=expected,removed_mm3=expected,
                        from_centerline_mm=current["centerline_mm"],to_centerline_mm=target,
                        delta_mm=shift,normal_axis="y" if current["axis"]=="x" else "x")
        record={**r2,"schema":"measured_l_v2_partition_move","id":pid,"revision":3,
                "parent_revision":2,"parent_sha256":parent,"partition":moved,"change":evidence}
        return record,shapes

    def read_r3(self,pid,base,r2,parent):
        raw=self.archive_read(pid+".r3.json")
        record,assets=unpack(raw,{"step"})
        part=record.get("partition")
        expected,shapes=self.r3_recipe(pid,base,r2,parent,part.get("centerline_mm") if isinstance(part,dict) else None)
        if expected!=record:
            raise InputError("The L v2 move does not match its exact R2 seal and partition.")
        return record,shapes,assets

    def revision_exists(self,pid,n):
        try:
            self.server.l_archive.entry_stat(pid+f".r{n}.json")
            return True
        except FileNotFoundError:
            return False
        except ValueError as e:
            raise InputError(str(e)) from None

    def latest(self,pid):
        second,third=(self.revision_exists(pid,n) for n in (2,3))
        if third and not second:
            # An independent process may have sealed R2 then R3 between the two
            # probes; recheck R2 to distinguish honest progress from an orphan.
            if not self.revision_exists(pid,2):
                raise InputError("Saved L v2 revision has no matching parent seal.")
        return 3 if third else 2 if second else 1

    def review_token(self,pid,nonce,parent,record):
        return hmac.new(self.server.l_signing_key,encoded([EXPERIMENT,pid,nonce,parent,record]),
                        hashlib.sha256).hexdigest()

    def edit(self,pid,action):
        self.guard_post()
        body=self.get_json(unique_keys=True,limit=8192)
        is_preview=action=="propose"
        revision=body.get("revision")
        if type(revision) is not int or revision not in (1,2):
            return self.json({"error":"Only the R1 partition and one subsequent R2 move are supported."},409)
        field="partition" if revision==1 else "centerline_mm"
        if set(body)!=({"revision",field} if is_preview else {"revision",field,"ticket"}):
            if revision==2 and set(body)==({"revision","partition"} if is_preview else {"revision","partition","ticket"}):
                return self.json({"error":"Only a centerline move, not a second partition, is supported at revision 2."},409)
            raise InputError("Supply the exact partition or new centerline and its ticket only for cancel or save.")
        with self.server.l_lock:
            base,_,_,parent=self.read_r1(pid)
            latest=self.latest(pid)
            if latest!=revision:
                return self.json({"error":"The saved revision changed. No changes were made.","revision":latest},409)
            if revision==1:
                record,shapes=self.r2_recipe(pid,base,parent,body[field])
            else:
                saved,prior_shapes,_,parent=self.read_r2(pid,base,parent)
                record,shapes=self.r3_recipe(pid,base,saved,parent,body[field])
            now=time.monotonic()
            leases=self.server.l_edit_reviews
            for key in [k for k,until in leases.items() if until<=now]:
                del leases[key]
            if is_preview:
                if len(leases)>=128:
                    raise InputError("Review limit reached. Cancel a pending review.")
                if revision==2: self.verify_move(record,prior_shapes,shapes)
                nonce=secrets.token_hex(16)
                leases[(pid,nonce)]=now+LEASE
                kind="measured_l_partition_review" if revision==1 else "measured_l_partition_move_review"
                return self.json({"kind":kind,"id":pid,"revision":revision,"committed":False,
                                  "review":record,"mesh":mesh_data(shapes),
                                  "ticket":{"nonce":nonce,"signature":self.review_token(pid,nonce,parent,record)}})
            ticket=body["ticket"]
            if not isinstance(ticket,dict) or ticket.keys()!={"nonce","signature"}:
                raise InputError("Supply the exact reviewed revision ticket.")
            nonce,signature=ticket["nonce"],ticket["signature"]
            if (not isinstance(nonce,str) or not PID.fullmatch(nonce) or
                    not isinstance(signature,str) or not SIGNATURE.fullmatch(signature) or
                    (pid,nonce) not in leases or not hmac.compare_digest(signature,self.review_token(pid,nonce,parent,record))):
                raise InputError("The partition review changed, was canceled, or expired.")
            if action=="cancel":
                del leases[(pid,nonce)]
                return self.json({"cancelled":True})
            if revision==2: self.verify_move(record,prior_shapes,shapes)
            next_rev=revision+1
            try:
                published=self.server.l_archive.publish(pid+f".r{next_rev}.json",
                         bundle(record,{"step":sealed_step(shapes,next_rev)}))
            except (Refusal,ValueError) as e:
                raise InputError(str(e)) from None
            del leases[(pid,nonce)]
            if not published:
                return self.json({"error":"The next revision already exists. No changes were made.","revision":next_rev},409)
            return self.json(record,201)

    @staticmethod
    def verify_move(record,before,after):
        result=compare_revisions(before,after,from_revision=2,to_revision=3)
        changed=[r for r in result["layers"] if r["status"]!="unchanged"]
        expected=record["change"]["added_mm3"]
        if (len(changed)!=1 or changed[0]["layer"]!=LAYER or changed[0]["status"]!="modified" or
                any(abs(changed[0][k]-expected)>.01 for k in ("added_mm3","removed_mm3"))):
            raise InputError("The kernel could not verify an exact lateral move of only the selected partition.")

    def compare_move_options(self,pid):
        """Read only exact geometry for two alternatives; never mint edit authority."""
        self.guard_post()
        body=self.get_json(unique_keys=True,limit=1024)
        if (set(body)!={"revision","normal_axis","centerlines_mm"} or
                type(body["revision"]) is not int or body["revision"]!=2 or
                body["normal_axis"] not in ("x","y")):
            raise InputError("Compare two whole-mm P01 centerlines on the current revision 2.")
        targets=body["centerlines_mm"]
        if (not isinstance(targets,list) or len(targets)!=2 or
                not all(type(x) is int and 0<x<=100000 for x in targets) or targets[0]==targets[1]):
            raise InputError("Choose two different positive whole-millimetre centerlines.")
        def stale(head):
            return self.json({"error":"The saved revision changed. Open current history; no comparison was saved.",
                              "revision":head},409)
        with self.server.l_lock:
            base,_,_,parent=self.read_r1(pid)
            head=self.latest(pid)
            if head!=2:
                return stale(head)
            saved,intended,files,seal=self.read_r2(pid,base,parent)
            part=saved["partition"]
            axis="y" if part["axis"]=="x" else "x"
            if body["normal_axis"]!=axis:
                raise InputError("Use the same normal model axis for both alternatives.")
            if part["centerline_mm"] in targets:
                raise InputError("Both alternatives must differ from the saved centerline.")
            try:
                before=reopen_verified_step(files["step"],intended,2)
            except (Refusal,RuntimeError,ValueError) as e:
                raise InputError("The sealed revision 2 STEP could not be verified.") from e
            options=[]
            for label,target in zip(("A","B"),targets):
                try:
                    record,shapes=self.r3_recipe(pid,base,saved,seal,target)
                    self.verify_move(record,before,shapes)
                except InputError as e:
                    raise InputError(f"Option {label} is not valid: {e} Neither option was saved.") from None
                change=record["change"]
                options.append({"centerline_mm":target,"delta_mm":change["delta_mm"],
                                "bounds_mm":change["bounds_mm"],"added_mm3":change["added_mm3"],
                                "removed_mm3":change["removed_mm3"]})
            head=self.latest(pid)
            if head!=2:
                return stale(head)
        return self.json({"kind":"measured_l_move_options","id":pid,"revision":2,
                          "revision_sha256":seal,"partition":"P01","normal_axis":axis,
                          "current_centerline_mm":part["centerline_mm"],"exterior_locked":True,
                          "committed":False,"options":options})

    def r2_r3_cut(self,pid):
        """Read only sealed L records and native assets. The cut is fixed at Z=500 mm."""
        self.no_get_body()
        with self.server.l_lock:
            base,_,_,parent=self.read_r1(pid)
            r2,intended2,files2,hash2=self.read_r2(pid,base,parent)
            r3,intended3,files3=self.read_r3(pid,base,r2,hash2)
            try:
                before=reopen_verified_step(files2["step"],intended2,2)
                after=reopen_verified_step(files3["step"],intended3,3)
            except (Refusal,RuntimeError,ValueError) as e:
                raise InputError("The sealed STEP pair could not be reopened and verified.") from e
            self.verify_move(r3,before,after)
            outcome=compare_sections(before,after,from_revision=2,to_revision=3,z_mm=500)
            changed=r3["change"]
            h=r2["partition"]["height_mm"]
            for side in ("added","removed"):
                if abs(outcome[side]["area_mm2"]*h-changed[side+"_mm3"])>.01:
                    raise InputError("The plan cut could not be reconciled with the saved partition volume.")
        return self.json({"kind":"measured_l_r2_r3_cut","id":pid,**outcome,
                          "exterior_locked_both":True,"layer":LAYER,
                          "from_centerline_mm":r2["partition"]["centerline_mm"],
                          "to_centerline_mm":r3["partition"]["centerline_mm"],
                          "normal_axis":changed["normal_axis"],"volume_units":"mm3",
                          "added_volume_mm3":changed["added_mm3"],"removed_volume_mm3":changed["removed_mm3"]})

    def hosted_partial(self,pid,action):
        """Source-bound review and one-use native download, without archive writes."""
        self.guard_post()
        body=self.get_json(unique_keys=True,limit=DXF_MAX_BODY)
        fields={"revision","dxf_base64"}
        if action!="inspect":
            fields|={"piece_indices","height_mm","door_height_mm"}
        if action=="step":
            fields.add("ticket")
        if body.keys()!=fields or type(body["revision"]) is not int or body["revision"]!=1:
            raise InputError("Supply only the exact reviewed DXF and the supported revision-1 selection fields.")
        with self.server.l_lock:
            base,original,assets,parent=self.read_r1(pid)
            if self.latest(pid)!=1:
                return self.json({"error":"This partial review is only available at the sealed R1 head."},409)
            if action=="inspect":
                options,witness=hosted.candidates(body["dxf_base64"],base)
                return self.json({"kind":"measured-l-hosted-evidence","committed":False,
                                  "revision":1,"source_sha256":witness["source_sha256"],
                                  "rectangles":list(options.values())})
            try:
                current=reopen_verified_step(assets["step"],original,1)
                shapes,evidence=hosted.preview(body,base,current)
            except (Refusal,RuntimeError) as e:
                raise InputError("The native partial review could not be verified.") from e
            now=time.monotonic()
            leases=self.server.l_hosted_reviews
            for key,until in list(leases.items()):
                if until<=now:
                    del leases[key]
            if action=="review":
                if len(leases)>=128:
                    raise InputError("Too many outstanding hosted-partition reviews.")
                nonce=secrets.token_hex(16)
                leases[pid,nonce]=now+LEASE
                return self.json({"kind":"measured-l-hosted-review","committed":False,"revision":1,
                                  "evidence":evidence,"mesh":mesh_data(shapes),
                                  "ticket":{"nonce":nonce,"signature":self.review_token(pid,nonce,parent,evidence)}})
            ticket=body["ticket"]
            if not isinstance(ticket,dict) or ticket.keys()!={"nonce","signature"}:
                raise InputError("Supply the latest exact hosted-partition review ticket.")
            nonce,signature=ticket["nonce"],ticket["signature"]
            if (not isinstance(nonce,str) or not PID.fullmatch(nonce) or
                    not isinstance(signature,str) or not SIGNATURE.fullmatch(signature) or
                    (pid,nonce) not in leases or not hmac.compare_digest(signature,self.review_token(pid,nonce,parent,evidence))):
                raise InputError("The hosted-partition review changed or expired.")
            try:
                native=sealed_step(shapes,1)
            except (Refusal,RuntimeError) as e:
                raise InputError("The partial STEP did not pass native readback.") from e
            del leases[pid,nonce]
            return self.send_bytes(native,"application/step",headers={
                "Content-Disposition":'attachment; filename="measured-l-partial-hosted-preview.step"',
                "Cache-Control":"no-store"})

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
        if method=="POST" and path=="/check-dxf-annotation-layer":
            self.guard_post()
            return self.json(annotation_check(self.get_json(unique_keys=True,limit=DXF_MAX_BODY)))
        if method=="POST" and path in ("/inspect-dxf","/review-dxf","/review","/create","/cancel"):
            # Use the exact existing measurement review and validation; no
            # legacy static routes or old store are reachable from this app.
            self.path=PREFIX+path
            return super().dispatch(method)
        if method=="POST" and (m:=re.fullmatch(r"/p/([0-9a-f]{32})/hosted-partial/(inspect|review|step)",path)):
            return self.hosted_partial(*m.groups())
        if method=="POST" and (m:=re.fullmatch(r"/p/([0-9a-f]{32})/interior/compare-options",path)):
            return self.compare_move_options(m.group(1))
        if method=="POST" and (m:=re.fullmatch(r"/p/([0-9a-f]{32})/interior/(propose|apply|cancel)",path)):
            return self.edit(*m.groups())
        if method=="GET" and (comparison:=re.fullmatch(r"/p/([0-9a-f]{32})/r2-r3-cut",path)):
            return self.r2_r3_cut(comparison.group(1))
        if method=="GET" and (derived:=re.fullmatch(r"/p/([0-9a-f]{32})/r/([23])/derived-plan-dxf",path)):
            self.no_get_body()
            pid,rev=derived.groups()
            base,_,_,parent=self.read_r1(pid)
            record,_,_,r2_hash=self.read_r2(pid,base,parent)
            if rev=="3": record,_,_=self.read_r3(pid,base,record,r2_hash)
            try: native=export_derived_plan(record)
            except (ValueError,Refusal) as e: raise InputError(str(e)) from None
            return self.send_bytes(native,"application/dxf",headers={
                "Content-Disposition":f'attachment; filename="measured-l-v2-r{rev}-derived-plan.dxf"'})
        if method=="GET" and (m:=re.fullmatch(r"/p/([0-9a-f]{32})/(?:r/([123])/)?(model|mesh|step|plan-dxf|history)",path)):
            self.no_get_body()
            pid,revision,surface=m.groups()
            base,shapes,assets,parent=self.read_r1(pid)
            if surface=="history":
                if revision is not None: raise FileNotFoundError
                head=self.latest(pid)
                if head>=2:
                    r2,_,_,hash2=self.read_r2(pid,base,parent)
                    if head==3: self.read_r3(pid,base,r2,hash2)
                return self.json({"id":pid,"current_revision":head,"revisions":list(range(1,head+1))})
            rev=int(revision or self.latest(pid))
            model=base
            if rev>=2:
                model,shapes,assets,hash2=self.read_r2(pid,base,parent)
                if rev==3: model,shapes,assets=self.read_r3(pid,base,model,hash2)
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
        with writable_store(args.data, experimental=True, shared=True) as leased:
            archive=Archive(leased)
            try:
                with Server(("127.0.0.1",args.port),V2Handler) as server:
                    server.l_archive=archive
                    server.l_signing_key=secrets.token_bytes(32)
                    server.l_reviews={}
                    server.l_edit_reviews={}
                    server.l_hosted_reviews={}
                    server.l_u_reviews={}
                    server.l_u_partition_reviews={}
                    server.l_lock=threading.Lock()
                    print(f"http://127.0.0.1:{server.server_port}",flush=True)
                    server.serve_forever()
            finally:
                archive.close()


    except (ValueError,OSError) as exc:
        parser.error(str(exc))

if __name__=="__main__": main()
