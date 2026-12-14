"""Lower-layer peer for one split and return lineage. Not used by product routes or writers."""
from copy import deepcopy
from dataclasses import dataclass
import re

from courtyard_interior import prepare as interior_edit, check_scope
from layer_locks import require_editable
from north_split_adapter import GRAPH, typed_graph, json_bytes
from north_split_review import eligible
from north_split_store import FORMAT as SPLIT,ASSETS as SPLIT_ASSETS,digest,raw,parsed
from project_library import (_root,_directory,_names,_current,_manifest,_read_regular,_require_id,
                             _REV,_MAX_ENTRIES,_ASSET_LIMITS,_BadRecord)

FORMAT="archi-courtyard-post-split-v1"
PROFILE="archi-wrapped-editable-v1"
V1="courtyard-ring-v1"
ASSETS={k:_ASSET_LIMITS[k] for k in ("model.step","model.glb","mesh.json")}
ANCHOR_FIELDS={"revision","sha256"}
WRAPPER_FIELDS={"format","id","revision","model","v1","stage","previous","split","return_to","assets"}
V1_FIELDS={"id","revision","model","source","policy","design_context","operation","checks"}
SPLIT_FIELDS={"format","id","revision","model","source","policy","request","operation","source_manifest_sha256","assets"}
SHA=re.compile("[0-9a-f]{64}")

class LineageError(ValueError):
    """The requested revision cannot be safely resolved in this lineage."""

def canonical_manifest(*args,**kwargs):
    try:
        return _manifest(*args,**kwargs)
    except _BadRecord as exc:
        raise LineageError("Invalid canonical V1 record.") from exc

def strict_int(n,value):
    return type(n) is int and n==value

def sha(value):
    return type(value) is str and SHA.fullmatch(value) is not None

def ref(n,value):
    return {"revision":n,"sha256":digest(value)}

def matching_ref(data,n,value):
    return (type(data) is dict and set(data)==ANCHOR_FIELDS and strict_int(data["revision"],n)
            and sha(data["sha256"]) and data==ref(n,value))

def seals(record,formats):
    assets=record.get("assets")
    if type(assets) is not dict or set(assets)!=set(formats) or not all(sha(v) for v in assets.values()):
        raise LineageError("Malformed asset registry.")

@dataclass(frozen=True)
class Entry:
    raw:bytes
    schema:str
    stage:str
    doc:dict
    assets:dict | None

