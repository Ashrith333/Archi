"""Opt-in loopback-only measured L-shell workspace on a frozen Archi server."""
if __name__ == "__main__":
    from store_lease import preflight_existing_store
    preflight_existing_store(experimental=True)

import argparse, hashlib, hmac, json, os, re, secrets, sys, tempfile, threading, time
from pathlib import Path
from urllib.parse import urlsplit

from measured_l_geometry import Refusal, shell, save_step
import l_dxf_picker as picker
from measured_l_plan_dxf import export_plan

HERE=Path(__file__).resolve().parent
from app import Handler as ArchiHandler, Server, InputError, mesh_data
from store_lease import writable_store

PREFIX="/measured-l-shell"
SCHEMA="measured_orthogonal_l_shell_v1"
CHOICES={"units","outer","inner","outer_closed","inner_closed","thickness","height","slab"}
LIMIT=8192

def encoded(x):
    return json.dumps(x,allow_nan=False,sort_keys=True,separators=(",",":")).encode()

def digest(x): return hashlib.sha256(encoded(x)).hexdigest()

def reviewed(choices):
    if not isinstance(choices,dict) or set(choices)!=CHOICES or choices["units"]!="mm":
        raise InputError("Provide two explicitly closed measured contours and dimensions in whole millimetres.")
    try: solids, origin=shell(choices["outer"],choices["inner"],**{k:choices[k]
        for k in CHOICES-{"units","outer","inner"}})
    except Refusal as e: raise InputError(str(e)) from None
    return solids,list(origin)

class MeasuredHandler(ArchiHandler):
    def guard_post(self):
        origin=self.headers.get("Origin")
        if self.headers.get("Sec-Fetch-Site") not in (None,"same-origin","none") or (
           origin and origin!="http://"+self.headers.get("Host","")):
            raise InputError("Use this local workspace directly.")

    def contract(self,choices,origin,source=None):
        result={"schema":SCHEMA,"revision":1,"exterior_locked":True,
            "source_origin_mm":origin,"measurements":choices,
            "inputs_sha256":digest(choices),"layers":["shell_band","slab"],
            "capabilities":{"view_3d":True,"step":True,"write_geometry":False,"history":False,
                            "drawing_sheets":False,"other_exports":False}}
        if source is not None: result["dxf_source"]=picker.validate_provenance(source)
        return result

    def tag(self,choices,nonce,source=None):
        values=[PREFIX,SCHEMA,choices,nonce]
        if source is not None: values.append(source)
        return hmac.new(self.server.l_signing_key,encoded(values),hashlib.sha256).hexdigest()

    def write_once(self,pid,record):
        target=self.server.l_data/(pid+".json")
        # stage fsync, atomic create-only publication, directory fsync; no overwrite.
        fd, tmp=tempfile.mkstemp(prefix=".measured-",dir=self.server.l_data)
        try:
            with os.fdopen(fd,"wb") as output:
                output.write(encoded(record)); output.flush(); os.fsync(output.fileno())
            try: os.link(tmp,target)
            except FileExistsError:
                if target.read_bytes()!=encoded(record):
                    raise InputError("Saved project does not match the reviewed measurements.") from None
                return False
            directory=os.open(self.server.l_data,os.O_DIRECTORY)
            try: os.fsync(directory)
            finally: os.close(directory)
            return True
        finally: os.unlink(tmp)

    def read_record(self,pid):
        record=json.loads((self.server.l_data/(pid+".json")).read_bytes())
        choices=record.get("measurements")
        shapes,origin=reviewed(choices)
        if record!={"id":pid,**self.contract(choices,origin,record.get("dxf_source"))}:
            raise InputError("Invalid or unsupported saved L-shell contract.")
        return shapes,record

    def dispatch(self,method):
        url=urlsplit(self.path)
        if url.path!=PREFIX and not url.path.startswith(PREFIX+"/"):
            raise FileNotFoundError
        if url.query: raise InputError("This L-shell route does not support query parameters.")
        path=url.path[len(PREFIX):]
        if method=="GET" and (path in ("/","", "/app.js","/style.css") or re.fullmatch(r"/p/[0-9a-f]{32}",path)):
            file,typ={
                "/app.js":("l_shell_app.js","application/javascript; charset=utf-8"),
                "/style.css":("l_shell_app.css","text/css; charset=utf-8"),
            }.get(path,("l_shell_app.html","text/html; charset=utf-8"))
            return self.send_bytes((HERE/file).read_bytes(),typ)
        if method=="POST":
            self.guard_post()
            if path=="/inspect-dxf":
                body=self.get_json(unique_keys=True,limit=picker.MAX_BODY)
                if set(body)!={"dxf_base64"}: raise InputError("Choose one ASCII DXF.")
                return self.json(picker.inspect_drawing(picker._bytes(body["dxf_base64"])))
            if path in ("/review","/review-dxf"):
                source=None
                if path=="/review-dxf":
                    choices,source=picker.recover(self.get_json(unique_keys=True,limit=picker.MAX_BODY))
                else:
                    choices=self.get_json(unique_keys=True,limit=LIMIT)
                shapes,origin=reviewed(choices)
                nonce=secrets.token_hex(16)
                with self.server.l_lock:
                    now=time.monotonic()
                    self.server.l_reviews={k:v for k,v in self.server.l_reviews.items() if v[0]>now}
                    if len(self.server.l_reviews)>=128:
                        raise InputError("Review limit reached. Cancel a pending review or try again later.")
                    self.server.l_reviews[nonce]=(now+900,False)
                return self.json({"review":self.contract(choices,origin,source),"mesh":mesh_data(shapes),
                    "ticket":{"nonce":nonce,"signature":self.tag(choices,nonce,source)}})
            if path in ("/create","/cancel"):
                body=self.get_json(unique_keys=True,limit=picker.MAX_BODY)
                if set(body) not in ({"measurements","ticket"},{"dxf","ticket"}) or not isinstance(body["ticket"],dict) or set(body["ticket"])!={"nonce","signature"}:
                    raise InputError("Review these exact measurements first.")
                source=None
                if "dxf" in body: choices,source=picker.recover(body["dxf"])
                else: choices=body["measurements"]
                ticket=body["ticket"]
                nonce,signature=ticket["nonce"],ticket["signature"]
                if (not isinstance(nonce,str) or not re.fullmatch("[0-9a-f]{32}",nonce)
                    or not isinstance(signature,str) or not re.fullmatch("[0-9a-f]{64}",signature)):
                    raise InputError("Invalid review ticket.")
                try: expected=self.tag(choices,nonce,source)
                except (ValueError,TypeError): raise InputError("Invalid reviewed measurements.") from None
                if not hmac.compare_digest(signature,expected):
                    raise InputError("Measurements changed or review expired. Review the current measurements.")
                with self.server.l_lock:
                    state=self.server.l_reviews.get(nonce)
                    if state is None or state[0]<=time.monotonic():
                        raise InputError("Review cancelled or expired. Review these measurements again.")
                    if path=="/cancel":
                        if state[1]: raise InputError("This project is already saved.")
                        del self.server.l_reviews[nonce]
                        return self.json({"cancelled":True})
                    _,origin=reviewed(choices)
                    pid=hashlib.sha256(encoded([SCHEMA,nonce,signature])).hexdigest()[:32]
                    record={"id":pid,**self.contract(choices,origin,source)}
                    is_new=self.write_once(pid,record)
                    self.server.l_reviews[nonce]=(state[0],True)
                    return self.json(record,201 if is_new else 200)
            raise InputError("L-shell editing, restore and other operations are unsupported.")
        match=re.fullmatch(r"/p/([0-9a-f]{32})/(model|mesh|step|plan-dxf)",path)
        if method=="GET" and match:
            pid,surface=match.groups()
            shapes,record=self.read_record(pid)
            if surface=="model": return self.json(record)
            if surface=="plan-dxf":
                try: art=export_plan(record)
                except (ValueError,Refusal) as exc: raise InputError(str(exc)) from None
                return self.send_bytes(art,"application/dxf",headers={
                    "Content-Disposition":'attachment; filename="measured-l-shell-r1-plan.dxf"'})
            if surface=="mesh": return self.json(mesh_data(shapes))
            try:
                step=save_step(shapes)
            except Refusal as exc:
                raise InputError(str(exc)) from None
            return self.send_bytes(step,"application/step",headers={
                "Content-Disposition":f'attachment; filename="measured-l-shell-{pid}-r1.step"'})
        raise FileNotFoundError

