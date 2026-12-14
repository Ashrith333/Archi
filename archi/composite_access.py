"""Private workflow adapter for a typed composite or a safely hidden prepared head."""
import json
import math

from composite_authority import FORMAT, PROFILE, exact_registry, preflight
from courtyard_lineage import LineageError
from courtyard_local_authority import HEAD, MAX, PENDING_PATH, exists, read_pending
from north_split_store import ASSET_KIND, parsed, raw
from project_library import ProjectIndexError, _BadRecord, _directory, _read_regular, _root, _time

VIEW="saved-six-room-composite"

class Access:
    def __init__(self,registry,pending=False):
        self.registry=registry
        self.latest=registry.latest
        self.pending=pending

    def is_native(self,n):
        return n==self.registry.saved

    def head(self):
        return self.registry.read()

    def archived(self,n,**kwargs):
        if self.is_native(n):raise LineageError("Use the typed composite renderer for this revision.")
        item=self.registry.read(n)
        with _root(self.registry.root) as root,_directory(self.registry.pid,root) as project:
            _,stamp=raw(project,n)
        return {**item,"current_revision":self.latest,"lineage_read_only":True},stamp

    def archive_asset(self,n,name):
        if self.is_native(n):raise LineageError("Use the typed export for this revision.")
        return self.registry.asset(n,name)

    def summary(self,n=None,*,derived_dxf=False):
        n=self.latest if n is None else n
        if not self.is_native(n):return self.archived(n)[0]
        item=self.registry.read(n); prior=self.registry.read(n-1)
        _,bodies,_=preflight(prior,item["request"])
        shapes=json.loads(self.registry.asset(n,"mesh.json"))
        if {v.get("layer") for v in shapes}!=set(bodies):
            raise LineageError("Saved composite mesh does not match its named layers.")
        return {"id":self.registry.pid,"title":prior["title"],"revision":n,
                "latest_revision":self.latest,"current_revision":self.latest,"lineage_read_only":True,
                "profile":VIEW,"model":item["model"],"policy":item["policy"],"source":item["source"],
                "operation":item["operation"],"export_formats":["step","glb","split-plan"]+(["split-plan-dxf"] if derived_dxf else []),
                "project_features":{},"checks":{"solids":len(bodies),"volume_mm3":math.fsum(v.Volume() for v in bodies.values())},
                "layers":[{"id":k,"label":k.replace("_"," ").title()} for k in bodies],
                "warnings":["This measured six-room revision is view and export only. Edit, restore and general drawing sheets are unavailable."]}

    def derived_dxf(self,n):
        if not self.is_native(n) or self.pending:
            raise LineageError("Choose a committed native six-room revision.")
        from composite_derived_plan import export
        entry=self.registry.read(n); prior=self.registry.read(n-1)
        _,named,_=preflight(prior,entry["request"])
        raw,_,_=self.get_asset("step",n)
        return export(raw,named,n)

    def get_asset(self,kind,n):
        if not self.is_native(n) or kind not in ASSET_KIND:raise LineageError("That composite export is unavailable.")
        path,mime=ASSET_KIND[kind]
        ext={"step":"step","glb":"glb","split-plan":"svg"}.get(kind)
        return self.registry.asset(n,path),mime,f"archi-six-room-r{n}.{ext}" if ext else None

    def listing(self):
        doc=self.registry.read(self.latest-1 if self.is_native(self.latest) else self.latest)
        with _root(self.registry.root) as root,_directory(self.registry.pid,root) as project:
            _,stamp=raw(project,self.latest)
        return stamp,{"id":self.registry.pid,"title":doc["title"],"current_revision":self.latest,
                      "source_kind":doc["source"]["kind"],"updated_at":_time(stamp)}

    def timeline(self,chat=False):
        from intent import operation_summary
        rows=[]
        with _root(self.registry.root) as root,_directory(self.registry.pid,root) as project:
            for n in range(1,self.latest+1):
                item=self.registry.read(n)
                _,stamp=raw(project,n)
                if chat:
                    summary=("Saved measured North and West splits as one six-room revision. Original exterior and court stayed fixed."
                             if self.is_native(n) else operation_summary(item["operation"]))
                    rows.append({"revision":n,"operation":item["operation"],"summary":summary})
                else:
                    rows.append({"revision":n,"operation":item["operation"]["type"],"current":n==self.latest,
                                 "updated_at":_time(stamp)})
        return {"id":self.registry.pid,"current_revision":self.latest,"complete":True,
                **({"turns":rows} if chat else {"revisions":rows[::-1]})}

def open_access(root,pid):
    """Early typed dispatch. Never reinterpret a recognized invalid composite as V1."""
    with _root(root) as store:
        # Optional classifier, not the authority for a missing project. Let
        # the established project route retain its normal not-found behavior.
        if not exists(store,pid):return None
        try:
            with _directory(pid,store) as project:
                return _classify(root,pid,project)
        except (_BadRecord,ProjectIndexError) as exc:
            # Linked, writable or otherwise unanchored records remain
            # unavailable (404), including after the composite is recognized.
            # Never run the generic renderer against a recognized bad record.
            raise LineageError("Saved revision is unavailable.") from exc


def _classify(root,pid,project):
    pointer=_read_regular(project,"current",MAX)[0]
    if pointer.startswith(b"{"):
        row=parsed(pointer)
        n=row.get("committed",{}).get("revision") if type(row.get("committed")) is dict else None
        if row.get("format")!=HEAD or type(n) is not int or not 1<=n<=9999:return None
        entry=parsed(raw(project,n)[0])
        if entry.get("format")==FORMAT:
            registry=exact_registry(root,pid)
            if registry.saved!=n:raise LineageError("Composite authority changed.")
            return Access(registry)
        return None
    if not exists(project,PENDING_PATH):return None
    # A legacy source with an unresolved journal is transiently read-only.
    # No operation will use a prepared revision as its current project.
    pending=read_pending(project,pid)
    if pending is not None:
        n=pending["after"]["revision"]
        if exists(project,f"revision-{n}") and parsed(raw(project,n)[0]).get("format")!=FORMAT:
            return None
        return Access(exact_registry(root,pid),pending=True)
    return None

def recover_at_start(root):
    """Only anchored, known pending transitions; leave corrupt records unchanged."""
    from courtyard_local_authority import recover_locked, writer
    from composite_authority import source_ref
    from project_library import _names, _UUID4
    outcomes=[]
    with _root(root) as store:
        for pid in _names(store):
            if not _UUID4.fullmatch(pid):continue
            try:
                with _directory(pid,store) as project:
                    if not exists(project,PENDING_PATH):continue
                access=open_access(root,pid)
                if access is None:continue  # Another typed profile owns this journal.
                with writer(root,pid) as project:
                    outcomes.append(recover_locked(project,pid,read=source_ref))
            except (OSError,ValueError,TypeError,KeyError):
                outcomes.append("unavailable")
    return tuple(outcomes)