class Registry:
    """Bounded, read-only validated snapshot; no generic importer or route dispatch."""
    def __init__(self,root,pid,*,trusted_head=None,committed_reference=None):
        _require_id(pid)
        self.root,self.pid=root,pid
        self._committed_reference=committed_reference
        self._entries=[]
        self._split=None
        with _root(root) as store,_directory(pid,store) as project:
            snapshot=None
            if committed_reference is None:
                latest=_current(project)
                hidden=None
            else:
                if trusted_head is not None:
                    raise LineageError("Choose one authority source, not two.")
                snapshot,hidden=committed_reference(project,pid)
                latest=snapshot["revision"]
                trusted_head=snapshot
            if not 1<=latest<=_MAX_ENTRIES: raise LineageError("Unsupported revision count.")
            names=[int(m[1]) for name in _names(project) if (m:=_REV.fullmatch(name))]
            # Only the authority reader may establish a single prepared folder
            # as invisible. It must match a separately tied pending record.
            if hidden is not None:
                if hidden!=latest+1 or names.count(hidden)!=1:
                    raise LineageError("Invalid unpublished ancestry.")
                names.remove(hidden)
            if sorted(names)!=list(range(1,latest+1)):
                raise LineageError("Missing, orphaned or truncated revision ancestry.")
            payload,_=raw(project,latest)
            if trusted_head is not None and not matching_ref(trusted_head,latest,payload):
                raise LineageError("Saved head differs from the trusted high-water mark.")
            for n in range(1,latest+1):
                self._entries.append(self._entry(project,n))
            if self._entries[-1].stage in ("return","editable") and trusted_head is None:
                raise LineageError("Wrapped current revision requires an independent trusted high-water mark.")
            if committed_reference is None:
                stable=_current(project)==latest
            else:
                stable=committed_reference(project,pid)[0]==snapshot
            if not stable or raw(project,latest)[0]!=payload:
                raise LineageError("Saved lineage changed while reading.")
        self.latest=latest
        self.head_ref=ref(latest,payload)
    def _entry(self,project,n):
        data,_=raw(project,n)
        doc=parsed(data)
        if doc.get("id")!=self.pid or not strict_int(doc.get("revision"),n):
            raise LineageError("Revision envelope identity mismatch.")
        fmt=doc.get("format")
        if "format" not in doc:
            if self._split is not None:
                raise LineageError("Unwrapped editable revision after the split.")
            old,_=canonical_manifest(project,self.pid,n,include_provenance=True)
            if old["model"].get("schema")!=V1: raise LineageError("Unsupported lineage source.")
            return Entry(data,V1,"legacy",old,None)
        if fmt==SPLIT:
            if self._split is not None or n<2 or set(doc)!=SPLIT_FIELDS:
                raise LineageError("Unsupported extra or malformed split revision.")
            before=self._entries[-1]
            if (doc["policy"]!={"exterior_locked":True} or doc["source"]!=before.doc["source"]
                or not isinstance(doc["model"],dict) or doc["model"].get("schema")!=GRAPH
                or doc["operation"]!={"type":"courtyard_north_split","base_revision":n-1}
                or doc["source_manifest_sha256"]!=digest(before.raw)):
                raise LineageError("Split changes source, policy or ancestry.")
            seals(doc,SPLIT_ASSETS)
            try:
                base=eligible(before.doc)
                if not base or json_bytes(typed_graph(base[0],doc["request"]))!=json_bytes(doc["model"]):
                    raise LineageError("Split differs from the exact verified graph.")
            except (ValueError,TypeError,AttributeError,KeyError) as exc:
                raise LineageError("Invalid typed split graph.") from exc
            self._split=n
            return Entry(data,GRAPH,"split",doc,doc["assets"])
        if fmt!=FORMAT or self._split is None or set(doc)!=WRAPPER_FIELDS or doc["model"]!={"schema":PROFILE}:
            raise LineageError("Unknown, malformed or misplaced lineage schema.")
        before=self._entries[-1]
        split=self._entries[self._split-1]
        target=self._entries[self._split-2]
        if (not matching_ref(doc["previous"],n-1,before.raw)
            or not matching_ref(doc["split"],self._split,split.raw)
            or not matching_ref(doc["return_to"],self._split-1,target.raw)):
            raise LineageError("Wrapper ancestry does not match sealed revision bytes.")
        seals(doc,ASSETS)
        inner=doc["v1"]
        if type(inner) is not dict or set(inner)!=V1_FIELDS or inner["id"]!=self.pid or not strict_int(inner["revision"],n):
            raise LineageError("Malformed canonical editable graph record.")
        validated,_=canonical_manifest(project,self.pid,n,include_provenance=True,wrapped=data)
        if validated["model"].get("schema")!=V1:
            raise LineageError("Wrapped model is not the editable V1 schema.")
        if validated["source"]!=target.doc["source"] or validated["policy"]!=target.doc["policy"] or validated["policy"]!=split.doc["policy"]:
            raise LineageError("Return lineage cannot reset source or weaken active protection.")
        if validated["design_context"]!=target.doc["design_context"]:
            raise LineageError("Return lineage cannot replace reviewed design context.")
        if doc["stage"]=="return" and n==self._split+1:
            if (validated["model"]!=target.doc["model"] or validated["checks"]!=target.doc["checks"]
                or validated["operation"]!={"type":"courtyard_restore","restored_from":self._split-1}):
                raise LineageError("Return is not exactly the sealed editable predecessor.")
            validated["operation"]={"type":"courtyard_return_to_editable","from_split":self._split,"returned_to":self._split-1}
        elif doc["stage"]=="editable" and n>self._split+1 and before.stage in ("return","editable"):
            op=validated["operation"]
            action=op["type"]
            if action=="courtyard_interior_screen_add":
                command="add",op["screen"]
            elif action=="courtyard_interior_passage_move":
                command="move",op["to_station_mm"]
            else:
                raise LineageError("This edit type is not enabled for the wrapped lineage.")
            try:
                model,exact=interior_edit(before.doc["model"],command)
                check_scope(before.doc["model"],model)
                require_editable(before.doc["model"],model,before.doc["policy"].get("layer_locks",[]))
            except (TypeError,ValueError,KeyError) as exc:
                raise LineageError("Wrapped ordinary edit fails its typed scope.") from exc
            if model!=validated["model"] or {**exact,"origin":"chat"}!=op:
                raise LineageError("Wrapped revision does not match its stated ordinary edit.")
        else:
            raise LineageError("Invalid transition after split.")
        return Entry(data,V1,doc["stage"],validated,doc["assets"])
    def _at(self,n=None):
        n=self.latest if n is None else n
        if type(n) is not int or not 1<=n<=self.latest:
            raise LineageError("Revision is outside this validated lineage.")
        return self._entries[n-1]
    def read(self,n=None):
        return deepcopy(self._at(n).doc)
    def history(self):
        return [{"revision":n,"schema":r.schema,"stage":r.stage,"operation":r.doc["operation"]["type"]}
                for n,r in enumerate(self._entries,1)]
    def asset(self,n,kind):
        entry=self._at(n)
        allow=SPLIT_ASSETS if entry.schema==GRAPH else ASSETS
        if kind not in allow: raise LineageError("Asset is not available for the selected profile.")
        with _root(self.root) as store,_directory(self.pid,store) as project:
            if self._committed_reference is None:
                stable=_current(project)==self.latest
            else:
                stable=self._committed_reference(project,self.pid)[0]==self.head_ref
            if (not stable or raw(project,self.latest)[0]!=self._entries[-1].raw or raw(project,n)[0]!=entry.raw):
                raise LineageError("Saved lineage changed; reopen it before fetching assets.")
            with _directory(f"revision-{n}",project) as folder:
                payload,_=_read_regular(folder,kind,allow[kind])
        if entry.assets is not None and digest(payload)!=entry.assets[kind]:
            raise LineageError("Saved asset digest mismatch.")
        return payload
