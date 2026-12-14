"""Explicit read dispatch for one sealed North split head over a V1 courtyard lineage."""
from north_divider_move import MAX_DIVIDER_MOVES
from five_room_a3_plan import fits_a3
import json
from hashlib import sha256
import re
from project_library import (_root,_directory,_current,_manifest,_read_regular,_pairs,_constant,_require_id,
                             _MAX_MANIFEST,_MAX_ENTRIES,_ASSET_LIMITS,_BadRecord,_time,_names,_UUID4)
from north_split_adapter import GRAPH, Refused, render_checked, typed_graph, json_bytes
from north_split_review import eligible

FORMAT="archi-revision:north-split:1"
ASSETS={**{k:_ASSET_LIMITS[k] for k in ("model.step","model.glb","mesh.json")},"plan-z1000.svg":512*1024}
ASSET_KIND={"step":("model.step","application/step"),"glb":("model.glb","model/gltf-binary"),
            "mesh":("mesh.json","application/json"),"split-plan":("plan-z1000.svg","image/svg+xml")}
def digest(data): return sha256(data).hexdigest()
def raw(project,n):
    with _directory(f"revision-{n}",project) as folder:
        return _read_regular(folder,"revision.json",_MAX_MANIFEST)
def parsed(blob):
    out=json.loads(blob.decode(),object_pairs_hook=_pairs,parse_constant=_constant)
    if not isinstance(out,dict): raise _BadRecord("Invalid revision record.")
    return out

class SplitProject:
    def __init__(self,root,pid,latest,source):
        self.root,self.pid,self.latest,self.source=root,pid,latest,source
    def head(self,*,native=False):
        with _root(self.root) as store,_directory(self.pid,store) as project:
            if _current(project)!=self.latest: raise _BadRecord("Split revision changed.")
            data,stamp=raw(project,self.latest)
            if digest(data)!=self.source: raise _BadRecord("Split revision changed.")
            record=parsed(data)
            if (set(record)!={"format","id","revision","operation","source_manifest_sha256","source","policy","request","model","assets"}
                or record["format"]!=FORMAT or record["id"]!=self.pid or type(record["revision"]) is not int
                or record["revision"]!=self.latest or not 2<=self.latest<=_MAX_ENTRIES
                or record["operation"]!={"type":"courtyard_north_split","base_revision":self.latest-1}
                or record["policy"]!={"exterior_locked":True}
                or type(record["model"]) is not dict or record["model"].get("schema")!=GRAPH
                or type(record["assets"]) is not dict or set(record["assets"])!=set(ASSETS)
                or any(type(x) is not str or not re.fullmatch(r"[a-f0-9]{64}",x) for x in record["assets"].values())):
                raise _BadRecord("Invalid sealed split.")
            prior,_=_manifest(project,self.pid,self.latest-1,include_provenance=True)
            if record["source"]!=prior["source"] or record["source_manifest_sha256"]!=digest(raw(project,self.latest-1)[0]):
                raise _BadRecord("Invalid split predecessor.")
        try:
            permitted=eligible(prior)
            if not permitted: raise _BadRecord("Ineligible split predecessor.")
            if json_bytes(typed_graph(permitted[0],record["request"]))!=json_bytes(record["model"]):
                raise _BadRecord("Split graph differs from its typed request.")
            geometry=render_checked(permitted[0],record["request"],record["model"])[1] if native else None
        except Refused as exc:
            raise _BadRecord("Invalid split model.") from exc
        return record,prior,stamp,geometry
    def archived(self,n,*,include_provenance=False):
        if not 1<=n<self.latest: raise _BadRecord("Unknown archived revision.")
        with _root(self.root) as store,_directory(self.pid,store) as project:
            doc,stamp=_manifest(project,self.pid,n,include_provenance=include_provenance)
            if doc["model"].get("schema")!="courtyard-ring-v1": raise _BadRecord("Unexpected archival lineage.")
            return {**doc,"current_revision":self.latest,"lineage_read_only":True},stamp
    def archive_asset(self,n,name):
        self.archived(n)
        with _root(self.root) as store,_directory(self.pid,store) as project,_directory(f"revision-{n}",project) as folder:
            return _read_regular(folder,name,_ASSET_LIMITS[name])[0]
    def get_asset(self,kind):
        rec,_,_,_=self.head()
        name,mime=ASSET_KIND[kind]
        with _root(self.root) as store,_directory(self.pid,store) as project,_directory(f"revision-{self.latest}",project) as folder:
            content,_=_read_regular(folder,name,ASSETS[name])
        if digest(content)!=rec["assets"][name]: raise _BadRecord("Split asset seal mismatch.")
        ext={"step":"step","glb":"glb","split-plan":"svg"}.get(kind)
        return content,mime, None if ext is None else f"archi-five-room-r{self.latest}.{ext}"
    def summary(self):
        record,old,_,geometry=self.head(native=True)
        model=record["model"]
        layers=[{"id":k,"label":k.replace("_"," ").title()} for k in geometry]
        return {"id":self.pid,"title":old["title"],"revision":self.latest,"current_revision":self.latest,
                "latest_revision":self.latest,"lineage_read_only":True,"profile":"saved-north-split","model":model,"layers":layers,
                "source":record["source"],"policy":record["policy"],"operation":record["operation"],
                "export_formats":["step","glb","split-plan","split-plan-dxf"]+(["split-plan-a3"] if fits_a3(geometry,self.latest) else []),"project_features":{"north_divider_review":True,"north_divider_moves_remaining":MAX_DIVIDER_MOVES,"north_divider_moves_limit":MAX_DIVIDER_MOVES,"north_walk_door_review":True,"north_walk_door_moves_remaining":1},
                "warnings":["Saved five-room concept. Native Plan, 3D, full geometry exports and up to eight measured North divider moves and one measured North walk doorway move. General editing, restore and full drawing sets are unavailable."],
                "checks":{"solids":len(geometry),"volume_mm3":sum(s.Volume() for s in geometry.values())}}
    def timeline(self,chat=False):
        rec,_,stamp,_=self.head()
        rows=[]
        for n in range(1,self.latest):
            doc,t=self.archived(n)
            if chat:
                from intent import operation_summary
                rows.append({"revision":n,"operation":doc["operation"],"summary":operation_summary(doc["operation"])})
            else:
                rows.append({"revision":n,"current":False,"operation":doc["operation"]["type"],"updated_at":_time(t)})
        if chat: rows.append({"revision":self.latest,"operation":rec["operation"],"summary":"Saved two North rooms and their separate walk doorways."})
        else: rows.append({"revision":self.latest,"current":True,"operation":rec["operation"]["type"],"updated_at":_time(stamp)})
        return {"id":self.pid,"current_revision":self.latest,"complete":True,
                **({"turns":rows} if chat else {"revisions":rows[::-1]})}

