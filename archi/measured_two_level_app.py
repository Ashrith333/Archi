"""Opt-in locked, measured two-level shell. Only start on loopback with a separate store."""
if __name__ == "__main__":
    from store_lease import preflight_existing_store
    preflight_existing_store(experimental=True)

import argparse
import base64
import binascii
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import threading
import stat
import tempfile
import time
from urllib.parse import urlsplit

from app import InputError, Server
from measured_l_app import MeasuredHandler, encoded
from measured_two_level_geometry import solids, step, readback, MEASURED
import measured_two_level_ifc as measured_ifc
from measured_two_level_ifc_review import MAX_BYTES as MAX_IFC, read_for_review, ifc_intake_available
from store_lease import writable_store

PREFIX = "/two-level-shell"
SCHEMA = MEASURED["profile"]
LIMIT = 8192
IFC_BODY_LIMIT=((MAX_IFC+2)//3)*4+LIMIT
CAPABILITIES = {"step": True, "edit": False, "inferred_levels": False,
                "stair": False, "rooms": False, "ifc": False, "dxf": False, "pdf": False}

def shell(measurements):
    try:
        return solids(measurements)
    except ValueError as exc:
        raise InputError(str(exc)) from None

def local_bytes(path):
    """Bound and read one owner-controlled file without following symlinks."""
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
        try:
            st=os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid()
                or st.st_mode&0o077 or not 0<st.st_size<=LIMIT):
                raise InputError("Unsafe or invalid saved two-level file.")
            with os.fdopen(os.dup(fd),"rb") as stream:
                raw=stream.read(LIMIT+1)
            if len(raw)!=st.st_size or len(raw)>LIMIT:
                raise InputError("Saved two-level file changed or exceeds the size limit.")
            return raw
        finally: os.close(fd)
    except FileNotFoundError:
        raise
    except OSError:
        raise InputError("Could not safely read saved two-level file.") from None

def local_record(path):
    def unique(pairs):
        row={}
        for k,v in pairs:
            if k in row: raise ValueError("Duplicate key")
            row[k]=v
        return row
    def invalid_constant(_):
        raise ValueError("Invalid constant")
    try:
        doc=json.loads(local_bytes(path).decode("utf-8"),object_pairs_hook=unique,parse_constant=invalid_constant,parse_float=invalid_constant)
        if not isinstance(doc,dict): raise ValueError("Invalid saved shape")
        return doc
    except (UnicodeError,ValueError,RecursionError):
        raise InputError("Saved two-level record is malformed.") from None

