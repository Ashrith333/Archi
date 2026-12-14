"""Private signed West persistence + archive reader; no project route or UI."""
import hmac
import json
import os
from pathlib import Path
import re
import tempfile
from xml.etree.ElementTree import Element,SubElement,tostring

from courtyard_lineage import Registry,Entry,LineageError,matching_ref,ref,seals,strict_int
from courtyard_local_authority import (HEAD,PENDING,PENDING_PATH,MAX,Interrupted,atomic_record,
                                      committed_reference,pointer_visibility,recover_locked,writer,exists)
from north_split_adapter import json_bytes,Refused
from north_split_save import locked_head,verify_step,write_sync,fsync_dir
from north_split_store import ASSETS,digest,raw,parsed
from project_library import _root,_directory,_read_regular,_MAX_ENTRIES,_ASSET_LIMITS,_BadRecord,ProjectIndexError
from west_split_review import derive,SCHEMA,DIVIDER,WEST_HOST
from model import export_step,mesh_data,glb
from intake import InputError
from section_view import cut_section

FORMAT="archi-west-split:v1"
MOVE_FORMAT="archi-west-divider-move:v1"
MOVE_OP="courtyard_west_divider_move"
OP="courtyard_west_split"
ACK="acknowledge_west_view_export_only"
SAVED={"format","id","revision","previous","request","model","policy","source","operation","assets"}

def source_reference(folder,pid):
    pointer=_read_regular(folder,"current",MAX)[0]
    if pointer.startswith(b"{"):return committed_reference(folder,pid)
    if re.fullmatch(rb"[1-9][0-9]{0,4}",pointer) is None:
        raise LineageError("Not an integer West source pointer.")
    n=int(pointer)
    if n>_MAX_ENTRIES:raise LineageError("West source revision limit reached.")
    return pointer_visibility(folder,pid,ref(n,raw(folder,n)[0]))

class WestRegistry(Registry):
    def _entry(self,folder,n):
        data,_=raw(folder,n)
        row=parsed(data)
        if getattr(self,"west",None):
            from west_divider_move import operation,shift
            if (n!=self.west+1 or row.get("format")!=MOVE_FORMAT or set(row)!=(SAVED-{"request"})|{"split"}
                or row["id"]!=self.pid or not strict_int(row["revision"],n)):
                raise LineageError("Only one exact West divider move is supported.")
            prior=self._entries[-1]
            if (prior.stage!="west" or not matching_ref(row["previous"],n-1,prior.raw)
                or not matching_ref(row["split"],self.west,prior.raw)
                or row["policy"]!=prior.doc["policy"] or row["source"]!=prior.doc["source"]):
                raise LineageError("West move does not preserve the original split digest and rules.")
            seals(row,ASSETS)
            try: exact=shift(prior.doc["model"],operation(row["operation"],n-1))
            except (InputError,ValueError,TypeError,KeyError) as exc:
                raise LineageError("West move geometry cannot be re-derived.") from exc
            if json_bytes(exact)!=json_bytes(row["model"]):
                raise LineageError("Saved West move does not match the checked model.")
            return Entry(data,SCHEMA,"west-divider-edit",row,row["assets"])
        if row.get("format")!=FORMAT:
            if "format" in row:raise LineageError("Not a West lineage predecessor.")
            return super()._entry(folder,n)
        if n<2 or len(self._entries)!=n-1:
            raise LineageError("West save must append to a validated source revision.")
        prior=self._entries[-1]
        if (set(row)!=SAVED or row["id"]!=self.pid or not strict_int(row["revision"],n)
            or not matching_ref(row["previous"],n-1,prior.raw)
            or row["source"]!=prior.doc["source"] or row["policy"]!={"exterior_locked":True}
            or row["operation"]!={"type":OP,"base_revision":n-1}):
            raise LineageError("West profile/source or preceding seal does not agree.")
        seals(row,ASSETS)
        try:
            reconstructed,_=derive(prior.doc,row["request"])
        except (InputError,Refused,ValueError,KeyError,TypeError) as exc:
            raise LineageError("Saved West measurements cannot be re-derived.") from exc
        if json_bytes(reconstructed)!=json_bytes(row["model"]):
            raise LineageError("Saved West geometry disagrees with the original measured operation.")
        self.west=n
        return Entry(data,SCHEMA,"west",row,row["assets"])

    def asset(self,n,kind):
        entry=self._at(n)
        allowed=ASSETS if entry.schema==SCHEMA else _ASSET_LIMITS
        if kind not in allowed:raise LineageError("Asset is not available for this West or legacy revision.")
        with _root(self.root) as store,_directory(self.pid,store) as project:
            if (source_reference(project,self.pid)[0]!=self.head_ref or raw(project,n)[0]!=entry.raw):
                raise LineageError("West lineage changed while reading this exact archive.")
            with _directory(f"revision-{n}",project) as revision:
                data,_=_read_regular(revision,kind,allowed[kind])
        if entry.assets is not None and digest(data)!=entry.assets.get(kind):
            raise LineageError("West asset seal mismatch.")
        return data

