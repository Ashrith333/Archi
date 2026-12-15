"""Local-authority five-room reader for up to eight divider moves and one North walk doorway move."""
import math

from courtyard_lineage import Registry,Entry,LineageError,matching_ref,seals,strict_int
from courtyard_local_authority import HEAD,MAX,committed_reference,writer
from north_split_adapter import GRAPH,DIVIDER,render_checked,json_bytes,Refused,NATIVE_STAGES
from north_split_review import eligible
from north_split_store import ASSETS,ASSET_KIND,raw,parsed
from project_library import (_root,_directory,_time,_read_regular,_require_id,_BadRecord,ProjectIndexError)
from section_view import cut_section
from north_divider_move import MAX_DIVIDER_MOVES,shift
import north_walk_door_move as door_move
import north_compound_review as compound
from five_room_a3_plan import fits_a3

FORMAT="archi-five-room-followon-v1"
OP="courtyard_north_divider_move"
FIELDS={"format","id","revision","previous","split","operation","source","policy","model","assets"}
OP_FIELDS={"type","base_revision","delta_mm"}
STAGES={FORMAT:"divider-edit",door_move.FORMAT:"door-edit",compound.FORMAT:"compound-edit"}
QUOTAS={"divider-edit":MAX_DIVIDER_MOVES,"door-edit":door_move.LIMIT}

def physical_operation(op,n):
    if (type(op) is not dict or set(op)!=OP_FIELDS or op["type"]!=OP or not strict_int(op["base_revision"],n)
        or type(op["delta_mm"]) is not int or not op["delta_mm"] or abs(op["delta_mm"])>30000):
        raise LineageError("This does not describe one whole-millimetre move of the saved North divider.")
    return op["delta_mm"]

class FiveRoomRegistry(Registry):
    def used(self,stage):
        return sum(r.stage==stage or (r.stage=="compound-edit" and stage in QUOTAS) for r in self._entries)

    def _entry(self,project,n):
        data,_=raw(project,n)
        candidate=parsed(data)
        fmt=candidate.get("format")
        edit_format=isinstance(fmt,str) and fmt in STAGES
        if self._split is None or n<=self._split:
            if edit_format: raise LineageError("An edit requires a saved five-room predecessor.")
            return super()._entry(project,n)
        # A short explicit chain retains the sealed original split.
        if (not 1<=n-self._split<=MAX_DIVIDER_MOVES+door_move.LIMIT or not edit_format or set(candidate)!=FIELDS
            or candidate["id"]!=self.pid or not strict_int(candidate["revision"],n)):
            raise LineageError("Unknown follow-on revision schema.")
        prior=self._entries[n-2]
        split=self._entries[self._split-1]
        if (prior.stage not in NATIVE_STAGES or prior.schema!=GRAPH
            or not matching_ref(candidate["previous"],n-1,prior.raw)
            or not matching_ref(candidate["split"],self._split,split.raw)
            or candidate["source"]!=prior.doc["source"] or candidate["policy"]!=prior.doc["policy"]):
            raise LineageError("The edit must preserve the exact sealed source, its provenance and protection.")
        seals(candidate,ASSETS)
        stage=STAGES[fmt]
        charges=QUOTAS if stage=="compound-edit" else (stage,)
        if any(self.used(kind)>=QUOTAS[kind] for kind in charges):
            raise LineageError("Saved event exceeded its own independently bounded move quota.")
        try:
            if stage=="divider-edit":
                delta=physical_operation(candidate["operation"],n-1)
                fresh=shift(prior.doc["model"],side="east" if delta>0 else "west",mm=abs(delta))
            elif stage=="door-edit":
                opening,delta=door_move.operation(candidate["operation"],n-1)
                fresh=door_move.move(prior.doc["model"],opening,delta)
            else:
                fresh,_=compound.replay(candidate["operation"],prior.doc["model"],n-1)
        except (Refused,ValueError,TypeError,KeyError) as exc:
            raise LineageError("The saved operation is outside the checked geometry envelope.") from exc
        if json_bytes(candidate["model"])!=json_bytes(fresh):
            raise LineageError("The saved graph differs from the independently replayed edit.")
        return Entry(data,GRAPH,stage,candidate,candidate["assets"])

def geometry(reader,n):
    row=reader._at(n)
    if row.schema!=GRAPH: raise LineageError("Revision does not use the five-room profile.")
    old=reader._at(reader._split-1)
    prior=reader._at(reader._split)
    base=eligible(old.doc)
    if base is None: raise LineageError("The saved source is ineligible.")
    original,bodies=render_checked(base[0],prior.doc["request"],prior.doc["model"])
    if row.stage=="split":return original,bodies
    # Derive the cumulative displacement from the validated selected graph,
    # not the selected operation alone or the current project's latest head.
    def divider_x(doc):
        rect,=(w["rect_mm"] for w in doc["model"]["walls"] if w["id"]==DIVIDER)
        return rect[0]
    total=divider_x(row.doc)-divider_x(prior.doc)
    bodies={**bodies,DIVIDER:bodies[DIVIDER].translate((total,0,0))}
    def host_portals(doc):
        return [p for p in doc["model"]["portals"] if p["host"]==door_move.HOST]
    if host_portals(row.doc)!=host_portals(prior.doc):
        bodies[door_move.HOST]=door_move.native_host(row.doc["model"])
    cut=cut_section(bodies,axis="z",coordinate_mm=1000,revision=n)
    return {"graph":row.doc["model"],"section":cut},bodies