def isolated_store(path):
    """Claim only a new/empty directory or a previously marked L-only store."""
    if not path.is_absolute() or path.is_symlink():
        raise ValueError("Use an absolute, non-symlink path for the new measured-L store.")
    marker=path/"measured-l-store-v1.json"
    payload=encoded({"schema":SCHEMA,"store_version":1})
    path.mkdir(mode=0o700,parents=False,exist_ok=True)
    if (path.stat().st_uid!=os.getuid() or (path.stat().st_mode&0o022)):
        raise ValueError("Measured-L storage must belong to you and not be writable by other users.")
    if not marker.exists():
        if any(path.iterdir()): raise ValueError("Refusing unrelated or existing data without an L-store marker.")
        with marker.open("xb") as file:
            file.write(payload); file.flush(); os.fsync(file.fileno())
        d=os.open(path,os.O_DIRECTORY)
        try: os.fsync(d)
        finally: os.close(d)
    if marker.is_symlink() or not marker.is_file() or marker.read_bytes()!=payload:
        raise ValueError("Invalid or unsupported L-store marker.")
    for child in path.iterdir():
        if child==marker: continue
        if child.is_symlink() or not child.is_file() or not re.fullmatch(
            r"(?:[a-f0-9]{32}\.json|\.measured-[A-Za-z0-9_-]+)",child.name):
            raise ValueError("Refusing a measured-L store with unrelated entries.")
    return path.resolve()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",type=Path,required=True,help="Absolute path to a separate, owner-controlled L-shell directory.")
    p.add_argument("--port",type=int,default=0)
    opt=p.parse_args()
    try:
        with writable_store(opt.data, experimental=True) as leased:
            measured=isolated_store(leased)
            with Server(("127.0.0.1",opt.port),MeasuredHandler) as server:
                server.l_data=measured.resolve()
                server.l_signing_key=secrets.token_bytes(32)
                server.l_reviews={}
                server.l_lock=threading.Lock()
                print(f"http://127.0.0.1:{server.server_port}",flush=True)
                server.serve_forever()

    except (ValueError,OSError) as exc:
        p.error(str(exc))

if __name__=="__main__": main()
