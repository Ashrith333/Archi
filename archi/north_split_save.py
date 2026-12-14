"""Signed, same-project publish of one checked split. Files stay private until CAS."""
import hmac
import json
import math
import os
from pathlib import Path
import tempfile
from xml.etree.ElementTree import Element, SubElement, tostring
import cadquery as cq

from intake import InputError
from model import export_step,glb,mesh_data
from north_split_adapter import json_bytes
from north_split_review import prepare,native_review
from north_split_store import ASSETS, FORMAT, digest, raw
from project_library import _root,_directory,_current,read_project_revision,project_history

def locked_head(root,pid):
    """Caller holds the application write fence."""
    head=read_project_revision(root,pid,include_provenance=True)
    if not project_history(root,pid)["complete"]:
        raise InputError("This project has incomplete History. Its five-room split cannot be reviewed or saved.")
    with _root(root) as store,_directory(pid,store) as project:
        if _current(project)!=head["revision"]:
            raise InputError("This split source changed. Reopen the latest project.")
        archived=raw(project,head["revision"])[0]
    return head,digest(archived)

def source(root,pid,draft):
    head,source_hash=locked_head(root,pid)
    base,packet=prepare(head,draft)
    return head,base,packet,source_hash

def token(key,payload):
    _,_,packet,source_hash=payload
    return hmac.digest(key,json_bytes(["courtyard-north-split-save-v1","read_only_without_restore",packet,source_hash]),"sha256").hex()

def exact_match(latest,expected):
    if latest[2:]!=expected[2:]:
        raise InputError("This split source changed. Reopen the latest project.")

def plan_svg(report,rev):
    graph=report["graph"]
    points=[p for path in report["section"]["paths"] for p in path["points_mm"]]
    x,y=map(min,zip(*points)); X,Y=map(max,zip(*points))
    root=Element("svg",{"xmlns":"http://www.w3.org/2000/svg","viewBox":f"{x-250} {-Y-950} {X-x+500} {Y-y+1200}"})
    SubElement(root,"title").text=f"Archi R{rev}: five rooms, +1000 mm native section"
    SubElement(root,"text",{"x":str(x),"y":str(-Y-370),"font-size":"450","font-family":"sans-serif"}).text=(
        f"Revision {rev} · +1,000 mm · five rooms · North up")
    def region(rect,fill):
        a,b,A,B=rect
        SubElement(root,"rect",{"x":str(a),"y":str(-B),"width":str(A-a),"height":str(B-b),"fill":fill})
    region(graph["court"]["rect_mm"],"#e7edf6")
    for room in graph["rooms"]: region(room["rect_mm"],"#dceade")
    for walk in graph["circulation"]["bands"]: region(walk["rect_mm"],"#f6e6c9")
    paths={}
    for path in report["section"]["paths"]:
        paths[path["layer"]]=paths.get(path["layer"],"")+"M"+"L".join(f"{a},{-b}" for a,b in path["points_mm"])+"Z"
    for mark,path in paths.items():
        SubElement(root,"path",{"id":mark,"d":path,"fill":"#273743","fill-rule":"evenodd"})
    def label(mark,text,rect,size=370):
        a,b,A,B=rect
        node=SubElement(root,"text",{"id":mark,"x":str((a+A)/2),"y":str(-(b+B)/2),"font-size":str(size),
                                     "font-family":"sans-serif","text-anchor":"middle"})
        node.text=text
    for room in graph["rooms"]: label(room["id"],room["name"],room["rect_mm"])
    walk=next(b for b in graph["circulation"]["bands"] if b["id"]=="walk_north")["rect_mm"]
    for door in graph["portals"]:
        if door["id"] in ("portal_north_west","portal_north_east"):
            a,b=door["station_mm"]
            text=f"{b-a:g} mm"
            # Use a real walk station underneath the host, never the fixture's Y.
            # Fit within the disjoint door spans to keep the two labels separate.
            font=math.floor(min(370,(b-a)*0.85/len(text), (walk[3]-walk[1])*0.25))
            station=walk[3]-(walk[3]-walk[1])*0.32
            label(door["id"],text,(a,station,b,station),font)
    label("open_court","Open court",graph["court"]["rect_mm"])
    return tostring(root,encoding="utf-8",xml_declaration=True)

