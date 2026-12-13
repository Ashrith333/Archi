"""Local-only Studio CAD service. Run python app.py --help."""
import argparse, copy, hashlib, json, re, shutil, tempfile, threading, uuid
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from model import InputError, export_all, parse, validate
from intent import parse_move

LIMIT=12*1024*1024
APP=Path(__file__).resolve().parent
LOCK=threading.RLock()
EXPORTS={"step":("model.step","application/step"),"pdf":("sheets.pdf","application/pdf"),"glb":("model.glb","model/gltf-binary"),"mesh":("mesh.json","application/json")}

def integer(v,name):
    if type(v) is not int or v < 1:
        raise InputError(name+" must be a positive integer.")
    return v

def revdir(project,n):
    return project/f"revision-{n}"

def current(project):
    try: return int((project/"current").read_text())
    except FileNotFoundError: raise FileNotFoundError("Project not found.") from None

def read_rev(project,n):
    try: return json.loads((revdir(project,n)/"revision.json").read_text())
    except FileNotFoundError: raise FileNotFoundError("Revision not found.") from None

def commit(project,draft):
    n=draft["revision"]
    with tempfile.TemporaryDirectory(prefix=".txn-",dir=project) as tmp:
        d=Path(tmp)/"build"; d.mkdir()
        draft["checks"]=export_all(draft["model"],d,n)
        (d/"revision.json").write_text(json.dumps(draft,indent=2))
        d.rename(revdir(project,n))
        active=project/".current-next"; active.write_text(str(n)); active.replace(project/"current")
    return draft

def opening_edit(old, opening_name, delta):
    model=copy.deepcopy(old["model"])
    opening=next((o for o in model["openings"] if o["id"]==opening_name),None)
    if not opening or type(delta) not in (int,float) or not -1e6<delta<1e6 or delta==0:
        raise InputError("Specify an existing opening and nonzero finite delta_mm.")
    before=opening["center"]
    opening["center"]+=delta
    validate(model)
    return model, {"type":"opening_center_shift","opening":opening["id"],"from_mm":before,
                   "to_mm":opening["center"],"delta_mm":delta}


class Server(ThreadingHTTPServer):
    daemon_threads=True