def west_plan(report,bodies,n):
    cut=cut_section(bodies,axis="z",coordinate_mm=1000,revision=n)
    contours=cut["paths"]
    coords=[p for row in contours for p in row["points_mm"]]
    xs,ys=zip(*coords)
    pad=500.
    svg=Element("svg",{"xmlns":"http://www.w3.org/2000/svg",
         "viewBox":f"{min(xs)-pad} {-max(ys)-pad} {max(xs)-min(xs)+2*pad} {max(ys)-min(ys)+2*pad}"})
    SubElement(svg,"title").text=f"Archi R{n}: West split, native plan cut +1000 mm"
    grouped={}
    for row in contours:
        path=" ".join(("M" if i==0 else "L")+f" {x} {-y}" for i,(x,y) in enumerate(row["points_mm"]))+" Z "
        grouped[row["layer"]]=grouped.get(row["layer"],"")+path
    for tag,path in grouped.items():
        SubElement(svg,"path",{"d":path,"data-layer":tag,
               "fill":"#16725b" if tag==DIVIDER else "#304250","fill-rule":"evenodd"})
    west=next(w for w in report["walls"] if w["id"]==WEST_HOST)
    for r,p in zip(report["rooms"][-2:],report["portals"][-2:]):
        lo,hi=p["station_mm"]
        X=west["rect_mm"][2]+120
        SubElement(svg,"line",{"x1":str(west["rect_mm"][0]-120),"x2":str(X),
                   "y1":str(-(lo+hi)/2),"y2":str(-(lo+hi)/2),"stroke":"#16725b","stroke-width":"110","data-opening":p["id"]})
        x,y,A,B=r["rect_mm"]
        SubElement(svg,"text",{"x":str((x+A)/2),"y":str(-(y+B)/2),"font-size":"250","text-anchor":"middle",
                              "fill":"#192f38"}).text=r["name"]
    return tostring(svg,encoding="utf-8",xml_declaration=True)

def source(root,pid,draft):
    head,seal=locked_head(root,pid)
    if head["revision"]>=_MAX_ENTRIES:raise InputError("No further West revision slots.")
    try:
        model,bodies=derive(head,draft)
    except Refused as exc:raise InputError(str(exc)) from None
    return head,{"revision":head["revision"],"sha256":seal},model,bodies

def token(key,pid,pre,draft):
    return hmac.digest(key,json_bytes(["west-split-save-v1",pid,pre,draft,"view-export-only"]), "sha256").hex()

def preview(root,pid,draft,key,lock):
    with lock:
        head,before,model,_=source(root,pid,draft)
    return {"kind":"west_split_signed_review","committed":False,"read_only":True,"revision":head["revision"],
            "rooms":model["rooms"][-2:],"doors":model["portals"][-2:],
            "review_token":token(key,pid,before,draft)}