class TwoLevelHandler(MeasuredHandler):
    def write_once(self,pid,record):
        target=self.server.l_data/(pid+".json")
        payload=encoded(record)
        fd,tmp=tempfile.mkstemp(prefix=".measured-",dir=self.server.l_data)
        try:
            with os.fdopen(fd,"wb") as out:
                out.write(payload);out.flush();os.fsync(out.fileno())
            try: os.link(tmp,target)
            except FileExistsError:
                if local_bytes(target)!=payload:
                    raise InputError("Saved project does not match the exact reviewed record.")
                return False
            fd=os.open(self.server.l_data,os.O_DIRECTORY)
            try: os.fsync(fd)
            finally: os.close(fd)
            return True
        finally: os.unlink(tmp)

    def ticket(self, nonce, measurements, source_hash=None):
        signed=[PREFIX,nonce,measurements]
        if source_hash is not None: signed.extend(("ifc-recover-v1",source_hash))
        return hmac.new(self.server.review_key,encoded(signed),hashlib.sha256).hexdigest()

    def recover_ifc(self, payload):
        if not isinstance(payload,str) or not 0<len(payload)<=((MAX_IFC+2)//3)*4:
            raise InputError("Choose a bounded IFC4 file, at most 256 KiB.")
        try: raw=base64.b64decode(payload,validate=True)
        except (ValueError,binascii.Error): raise InputError("Could not decode the selected IFC4 file.") from None
        item=read_for_review(raw)
        return item["profile"],hashlib.sha256(raw).hexdigest()

    def record(self, pid, measurements):
        return {"id":pid, "schema":SCHEMA, "revision":1,"exterior_locked":True,
                "measurements":measurements, "inputs_sha256":hashlib.sha256(encoded(measurements)).hexdigest(),
                "capabilities":CAPABILITIES}

    def response_record(self, doc):
        # Capabilities reflect this running installation; the persisted v1 record and checksum remain identical.
        return {**doc,"capabilities":{**CAPABILITIES,"ifc":bool(doc["id"] and measured_ifc.available())}}

    def dispatch(self, method):
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}':
            raise InputError('Use this loopback workspace directly.')
        url = urlsplit(self.path)
        if url.query or (url.path!=PREFIX and not url.path.startswith(PREFIX+"/")):
            raise FileNotFoundError
        path = url.path[len(PREFIX):]
        if method=="GET":
            if path=="/features": return self.json({"ifc_recover":ifc_intake_available()})
            if path in ("","/","/app.js","/style.css") or re.fullmatch(r"/p/[a-f0-9]{32}",path):
                filename,ctype={"/app.js":("two_level_shell_app.js","application/javascript"),"/style.css":("two_level_shell_app.css","text/css")}.get(path,("two_level_shell_app.html","text/html"))
                return self.send_bytes(Path(__file__).with_name(filename).read_bytes(),ctype+"; charset=utf-8")
            m=re.fullmatch(r"/p/([a-f0-9]{32})/(model|step|ifc)",path)
            if m:
                pid,kind=m.groups()
                doc=local_record(self.server.l_data/(pid+".json"))
                if not isinstance(doc,dict) or encoded(doc)!=encoded(self.record(pid,doc.get("measurements"))):
                    raise InputError("Saved project record is invalid.")
                shapes=shell(doc["measurements"])
                if kind=="model": return self.json(self.response_record(doc))
                if kind=="ifc":
                    if not measured_ifc.available(): raise FileNotFoundError
                    data=measured_ifc.export_ifc(doc["measurements"],project_id=pid)
                    return self.send_bytes(data,"application/x-step",headers={
                        "Content-Disposition":'attachment; filename="measured-two-level-r1.ifc"'})
                data=step(shapes)
                if len(readback(data))!=len(shapes): raise InputError("Native STEP count verification failed.")
                return self.send_bytes(data,"application/step",headers={
                    "Content-Disposition":'attachment; filename="measured-two-level-r1.step"'})
        routes=("/review","/cancel","/create","/review-ifc","/cancel-ifc","/create-ifc")
        if method=="POST" and path in routes:
            self.guard_post()
            from_ifc=path.endswith("-ifc")
            if from_ifc and not ifc_intake_available(): raise FileNotFoundError
            source_hash=None
            body=self.get_json(unique_keys=True,limit=IFC_BODY_LIMIT if from_ifc else LIMIT)
            if not isinstance(body,dict): raise InputError("Supply an exact measurements object.")
            if path in ("/review","/review-ifc"):
                if from_ifc:
                    if body.keys()!={"ifc_base64"}: raise InputError("Choose exactly one IFC4 file.")
                    values,source_hash=self.recover_ifc(body["ifc_base64"])
                else: values=body
                shell(values)
                with self.server.l_lock:
                    now=time.monotonic()
                    self.server.pending={k:v for k,v in self.server.pending.items() if v[0]>now}
                    if len(self.server.pending)>=128: raise InputError("Review queue full. Cancel an unused review or retry later.")
                    nonce=secrets.token_hex(16)
                    self.server.pending[nonce]=(now+900,False)
                return self.json({"preview":self.record(None,values),"ticket":{
                    "nonce":nonce,"signature":self.ticket(nonce,values,source_hash)}})
            expected={"measurements","ticket"} | ({"ifc_base64"} if from_ifc else set())
            if set(body)!=expected or not isinstance(body["ticket"],dict) or set(body["ticket"])!={"nonce","signature"}:
                raise InputError("Review the exact current measurements first.")
            values=body["measurements"]
            shell(values)
            if from_ifc:
                derived,source_hash=self.recover_ifc(body["ifc_base64"])
                if encoded(values)!=encoded(derived):
                    raise InputError("The supplied measurements differ from the recovered IFC4 geometry.")
            nonce,sig=(body["ticket"][k] for k in ("nonce","signature"))
            if not (isinstance(nonce,str) and re.fullmatch("[a-f0-9]{32}",nonce)
                    and isinstance(sig,str) and re.fullmatch("[a-f0-9]{64}",sig)
                    and hmac.compare_digest(sig,self.ticket(nonce,values,source_hash))):
                raise InputError("Source or measurements changed, or review is invalid. Review again.")
            with self.server.l_lock:
                state=self.server.pending.get(nonce)
                if not state or state[0]<=time.monotonic(): raise InputError("Review cancelled or expired. Review again.")
                if path in ("/cancel","/cancel-ifc"):
                    if state[1]: raise InputError("Project already saved.")
                    del self.server.pending[nonce]
                    return self.json({"cancelled":True})
                pid=hashlib.sha256((SCHEMA+nonce+sig).encode()).hexdigest()[:32]
                doc=self.record(pid,values)
                created=self.write_once(pid,doc)
                self.server.pending[nonce]=(state[0],True)
                return self.json(self.response_record(doc),201 if created else 200)
        raise FileNotFoundError

def isolated_store(path):
    if not path.is_absolute() or path.is_symlink() or not path.parent.exists():
        raise ValueError("Use a new absolute, non-symlink directory in a trusted location.")
    path.mkdir(mode=0o700,exist_ok=True)
    if path.stat().st_uid!=os.getuid() or path.stat().st_mode&0o077:
        raise ValueError("Store must be owner-only, mode 0700.")
    marker=path/"two-level-shell-store.json"
    payload=encoded({"schema":SCHEMA})
    if not marker.exists():
        if any(path.iterdir()): raise ValueError("Refusing unrelated project data.")
        with os.fdopen(os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),"wb") as out:
            out.write(payload);out.flush();os.fsync(out.fileno())
        fd=os.open(path,os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)
    if marker.is_symlink() or not marker.is_file() or local_bytes(marker)!=payload:
        raise ValueError("Invalid two-level store marker.")
    for item in path.iterdir():
        if item==marker: continue
        if item.is_symlink() or not item.is_file() or not re.fullmatch(r"(?:[a-f0-9]{32}\.json|\.measured-[A-Za-z0-9_-]+)",item.name):
            raise ValueError("Refusing unrelated project data.")
    return path.resolve()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",type=Path,required=True)
    p.add_argument("--port",type=int,default=0)
    opts=p.parse_args()
    try:
        with writable_store(opts.data, experimental=True) as leased:
            store=isolated_store(leased)
            with Server(("127.0.0.1",opts.port),TwoLevelHandler) as server:
                server.l_data=store
                server.review_key=secrets.token_bytes(32)
                server.l_lock=threading.Lock()
                server.pending={}
                print(f"http://127.0.0.1:{server.server_port}{PREFIX}/",flush=True)
                server.serve_forever()

    except (ValueError,OSError) as exc:
        p.error(str(exc))

if __name__=="__main__":main()