def split_project(root,pid):
    _require_id(pid)
    try:
        with _root(root) as store,_directory(pid,store) as project:
            n=_current(project)
            data,_=raw(project,n)
            probe=parsed(data)
    except (_BadRecord,ValueError,UnicodeError):
        return None  # Legacy path independently rejects malformed records; never opens older head.
    if probe.get("format")!=FORMAT:
        return None
    return SplitProject(root,pid,n,digest(data))

def list_projects(root,*,local_authority=None):
    rows=[]
    with _root(root) as store:
        for pid in _names(store):
            if not _UUID4.fullmatch(pid):
                continue
            try:
                era=local_authority(root,pid) if local_authority is not None else None
                if era is not None:
                    stamp,listing=era.listing()
                    rows.append((stamp,pid,listing))
                    continue
                with _directory(pid,store) as folder:
                    n=_current(folder)
                    data,stamp=raw(folder,n)
                    record=parsed(data)
                    if record.get("format")!=FORMAT:
                        old,stamp=_manifest(folder,pid,n)
                    else:
                        _,old,stamp,_=SplitProject(root,pid,n,digest(data)).head()
            except (ValueError,TypeError,KeyError,AttributeError):
                continue
            rows.append((stamp,pid,{"id":pid,"title":old["title"],"current_revision":n,
                                   "source_kind":old["source"]["kind"],"updated_at":_time(stamp)}))
    rows.sort(key=lambda row:(-row[0],row[1]))
    return {"projects":[row[2] for row in rows]}