class Handler(BaseHTTPRequestHandler):
    def send_bytes(self,data,ctype,status=200,headers=None):
        self.send_response(status)
        self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'self'; object-src 'none'; frame-ancestors 'none'")
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers()
        self.wfile.write(data)
    def json(self,doc,status=200):
        self.send_bytes(json.dumps(doc,allow_nan=False).encode(),"application/json",status)
    def body(self,limit):
        try: size=int(self.headers.get("Content-Length","0"))
        except ValueError: raise InputError("Invalid request length.") from None
        if not 0<size<=limit: raise InputError("Request body is missing or larger than the allowed size.")
        return self.rfile.read(size)
    def get_json(self):
        if self.headers.get_content_type()!="application/json": raise InputError("Expected JSON request.")
        try: d=json.loads(self.body(16384))
        except (ValueError, UnicodeError): raise InputError("Expected valid JSON.") from None
        if not isinstance(d,dict): raise InputError("Expected a JSON object.")
        return d
    def upload(self):
        if self.headers.get_content_type()!="multipart/form-data":
            raise InputError("Upload a multipart PDF in the pdf field.")
        raw=self.body(LIMIT)
        field=BytesParser(policy=policy.default).parsebytes(b"Content-Type: "+self.headers["Content-Type"].encode()+b"\r\n\r\n"+raw)
        parts=[p for p in field.iter_parts() if p.get_param("name",header="content-disposition")=="pdf"]
        if len(parts)!=1: raise InputError("Supply exactly one PDF in the pdf field.")
        data=parts[0].get_payload(decode=True)
        if not data or not data.startswith(b"%PDF-"): raise InputError("File must be a valid PDF.")
        resolution=[p.get_payload(decode=True) for p in field.iter_parts() if p.get_param("name",header="content-disposition")=="door_width_source"]
        if len(resolution)>1 or resolution and resolution[0] not in (b"",b"A101",b"A201"):
            raise InputError("door_width_source must be A101 or A201.")
        source=resolution[0].decode("ascii") if resolution else None
        try: model,warnings,planner=parse(data,source)
        except InputError: raise
        except RuntimeError: raise InputError("The PDF could not be read.") from None
        pid=uuid.uuid4().hex
        project=self.server.data/pid
        project.mkdir(mode=0o700)
        try:
            d=commit(project,{"id":pid,"revision":1,"model":model,"warnings":warnings,"planner":planner,"source":{"sha256":hashlib.sha256(data).hexdigest()},"operation":{"type":"import"}})
        except Exception:
            shutil.rmtree(project)
            raise
        return d
    def dispatch(self,method):
        u=urlsplit(self.path)
        if method=="GET" and u.path in ("/","/ui.js","/style.css"):
            name,mime={"/":("index.html","text/html; charset=utf-8"),"/ui.js":("ui.js","text/javascript; charset=utf-8"),"/style.css":("style.css","text/css; charset=utf-8")}[u.path]
            self.send_bytes((APP/"static"/name).read_bytes(),mime)
            return
        if method=="GET" and u.path=="/api/health":
            self.json({"status":"ok"}); return
        if method=="POST" and self.headers.get("Origin") not in (None,f"http://{self.headers.get('Host')}"):
            self.json({"error":"Cross-origin changes are not allowed."},403); return
        if method=="POST" and u.path=="/api/projects":
            self.json(self.upload(),201); return
        match=re.fullmatch(r"/api/projects/([0-9a-f]{32})(?:/(edit|plan|restore|export/(?:step|pdf|glb|mesh)))?",u.path)
        if not match: raise FileNotFoundError("Route not found.")
        pid,action=match.groups()
        project=self.server.data/pid
        n=current(project)
        if method=="GET":
            if not action:
                self.json(read_rev(project,n)); return
            if action.startswith("export/"):
                kind=action.split("/")[1]
                query=parse_qs(u.query).get("revision",[str(n)])[0]
                if not re.fullmatch(r"[1-9][0-9]{0,10}",query): raise InputError("Invalid revision.")
                name,mime=EXPORTS[kind]
                body=(revdir(project,int(query))/name).read_bytes()
                extra={"Content-Disposition":f'attachment; filename="{name}"'} if kind!="mesh" else None
                self.send_bytes(body,mime,headers=extra); return
        if method=="POST" and action in ("edit","plan","restore"):
            body=self.get_json()
            target=integer(body.get("revision"),"revision")
            with LOCK:
                n=current(project)
                if action in ("edit","plan"):
                    if target!=n:
                        self.json({"error":"Current revision has changed. Reload before editing.","revision":n},409); return
                    old=read_rev(project,n)
                    if action=="plan":
                        name,delta=parse_move(body.get("instruction"),old["model"])
                    else:
                        name,delta=body.get("opening"),body.get("delta_mm")
                    model,op=opening_edit(old,name,delta)
                    if action=="plan":
                        self.json({"revision":n,"operation":op,"committed":False})
                        return
                else:
                    old=read_rev(project,target)
                    model=old["model"]
                    op={"type":"restore","restored_from":target}
                result=commit(project,{**old,"model":model,"revision":n+1,"operation":op})
                self.json(result,201); return
        raise FileNotFoundError("Route not found.")
    def handle_request(self,method):
        # Prevent DNS-rebinding of a loopback-only service.
        host=self.headers.get("Host","").rsplit(":",1)[0]
        if host not in ("localhost","127.0.0.1","[::1]"):
            self.json({"error":"Use the loopback URL."},403); return
        try: self.dispatch(method)
        except InputError as exc: self.json({"error":str(exc)},422)
        except FileNotFoundError: self.json({"error":"Resource not found."},404)
        except (BrokenPipeError, ConnectionResetError): return
        except Exception as exc:
            self.log_error("Request failed (%s)",type(exc).__name__)
            self.json({"error":"The operation failed. The last valid revision is unchanged."},500)
    def do_GET(self): self.handle_request("GET")
    def do_POST(self): self.handle_request("POST")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host",choices=["127.0.0.1","localhost"],default="127.0.0.1")
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--data",type=Path,default=APP/"data")
    args=p.parse_args()
    args.data.mkdir(mode=0o700,parents=True,exist_ok=True)
    with Server((args.host,args.port),Handler) as server:
        server.data=args.data.resolve()
        print(f"Studio CAD at http://{args.host}:{server.server_port}",flush=True)
        server.serve_forever()

if __name__=="__main__":
    main()