class ReadProject:
    def __init__(self,registry):
        self.registry=registry
        self.root,self.pid,self.latest=registry.root,registry.pid,registry.latest
    def is_native(self,n):
        return self.registry._at(n).schema==GRAPH
    def _stamp(self,n):
        with _root(self.root) as store,_directory(self.pid,store) as project:
            return raw(project,n)[1]
    def archived(self,n,**unused):
        if self.is_native(n): raise LineageError("This revision must use its native five-room renderer.")
        return {**self.registry.read(n),"current_revision":self.latest,"lineage_read_only":True},self._stamp(n)
    def archive_asset(self,n,name):
        self.archived(n)
        return self.registry.asset(n,name)
    def head(self):
        return self.registry.read(self.latest)
    def summary(self,n):
        prior=self.registry.read(self.registry._split-1)
        record=self.registry.read(n)
        _,shapes=geometry(self.registry,n)
        remaining=MAX_DIVIDER_MOVES-self.registry.used("divider-edit")
        door_remaining=door_move.LIMIT-self.registry.used("door-edit")
        features={"north_divider_review":remaining>0,"north_divider_moves_remaining":remaining,
                  "north_divider_moves_limit":MAX_DIVIDER_MOVES,"north_walk_door_review":door_remaining>0,
                  "north_walk_door_moves_remaining":door_remaining} if n==self.latest else {}
        return {"id":self.pid,"title":prior["title"],"revision":n,"current_revision":self.latest,"latest_revision":self.latest,
                "lineage_read_only":True,"profile":"saved-north-split","model":record["model"],
                "layers":[{"id":k,"label":k.replace("_"," ").title()} for k in shapes],
                "source":record["source"],"policy":record["policy"],"operation":record["operation"],
                "export_formats":["step","glb","split-plan","split-plan-dxf"]+(["split-plan-a3"] if fits_a3(shapes,n) else []),
                "project_features":features,
                "warnings":["Saved five-room concept. Plan, 3D and scoped CAD exports. Only bounded moves of the North divider and one North walk door are available; restore and other editing are unavailable."],
                "checks":{"solids":len(shapes),"volume_mm3":math.fsum(v.Volume() for v in shapes.values())}}
    def get_asset(self,kind,n):
        name,mime=ASSET_KIND[kind]
        body=self.registry.asset(n,name)
        ext={"step":"step","glb":"glb","split-plan":"svg"}.get(kind)
        return body,mime,f"archi-five-room-r{n}.{ext}" if ext else None
    def timeline(self,chat=False):
        entries=[]
        for n in range(1,self.latest+1):
            row=self.registry.read(n)
            op=row["operation"]
            if chat:
                from intent import operation_summary
                if op["type"]==OP:
                    east=op["delta_mm"]>0
                    summary=f"Moved the North divider {abs(op['delta_mm'])} mm {'east' if east else 'west'}. Both doors stayed fixed."
                elif op["type"]==door_move.OP:
                    delta=op["delta_mm"]
                    model=row["model"]
                    portal=next(p for p in model["portals"] if p["id"]==op["opening"])
                    room=next(r["name"] for r in model["rooms"] if r["id"]==portal["nodes"][0])
                    summary=f"Moved the {room} walk doorway {abs(delta)} mm {'east' if delta>0 else 'west'}. The other doorway and divider stayed fixed."
                elif op["type"]==compound.OP:
                    room=next(r["name"] for r in row["model"]["rooms"] if r["id"]==op["room"])
                    summary=f"Widened {room} to {op['target_width_mm']} mm clear and centered its walk doorway in one revision."
                elif self.is_native(n):
                    summary="Saved two North rooms and their separate walk doorways."
                else:
                    summary=operation_summary(op)
                entries.append({"revision":n,"operation":op,"summary":summary})
            else:
                entries.append({"revision":n,"current":n==self.latest,"operation":op["type"],"updated_at":_time(self._stamp(n))})
        return {"id":self.pid,"current_revision":self.latest,"complete":True,
                **({"turns":entries} if chat else {"revisions":entries[::-1]})}
    def listing(self):
        old=self.registry.read(self.registry._split-1)
        stamp=self._stamp(self.latest)
        return stamp,{"id":self.pid,"title":old["title"],"current_revision":self.latest,
                      "source_kind":old["source"]["kind"],"updated_at":_time(stamp)}

def project(root,pid):
    _require_id(pid)
    try:
        with _root(root) as store,_directory(pid,store) as directory:
            pointer=_read_regular(directory,"current",MAX)[0]
        if not pointer.startswith(b"{"):return None
        if parsed(pointer).get("format")!=HEAD:return None
    except (_BadRecord,ProjectIndexError,ValueError,UnicodeError):
        return None  # integer path stays unchanged and independently rejects malformed JSON pointers
    with writer(root,pid,exclusive=False):
        found=FiveRoomRegistry(root,pid,committed_reference=committed_reference)
        if not found._split: raise LineageError("No five-room lineage is available under this authority.")
        return ReadProject(found)