def apply(root,pid,body,key,lock,*,interrupt=None):
    if type(body) is not dict or body.keys()!={"draft","review_token",ACK} or body[ACK] is not True:
        raise InputError("Explicitly acknowledge the West profile limits: no general editing or restore.")
    draft,submitted=body["draft"],body["review_token"]
    if type(submitted) is not str or re.fullmatch(r"[a-f0-9]{64}",submitted) is None:
        raise InputError("Review the exact West measurements before saving.")
    with lock:
        try: head,before,model,bodies=source(root,pid,draft)
        except (FileNotFoundError,LineageError,_BadRecord) as exc:raise InputError("West source changed.") from exc
        if not hmac.compare_digest(submitted,token(key,pid,before,draft)):
            raise InputError("West approval belongs to a different saved source or draft.")
    n=head["revision"]+1
    with tempfile.TemporaryDirectory(dir=root,prefix=".west-split-") as tmp:
        work=Path(tmp)/"candidate";work.mkdir()
        step=work/"model.step";export_step(bodies,step);verify_step(bodies,step)
        with step.open("rb") as f:os.fsync(f.fileno())
        mesh=mesh_data(bodies)
        write_sync(work/"mesh.json",json.dumps(mesh,separators=(",",":"),allow_nan=False).encode())
        write_sync(work/"model.glb",glb(mesh))
        write_sync(work/"plan-z1000.svg",west_plan(model,bodies,n))
        assets={}
        for name,size in ASSETS.items():
            asset=work/name
            if not 0<asset.stat().st_size<=size:raise InputError("West export exceeds bounds.")
            assets[name]=digest(asset.read_bytes())
        row={"format":FORMAT,"id":pid,"revision":n,"previous":before,"request":draft,"model":model,
             "policy":{"exterior_locked":True},"source":head["source"],"assets":assets,
             "operation":{"type":OP,"base_revision":n-1}}
        raw_row=json_bytes(row);write_sync(work/"revision.json",raw_row);fsync_dir(work)
        after=ref(n,raw_row)
        with lock,writer(root,pid) as folder:
            recover_locked(folder,pid,read=source_reference)
            registry=WestRegistry(root,pid,committed_reference=source_reference)
            if before!=registry.head_ref or getattr(registry,"west",None) or exists(folder,f"revision-{n}"):
                raise InputError("The approved West review is stale or already committed.")
            atomic_record(root/pid,folder,PENDING_PATH,{"format":PENDING,"id":pid,"before":before,"after":after})
            os.rename(work,f"revision-{n}",dst_dir_fd=folder);os.fsync(folder)
            if interrupt=="before-pointer":raise Interrupted(interrupt)
            try:
                entry=registry._entry(folder,n)
                if entry.raw!=raw_row:raise LineageError("West candidate changed while staging.")
            except (ValueError,TypeError,KeyError):
                recover_locked(folder,pid,read=source_reference)
                raise
            atomic_record(root/pid,folder,"current",{"format":HEAD,"id":pid,"committed":after})
            if interrupt=="after-pointer":raise Interrupted(interrupt)
            recover_locked(folder,pid,read=source_reference)
    return n

def cold_open(root,pid):
    with writer(root,pid,exclusive=False):
        source=WestRegistry(root,pid,committed_reference=source_reference)
        if not getattr(source,"west",None):raise LineageError("No active saved West revision.")
        return source