def key_for(shape):
    b=shape.BoundingBox()
    return tuple(round(v,3) for v in (b.xmin,b.ymin,b.zmin,b.xmax,b.ymax,b.zmax))

def verify_step(shapes,path):
    reopened=cq.importers.importStep(str(path)).solids().vals()
    by_bounds={key_for(s):s for s in reopened}
    if len(reopened)!=21 or len(by_bounds)!=21 or {key_for(s) for s in shapes.values()}!=set(by_bounds):
        raise InputError("The saved STEP did not reopen with the expected 21 solids.")
    for old in shapes.values():
        match=by_bounds[key_for(old)]
        common=old.intersect(match).Volume()
        if not match.isValid() or abs(common-old.Volume())>1 or abs(common-match.Volume())>1:
            raise InputError("The STEP readback differs from the exact reviewed solid.")

def write_sync(path,data):
    with path.open("xb") as output:
        output.write(data); output.flush(); os.fsync(output.fileno())

def fsync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)

def apply(root,pid,body,key,lock):
    if (set(body)!={"draft","review_token","acknowledge_read_only"} or type(body["draft"]) is not dict
        or body["acknowledge_read_only"] is not True):
        raise InputError("Approve the exact reviewed split and acknowledge that editing and restore are unavailable.")
    ticket=body["review_token"]
    if not isinstance(ticket,str) or len(ticket)!=64 or any(c not in "0123456789abcdef" for c in ticket):
        raise InputError("Review the exact North split before saving.")
    with lock:
        start=source(root,pid,body["draft"])
        if not hmac.compare_digest(ticket,token(key,start)):
            raise InputError("This approval is not for the current project and exact review.")
    head,base,packet,source_hash=start
    record,geometry=native_review(base,packet)
    n=head["revision"]+1
    project=root/pid
    with tempfile.TemporaryDirectory(dir=project,prefix=".north-split-") as tmp:
        work=Path(tmp)/"complete";work.mkdir()
        step=work/"model.step"
        export_step(geometry,step)
        verify_step(geometry,step)
        with step.open("rb") as stream: os.fsync(stream.fileno())
        mesh=mesh_data(geometry)
        write_sync(work/"mesh.json",json.dumps(mesh,separators=(",",":"),allow_nan=False).encode())
        write_sync(work/"model.glb",glb(mesh))
        write_sync(work/"plan-z1000.svg",plan_svg(record,n))
        hashes={}
        for name,limit in ASSETS.items():
            path=work/name
            if not 0<path.stat().st_size<=limit: raise InputError("The verified split asset exceeds the saved asset limit.")
            hashes[name]=digest(path.read_bytes())
        manifest={"format":FORMAT,"id":pid,"revision":n,"operation":{"type":"courtyard_north_split","base_revision":n-1},
                  "source_manifest_sha256":source_hash,"source":head["source"],"policy":{"exterior_locked":True},
                  "request":packet,"model":record["graph"],"assets":hashes}
        write_sync(work/"revision.json",json_bytes(manifest))
        pointer=Path(tmp)/"active"
        write_sync(pointer,str(n).encode())
        fsync_dir(work)
        with lock:
            try:
                latest=source(root,pid,body["draft"])
            except FileNotFoundError:
                raise InputError("This split source changed. Reopen the latest project.") from None
            exact_match(latest,start)
            with _root(root) as store,_directory(pid,store) as anchor:
                # Never overwrite a prior, concurrent, or orphaned revision.
                target=f"revision-{n}"
                try: os.stat(target,dir_fd=anchor,follow_symlinks=False)
                except FileNotFoundError: pass
                else: raise InputError("Cannot overwrite an existing revision. Reopen the project.")
                os.rename(work,target,dst_dir_fd=anchor)
                os.fsync(anchor)
                try:
                    os.replace(pointer,"current",dst_dir_fd=anchor)
                except OSError:
                    if _current(anchor)==head["revision"]:
                        raise InputError("Save did not publish. The old revision remains current; an unpublished revision needs local recovery.") from None
                    raise
                os.fsync(anchor)
    return n