class WestReadProject:
    def __init__(self,reader):
        self.reader=reader
        self.root,self.pid,self.latest=reader.root,reader.pid,reader.latest
    def is_native(self,n):
        return self.reader._at(n).schema==SCHEMA
    def _stamp(self,n):
        from project_library import _time
        with _root(self.root) as store,_directory(self.pid,store) as project:
            return _time(raw(project,n)[1])
    def head(self):
        return self.reader.read(self.latest)
    def summary(self,n):
        if not self.is_native(n):raise LineageError("Not a saved West revision.")
        row=self.reader.read(n)
        prior=self.reader.read(self.reader.west-1)
        original=self.reader.read(self.reader.west)
        model,bodies=derive(prior,original["request"])
        if row["format"]==MOVE_FORMAT:
            model=row["model"];bodies[DIVIDER]=bodies[DIVIDER].translate((0,row["operation"]["delta_mm"],0))
        may_edit=n==self.latest==self.reader.west and model["input"]["entry_side"]=="south"
        return {"id":self.pid,"title":prior["title"],"revision":n,"current_revision":self.latest,"latest_revision":self.latest,
                "lineage_read_only":True,"profile":"saved-west-split","model":model,"operation":row["operation"],
                "source":row["source"],"policy":row["policy"],
                "layers":[{"id":k,"label":k.replace("_"," ").title()} for k in bodies],
                "export_formats":["step","glb","split-plan"],"project_features":{"west_divider_move":True} if may_edit else {},
                "warnings":["Only one separately reviewed North/South West divider move is available; no other editing, IFC, DXF, drawing sets or restore." if may_edit else
                            "This West revision is view/export only. Earlier revisions can be opened, not restored."],
                "checks":{"solids":len(bodies),"volume_mm3":sum(x.Volume() for x in bodies.values())}}
    def archived(self,n,**unused):
        if not 1<=n<self.reader.west:raise LineageError("Select an earlier legacy revision.")
        return {**self.reader.read(n),"current_revision":self.latest,"lineage_read_only":True},self._stamp(n)
    def archive_asset(self,n,kind):
        self.archived(n)
        return self.reader.asset(n,kind)
    def get_asset(self,kind,n):
        from north_split_store import ASSET_KIND
        if kind not in ASSET_KIND or not self.is_native(n):raise LineageError("Unsupported native West export.")
        name,mime=ASSET_KIND[kind]
        ext={"step":"step","glb":"glb","split-plan":"svg"}.get(kind)
        return self.reader.asset(n,name),mime,f"archi-west-split-r{n}.{ext}" if ext else None
    def timeline(self,chat=False):
        from intent import operation_summary
        items=[]
        for n in range(1,self.latest+1):
            row=self.reader.read(n)
            if chat:
                op=row["operation"]
                summary=(("Moved the West divider "+str(abs(op["delta_mm"]))+" mm "+("north" if op["delta_mm"]>0 else "south")+". Both doors stayed fixed.")
                         if op["type"]==MOVE_OP else "Saved two West rooms and their separate West walk openings."
                         if op["type"]==OP else operation_summary(op))
                items.append({"revision":n,"operation":op,"summary":summary})
            else:items.append({"revision":n,"current":n==self.latest,
                               "operation":row["operation"]["type"],"updated_at":self._stamp(n)})
        return {"id":self.pid,"current_revision":self.latest,"complete":True,
                **({"turns":items} if chat else {"revisions":items[::-1]})}
    def listing(self):
        prior=self.reader.read(self.reader.west-1)
        with _root(self.root) as store,_directory(self.pid,store) as project:
            stamp=raw(project,self.latest)[1]
        return stamp,{"id":self.pid,"title":prior["title"],"current_revision":self.latest,
                      "source_kind":prior["source"]["kind"],"updated_at":self._stamp(self.latest)}

def project(root,pid):
    """Recognize West first. Known sealed or invalid JSON never falls into a legacy reader."""
    from project_library import _require_id
    _require_id(pid)
    try:
        with _root(root) as store,_directory(pid,store) as folder:
            pointer=_read_regular(folder,"current",MAX)[0]
            if not pointer.startswith(b"{"):return None
            head,_=committed_reference(folder,pid)
            candidate=parsed(raw(folder,head["revision"])[0])
            if candidate.get("format") not in (FORMAT,MOVE_FORMAT):return None
    except (_BadRecord,ProjectIndexError):
        # Optional classifier: let the existing project reader issue its
        # standard missing/invalid-store response before a West record is known.
        return None
    return WestReadProject(cold_open(root,pid))
