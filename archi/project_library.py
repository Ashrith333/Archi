"""Local-only project index over app-owned revision manifests, not source files."""
from __future__ import annotations

import math
import v4_chain
import v4_door_pair
from copy import deepcopy
import v4_host_shift
import json
import os
import re
import stat
from contextlib import contextmanager
from datetime import datetime, timezone

from model import InputError, is_courtyard, validate
from courtyard_ring import SIDES as COURTYARD_SIDES, METHOD as COURTYARD_METHOD, SOLID_CAP as COURTYARD_SOLIDS, validate_graph as courtyard_validate
from intent import move_context, operation_summary
import courtyard_interior as interior
import courtyard_underlay as underlay
import courtyard_authoring as authoring
import courtyard_atomic as atomic
import courtyard_resize as court_resize
import courtyard_room_link as room_link
import courtyard_snapshot as snapshot
from rules import policy_for
from layer_locks import target as layer_lock_target, catalog as layer_lock_catalog
from short_courtyard_brief import METHOD as SHORT_COURTYARD_METHOD, validate_saved_review
import door_aperture
import interior_chat
import dxf_interior_selection as dxf_interior
import rect_window_aperture
from window_assembly import PROFILE, MARK as WINDOW_MARK
from design_context import context_for
from courtyard_window import FIELDS as COURTYARD_WINDOW_FIELDS
from courtyard_glazing import PROFILE as COURTYARD_GLAZING_PROFILE, pane_ids as glazing_pane_ids, scope_id as glazing_scope_id
from courtyard_roof import PROFILE as COURTYARD_ROOF_PROFILE, SCOPE as COURTYARD_ROOF_SCOPE, ROOF_LAYERS
from window_assembly import PROFILE as COURTYARD_FRAME_PROFILE, layer_id as courtyard_frame_layer
import pdf_width_review as vector_width
import dxf_shell_review as dxf_shell
import raster_bim
import raster_bim_pair
from partition import partition_profile, valid_partition_mark, valid_partition_door_mark

_UUID4 = re.compile(r"[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}")
_REV = re.compile(r"revision-([1-9][0-9]{0,10})")
_MARK = re.compile(r"[DW][0-9]{1,4}")
_HASH = re.compile(r"[0-9a-f]{64}")
_GUID = re.compile(r"[0-3][A-Za-z0-9_$]{21}")
def raster_provenance(record, model, *, initial=False):
    if isinstance(record,dict) and record.get("profile") in raster_bim_pair.PROFILES:
        return raster_bim_pair.provenance(record,model,initial=initial)
    return raster_bim.provenance(record,model,initial=initial)


_KINDS = {"brief", "pdf", "dxf", "ifc", raster_bim.SOURCE, snapshot.SOURCE, authoring.SOURCE}
_BRIEF_METHOD = "deterministic-written-brief-v1"
_IFC_SCALES = {"mm": 1, "cm": 10, "m": 1000, "inch": 25.4, "inches": 25.4,
               "foot": 304.8, "feet": 304.8}
_DXF_SCALES = {"mm": 1, "cm": 10, "m": 1000, "in": 25.4, "ft": 304.8}
_DXF_PROFILES = ("ARCHI ENVELOPE V1", "ARCHI ENVELOPE V2", "ARCHI ENVELOPE V3", "ARCHI ENVELOPE V4")
IFC_PARTITION_MAP_KEYS={"partition_global_ids","partition_opening_global_ids"}
_WALL_IDS = {"south", "north", "west", "east"}
_ASSET_LIMITS = {"mesh.json": 16*1024**2, "model.step": 64*1024**2,
                 "sheets.pdf": 16*1024**2, "model.glb": 32*1024**2}
_MAX_ENTRIES = 4096
_MAX_MANIFEST = 262144
_MAX_REV = 99_999_999_999
_GRAPH_DIMS = ("length","depth","thickness","height","slab")
_OPENING_DIMS = ("center","width","height","base")


class ProjectIndexError(InputError):
    """The configured local store cannot be indexed safely."""


class _BadRecord(ValueError):
    pass


def _owned(s):
    return s.st_uid==os.geteuid() and not (s.st_mode & 0o022)


@contextmanager
def _directory(name, parent=None):
    try:
        fd=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=parent)
    except OSError as exc:
        raise _BadRecord("Directory unavailable.") from exc
    try:
        s=os.fstat(fd)
        if not stat.S_ISDIR(s.st_mode) or not _owned(s):
            raise _BadRecord("Directory is not app-owned.")
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _root(path):
    if not hasattr(os,"geteuid") or not hasattr(os,"O_NOFOLLOW") or not hasattr(os,"O_DIRECTORY"):
        raise ProjectIndexError("A POSIX file store is required for the local project library.")
    try:
        with _directory(path) as fd:
            yield fd
    except _BadRecord as exc:
        raise ProjectIndexError("The app-owned local project store is unavailable.") from exc


def _names(fd):
    try:
        with os.scandir(fd) as it:
            for index, entry in enumerate(it):
                if index >= _MAX_ENTRIES:
                    raise ProjectIndexError("The local project store exceeds this listing limit.")
                yield entry.name
    except OSError as exc:
        raise ProjectIndexError("The local project store cannot be listed safely.") from exc


def _read_regular(parent, name, max_bytes):
    def valid(s):
        return stat.S_ISREG(s.st_mode) and _owned(s) and s.st_nlink==1 and 0<=s.st_size<=max_bytes
    try:
        before=os.stat(name,dir_fd=parent,follow_symlinks=False)
        if not valid(before):
            raise _BadRecord("Invalid local file type, owner, or size.")
        fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK,dir_fd=parent)
        try:
            after=os.fstat(fd)
            if not valid(after) or (before.st_dev,before.st_ino)!=(after.st_dev,after.st_ino):
                raise _BadRecord("Local file changed during secure open.")
            with os.fdopen(fd,"rb",closefd=False) as handle:
                data=handle.read(max_bytes+1)
            if len(data)>max_bytes:
                raise _BadRecord("Local file exceeds the allowed size.")
            return data,after.st_mtime_ns
        finally:
            os.close(fd)
    except OSError as exc:
        raise _BadRecord("Local file cannot be opened safely.") from exc


def _pairs(items):
    obj={}
    for key,value in items:
        if key in obj:
            raise _BadRecord("Duplicate JSON key.")
        obj[key]=value
    return obj


def _constant(_):
    raise _BadRecord("Non-finite JSON constant.")


def _is_number(x, bound):
    return type(x) in (int,float) and -bound <= x <= bound


def _current(project):
    raw,_=_read_regular(project,"current",16)
    if not re.fullmatch(rb"[1-9][0-9]{0,10}\n?",raw):
        raise _BadRecord("Invalid committed revision pointer.")
    return int(raw)


def _source_kind(raw):
    if not isinstance(raw,dict) or not isinstance(raw.get("sha256"),str) or not _HASH.fullmatch(raw["sha256"]):
        raise _BadRecord("Missing app source fingerprint.")
    kind=raw.get("kind")
    return kind if isinstance(kind,str) and kind in _KINDS else "unknown"


def _source(raw, model, *, include_provenance=False):
    kind = _source_kind(raw)
    src = {"kind": kind}
    if include_provenance is not True:
        return src
    src["sha256"] = raw["sha256"]
    if kind==raster_bim.SOURCE:
        src["raster_bim"]=raster_provenance(raw.get("raster_bim"),model)
    if kind=="pdf" and "pdf_width_review" in raw:
        src["pdf_width_review"]=vector_width.provenance(raw["pdf_width_review"],model)
    brief_methods=(COURTYARD_METHOD,SHORT_COURTYARD_METHOD) if is_courtyard(model) else (_BRIEF_METHOD,)
    if kind=="brief" and raw.get("method") in brief_methods:
        src["method"]=raw["method"]
    if kind=="dxf" and "dxf_shell_review" in raw:
        src["dxf_shell_review"]=dxf_shell.provenance(raw["dxf_shell_review"],model)
    if kind=="dxf" and isinstance(raw.get("dxf"),dict):
        info=raw["dxf"]
        profile,unit,scale=(info.get(k) for k in ("profile","source_length_unit","mm_per_source_unit"))
        if (profile in _DXF_PROFILES and isinstance(unit,str) and unit in _DXF_SCALES
                and _is_number(scale,1000) and scale==_DXF_SCALES[unit]):
            src["dxf"]={"profile":profile,"source_length_unit":unit,"mm_per_source_unit":scale}
    if kind != "ifc" or not isinstance(raw.get("ifc"), dict):
        return src
    info=raw["ifc"]
    unit=info.get("source_length_unit")
    scale=info.get("mm_per_source_unit")
    origin=info.get("source_wcs_southwest_ffl_mm")
    walls,openings=info.get("wall_global_ids"),info.get("opening_global_ids")
    if (info.get("schema")!="IFC4" or not isinstance(unit,str) or unit not in _IFC_SCALES
            or not _is_number(scale,1000) or scale!=_IFC_SCALES[unit]
            or not isinstance(origin,list) or len(origin)!=3
            or not all(_is_number(v,1e11) and abs(v)<1e11 for v in origin)
            or not isinstance(walls,dict) or walls.keys()!=_WALL_IDS
            or not isinstance(openings,dict) or openings.keys()!={o["id"] for o in model["openings"]}):
        return src
    gids=[*walls.values(),*openings.values()]
    extra={}
    if IFC_PARTITION_MAP_KEYS & info.keys():
        parts,doors=info.get("partition_global_ids"),info.get("partition_opening_global_ids")
        if (not isinstance(parts,dict) or not 1<=len(parts)<=2 or not all(valid_partition_mark(k) for k in parts)
                or not isinstance(doors,dict) or len(doors)!=len(parts) or not all(valid_partition_door_mark(k) for k in doors)
                or openings.keys() & doors.keys()):
            return src
        gids+=list(parts.values())+list(doors.values())
        extra={"partition_global_ids":parts,"partition_opening_global_ids":doors}
    if not all(isinstance(g,str) and _GUID.fullmatch(g) for g in gids) or len(set(gids))!=len(gids):
        return src
    src["ifc"]={"schema":"IFC4","source_length_unit":unit,"mm_per_source_unit":scale,
                "source_wcs_southwest_ffl_mm":origin,"wall_global_ids":walls,"opening_global_ids":openings,
                **extra}
    return src


def _operation(op,n):
    if not isinstance(op,dict):
        raise _BadRecord("Missing revision operation.")
    kind=op.get("type")
    if kind=="import" and n==1:
        return {"type":"import"}
    if kind=="design_context_update" and n>1:
        return {"type":kind}
    if kind=="rules_update" and n>1 and type(op.get("exterior_locked")) is bool:
        result={"type":kind,"exterior_locked":op["exterior_locked"]}
        if op.get("origin")=="chat":
            result["origin"]="chat"
        return result
    if kind=="layer_lock_update" and n>1 and type(op.get("locked")) is bool:
        k,i=layer_lock_target(op.get("target"))
        return {"type":kind,"target":{"kind":k,"id":i},"locked":op["locked"]}
    if kind=="courtyard_underlay_add" and n>1 and op.get("profile")==underlay.PROFILE:
        return {"type":kind,"profile":underlay.PROFILE}
    if kind==room_link.TYPE and n>1 and op.get("origin")=="chat":
        host,nodes,station,height=(op.get(k) for k in ("host","nodes","station_mm","height_mm"))
        if (op.get("opening")!=room_link.PORTAL or not isinstance(host,str)
                or re.fullmatch(r"room_divider_(?:northeast|southeast|southwest|northwest)",host) is None
                or not isinstance(nodes,list) or len(nodes)!=2 or not all(k in tuple("room_"+s for s in COURTYARD_SIDES) for k in nodes)
                or not isinstance(station,list) or len(station)!=2 or not all(_is_number(x,30_000) and x>0 for x in station)
                or station[1]-station[0]<600 or not _is_number(height,30_000) or height<1800):
            raise _BadRecord("Invalid room-to-room passage operation.")
        return {"type":kind,"origin":"chat","opening":room_link.PORTAL,"host":host,"nodes":nodes,
                "station_mm":station,"height_mm":height}
    if kind==court_resize.TYPE and n>1 and op.get("origin")=="chat":
        a,b=op.get("from_mm"),op.get("to_mm")
        if (not all(isinstance(pair,list) and len(pair)==2 and all(_is_number(v,30_000) and v>=800 for v in pair)
                    for pair in (a,b)) or max(abs(x-y) for x,y in zip(a,b))<=1e-6):
            raise _BadRecord("Invalid measured court resize operation.")
        return {"type":kind,"origin":"chat","from_mm":a,"to_mm":b}
    if kind=="courtyard_restore":
        r=op.get("restored_from")
        if type(r) is int and 0<r<n:
            return {"type":kind,"restored_from":r}
    if kind=="restore":
        r=op.get("restored_from")
        if type(r) is int and 0<r<n:
            return {"type":"restore","restored_from":r}
    if kind in ("courtyard_interior_screen_add","courtyard_interior_passage_move") and n>1:
        if op.get("layer")!=interior.LAYER or op.get("origin")!="chat":
            raise _BadRecord("Invalid courtyard interior operation.")
        result={"type":kind,"layer":interior.LAYER,"origin":"chat"}
        if kind=="courtyard_interior_screen_add":
            if not isinstance(op.get("screen"),dict):
                raise _BadRecord("Missing added interior screen.")
            result["screen"]=op["screen"]
        else:
            a,b=op.get("from_station_mm"),op.get("to_station_mm")
            if (not _is_number(a,30_000) or not _is_number(b,30_000) or min(a,b)<=0 or abs(a-b)<=1e-6
                    or op.get("room") not in tuple("room_"+side for side in COURTYARD_SIDES)
                    or op.get("opening")!=interior.PASSAGE_ID):
                raise _BadRecord("Invalid interior passage move.")
            result.update(opening=interior.PASSAGE_ID,room=op["room"],from_station_mm=a,to_station_mm=b)
        return result
    if kind=="courtyard_room_roof_apply" and n>1:
        if (op.get("profile")!=COURTYARD_ROOF_PROFILE or op.get("scope")!=COURTYARD_ROOF_SCOPE
                or op.get("layers")!=list(ROOF_LAYERS) or op.get("origin")!="chat"):
            raise _BadRecord("Invalid courtyard roof operation.")
        return {"type":kind,"profile":COURTYARD_ROOF_PROFILE,"scope":COURTYARD_ROOF_SCOPE,
                "layers":list(ROOF_LAYERS),"origin":"chat"}
    if kind=="courtyard_window_glaze" and n>1:
        mark=op.get("opening")
        if (not isinstance(mark,str) or not re.fullmatch(r"W[0-9]{1,4}",mark) or op.get("origin")!="chat"
                or op.get("profile")!=COURTYARD_GLAZING_PROFILE or op.get("scope")!=glazing_scope_id(mark)
                or op.get("layers")!=glazing_pane_ids(mark)):
            raise _BadRecord("Invalid courtyard glazing operation.")
        return {"type":kind,"opening":mark,"profile":COURTYARD_GLAZING_PROFILE,
                "scope":glazing_scope_id(mark),"layers":glazing_pane_ids(mark),"origin":"chat"}
    if kind=="courtyard_window_group_move" and n>1:
        host,delta,rows=(op.get(key) for key in ("host","delta_mm","members"))
        if (host not in tuple("outside_"+side for side in COURTYARD_SIDES) or not _is_number(delta,30_000)
                or not delta or not isinstance(rows,list) or len(rows)!=2 or op.get("origin")!="chat"):
            raise _BadRecord("Invalid courtyard window group operation.")
        members=[]
        for row in rows:
            if (not isinstance(row,dict) or row.keys()!={"opening","from_mm","to_mm"}
                    or not isinstance(row["opening"],str) or not re.fullmatch(r"W[0-9]{1,4}",row["opening"])
                    or not all(_is_number(row[k],30_000) and row[k]>0 for k in ("from_mm","to_mm"))):
                raise _BadRecord("Invalid courtyard window group member.")
            members.append(dict(row))
        return {"type":kind,"host":host,"delta_mm":delta,"members":members,"origin":"chat"}
    if kind=="courtyard_window_frame_apply" and n>1:
        opening,host=op.get("opening"),op.get("host")
        if (not isinstance(opening,str) or not re.fullmatch(r"W[0-9]{1,4}",opening)
                or host not in tuple("outside_"+side for side in COURTYARD_SIDES)
                or op.get("profile")!=COURTYARD_FRAME_PROFILE or op.get("layer")!=courtyard_frame_layer(opening)
                or op.get("origin")!="chat"):
            raise _BadRecord("Invalid courtyard frame operation.")
        return {"type":kind,"opening":opening,"host":host,"profile":COURTYARD_FRAME_PROFILE,
                "layer":courtyard_frame_layer(opening),"origin":"chat"}
    if kind=="courtyard_window_width" and n>1:
        mark,host=op.get("opening"),op.get("host")
        before,after=op.get("from_width_mm"),op.get("to_width_mm")
        if (not isinstance(mark,str) or not re.fullmatch(r"W[0-9]{1,4}",mark)
                or host not in tuple("outside_"+side for side in COURTYARD_SIDES)
                or any(not _is_number(w,30_000) or w<300 for w in (before,after))
                or abs(before-after)<=1e-6 or op.get("origin")!="chat"):
            raise _BadRecord("Invalid courtyard width operation.")
        return {"type":kind,"opening":mark,"host":host,"from_width_mm":before,"to_width_mm":after,"origin":"chat"}
    if kind==atomic.TYPE and n>1 and op.get("origin")=="chat":
        steps=op.get("steps")
        if (not isinstance(steps,list) or len(steps)!=2 or not all(isinstance(s,dict) for s in steps)
                or [s.get("type") for s in steps]!=["courtyard_entry_relocate","courtyard_window_add"]):
            raise _BadRecord("Invalid ordered courtyard edit batch.")
        return {"type":kind,"steps":[_operation(s,n) for s in steps],"origin":"chat"}
    if kind=="courtyard_window_add" and n>1:
        row=op.get("window")
        if (not isinstance(row,dict) or row.keys()!=COURTYARD_WINDOW_FIELDS
                or not isinstance(row.get("id"),str) or not re.fullmatch(r"W[0-9]{1,4}",row["id"])
                or row.get("host") not in tuple("outside_"+side for side in COURTYARD_SIDES)
                or row.get("axis") not in ("x","y")
                or not all(_is_number(row[k],30_000) and row[k]>0 for k in ("center_mm","width_mm","height_mm","sill_mm"))
                or op.get("opening")!=row["id"] or op.get("host")!=row["host"] or op.get("origin")!="chat"):
            raise _BadRecord("Invalid courtyard window operation.")
        return {"type":kind,"opening":row["id"],"host":row["host"],"window":dict(row),"origin":"chat"}
    if kind=="courtyard_entry_relocate" and n>1:
        old,new=op.get("from_side"),op.get("to_side")
        if (old not in COURTYARD_SIDES or new not in COURTYARD_SIDES or old==new
                or op.get("portal")!="portal_entry" or op.get("origin")!="chat"):
            raise _BadRecord("Invalid courtyard entrance operation.")
        return {"type":kind,"from_side":old,"to_side":new,"portal":"portal_entry","origin":"chat"}
    if kind=="window_assembly_apply" and n>1 and op.get("origin")=="chat" and op.get("profile")==PROFILE:
        wall,openings=op.get("wall"),op.get("openings")
        if (not isinstance(wall,str) or wall not in _WALL_IDS or not isinstance(openings,list)
                or not 1<=len(openings)<=2 or not all(isinstance(x,str) and WINDOW_MARK.fullmatch(x) for x in openings)
                or openings!=sorted(set(openings))):
            raise _BadRecord("Invalid window assembly operation.")
        return {"type":kind,"wall":wall,"openings":openings,"profile":PROFILE,"origin":"chat"}
    if kind=="window_group_shift" and n>1 and op.get("origin")=="chat":
        wall,delta,rows=(op.get(key) for key in ("wall","delta_mm","members"))
        if (not isinstance(wall,str) or wall not in _WALL_IDS or not _is_number(delta,1e6)
                or not delta or not isinstance(rows,list) or not 1<=len(rows)<=60):
            raise _BadRecord("Invalid window group operation.")
        members=[]
        for row in rows:
            if not isinstance(row,dict) or row.keys()!={"opening","from_mm","to_mm"}:
                raise _BadRecord("Invalid window group member.")
            mark=row["opening"]
            if (not isinstance(mark,str) or not re.fullmatch(r"W[0-9]{1,4}",mark)
                    or not all(_is_number(row[k],1e6) for k in ("from_mm","to_mm"))):
                raise _BadRecord("Invalid window group member.")
            members.append(dict(row))
        return {"type":kind,"wall":wall,"delta_mm":delta,"members":members,"origin":"chat"}
    if kind==door_aperture.TYPE and n>1 and op.keys()=={"type","aperture","origin"} and op["origin"]=="chat":
        return {"type":kind,"aperture":door_aperture.typed(op["aperture"]),"origin":"chat"}
    if kind==rect_window_aperture.TYPE and n>1 and op.keys()=={"type","aperture","origin"} and op["origin"]=="chat":
        return {"type":kind,"aperture":rect_window_aperture.typed(op["aperture"]),"origin":"chat"}
    if kind=="opening_center_shift":
        label=op.get("opening")
        numbers=("from_mm","to_mm","delta_mm")
        if isinstance(label,str) and _MARK.fullmatch(label) and all(_is_number(op.get(k),1e6) for k in numbers):
            result={"type":"opening_center_shift","opening":label,**{k:op[k] for k in numbers}}
            if op.get("origin")=="chat":
                result["origin"]="chat"
            return result
    if kind in ("partition_add","partition_remove","partition_doorway_move") and n>1:
        part=op.get("partition_id")
        if valid_partition_mark(part):
            if kind=="partition_add" and op.get("origin")=="chat":
                row=interior_chat.typed(op.get("partition"))
                if row["id"]!=part or op.keys()!={"type","partition_id","partition","origin"}:
                    raise _BadRecord("Invalid signed interior partition operation.")
                return {"type":kind,"partition_id":part,"partition":row,"origin":"chat"}
            if kind=="partition_add" and op.get("origin")==dxf_interior.ORIGIN:
                if op.keys()!={"type","partition_id","origin","partition","selection"}:
                    raise _BadRecord("Invalid measured partition addition.")
                return dict(op)
            if kind!="partition_doorway_move":
                return {"type":kind,"partition_id":part}
            label=op.get("opening")
            numbers=("from_mm","to_mm","delta_mm")
            if valid_partition_door_mark(label) and all(_is_number(op.get(k),1e6) for k in numbers):
                result={"type":kind,"partition_id":part,"opening":label,**{k:op[k] for k in numbers}}
                if op.get("origin")=="chat":
                    result["origin"]="chat"
                return result
    raise _BadRecord("Invalid revision operation.")


def verify_v4_shift(base,doc):
    """Canonical replay before publication and again for historical reads."""
    op=doc["operation"]
    request={k:op[k] for k in ("partition_id","opening","shift_axis","delta_mm")}
    proposal=v4_host_shift.propose(base["model"],request)
    volume=doc["checks"]["volume_mm3"]
    if type(volume) is not float or not math.isclose(volume,v4_chain._volume(proposal["model"]),
                                                    rel_tol=1e-12,abs_tol=1e-5):
        raise InputError("Unexpected volume for the adjusted partition assembly.")
    expected=dict(base,revision=base["revision"]+1,model=proposal["model"],
                  operation=dict(proposal["operation"],origin="chat"),
                  checks=dict(solids=7,volume_mm3=volume))
    v4_chain._same(doc,expected)
    return expected["operation"]


def _v4_raw(project,n):
    with _directory(f"revision-{n}",project) as folder:
        data,_=_read_regular(folder,"revision.json",_MAX_MANIFEST)
    return json.loads(data.decode("utf-8"),object_pairs_hook=_pairs,parse_constant=_constant)


def _pair_base(project,pid):
    """Only the exact locked R1 → three doorway edits → R5 host shift."""
    raw=_v4_raw(project,5)
    if raw["operation"]["type"]!=v4_host_shift.TYPE:
        raise InputError("Review both doorways after a verified revision 5 partition shift.")
    base=v4_chain.verified_prefix(project,pid,4)
    verify_v4_shift(base,raw)
    validate(raw["model"])
    return raw


def _door_tail(project,pid,n):
    """Forward only, no recursive links or unbounded reads. Pin caller's directory FD."""
    if not 7<=n<=v4_door_pair.MAX_FOLLOWUP or _current(project)<n:
        raise InputError(v4_door_pair.LIMIT)
    prior=_center_base(project,pid)
    for i in range(7,n+1):
        row=_v4_raw(project,i)
        tag=row["operation"]["type"]
        v4_door_pair.check_tail_tag(i,tag)
        if tag=="design_context_update":
            v4_door_pair.replay_context(prior,row)
            if not math.isclose(row["checks"]["volume_mm3"],v4_chain._volume(row["model"]),
                                rel_tol=1e-12,abs_tol=1e-5):
                raise InputError("Invalid context volume.")
        else:
            verify_pair(prior,row)
        prior=row
    return prior


def door_head(root,pid,n):
    _require_id(pid)
    if n>=v4_door_pair.MAX_FOLLOWUP:
        raise InputError(v4_door_pair.LIMIT)
    try:
        with _root(root) as store, _directory(pid,store) as project:
            v4_chain._same(_current(project),n)
            prior=_door_tail(project,pid,n)
            v4_chain._same(_current(project),n)
            return prior
    except (KeyError,ValueError,TypeError,IndexError,AttributeError,OverflowError,RecursionError) as exc:
        raise InputError("Follow-ups require a verified locked R7 midpoint and only reviewed door or brief updates.") from exc


def pair_head(root,pid,*,center=False):
    _require_id(pid)
    try:
        with _root(root) as store, _directory(pid,store) as project:
            n=6 if center else 5
            v4_chain._same(_current(project),n)
            prior=_center_base(project,pid) if center else _pair_base(project,pid)
            v4_chain._same(_current(project),n)
            return prior
    except (KeyError,ValueError,TypeError,IndexError,AttributeError,OverflowError,RecursionError) as exc:
        if center:
            raise InputError("Center a doorway immediately after the locked revision 6 pair.") from exc
        raise InputError("A locked revision 5 spanning shift and exact prior doorway history are required.") from exc


def _center_base(project,pid):
    prior=_v4_raw(project,6)
    if prior["operation"]["type"]!=v4_door_pair.PAIR:
        raise InputError("Review a saved doorway pair before centering.")
    verify_pair(_pair_base(project,pid),prior)
    return prior


def verify_pair(base,row):
    expected=v4_door_pair.replay(base,row)
    validate(expected["model"])
    if not math.isclose(expected["checks"]["volume_mm3"],v4_chain._volume(expected["model"]),
                        rel_tol=1e-12,abs_tol=1e-5):
        raise InputError("The doorway pair disagrees with the measured assembly.")
    return expected["operation"]


def _v4_reference(project,pid,n):
    # No recursion through arbitrary operator-supplied links.
    row=_v4_raw(project,n)
    v4_chain._same([row["id"],row["revision"]],[pid,n])
    kind=row["operation"]["type"]
    if kind in v4_door_pair.NEXT:
        if n<8:
            raise _BadRecord("Invalid follow-up revision.")
        return _door_tail(project,pid,n)
    if kind==v4_door_pair.CENTER:
        if n!=7:
            raise _BadRecord("Invalid midpoint revision.")
        verify_pair(_center_base(project,pid),row)
    elif kind==v4_door_pair.PAIR:
        if n!=6:
            raise _BadRecord("Invalid pair revision.")
        verify_pair(_pair_base(project,pid),row)
    elif kind==v4_host_shift.TYPE:
        if not 2<=n<=5:
            raise _BadRecord("Invalid shift revision.")
        verify_v4_shift(v4_chain.verified_prefix(project,pid,n-1),row)
    return row


def _v4_guard_ordinary(prev,row,*,restore_from=None):
    """Additional V4-only delta guard after normal manifest checks.

    Caller supplies prior raw row. For restore use a validated historic source
    (not the latest model); leave context and registry restore rules to V14.
    All other actions retain their existing validators and station guards.
    """
    try:
        v4_chain._same([row["id"],row["revision"]],[prev["id"],prev["revision"]+1])
        op=row["operation"]
        tag=op["type"]
        v4_door_pair.require(tag not in (v4_host_shift.TYPE,*v4_door_pair.TYPED),"Typed path required.")
        if tag=="restore":
            v4_chain._same([restore_from["id"],restore_from["revision"]],[row["id"],op["restored_from"]])
            v4_chain._same(restore_from["model"],row["model"])
            return
        def arms(model):
            return [p for p in model["partitions"] if p.get("topology") in ("spanning","branch")]
        if tag!="partition_doorway_move":
            v4_chain._same(arms(prev["model"]),arms(row["model"]))
            return
        expected=deepcopy(prev["model"])
        matches=[p for p in expected["partitions"] if p["id"]==op["partition_id"]]
        v4_door_pair.require(len(matches)==1,"Wrong host.")
        door=matches[0]["doorway"]
        before=door["center"]
        after=op["to_mm"]
        v4_door_pair.require(type(after) in (int,float) and 0<after<1e6 and after!=before,"Bad station.")
        canonical=dict(type=tag,opening=door["id"],partition_id=matches[0]["id"],
                       from_mm=before,to_mm=after,delta_mm=after-before)
        if "origin" in op:
            canonical["origin"]="chat"
            v4_door_pair.require(type(after) is float,"Chat station must be a float.")
        v4_chain._same(op,canonical)
        door["center"]=after
        v4_chain._same(row["model"],expected)
        v4_chain._same(row["source"],prev["source"])
        v4_chain._same(row["policy"],prev["policy"])
    except (ValueError,KeyError,TypeError,IndexError,OverflowError,AttributeError,RecursionError) as exc:
        raise InputError("Unverified legacy doorway change.") from exc


def _manifest(project, pid, n, *, include_provenance=False, wrapped=None):
    with _directory(f"revision-{n}",project) as folder:
        data,mtime=_read_regular(folder,"revision.json",_MAX_MANIFEST)
    try:
        doc=json.loads(data.decode("utf-8"),object_pairs_hook=_pairs,parse_constant=_constant)
        if wrapped is not None:
            if data!=wrapped or doc.get("model")!={"schema":"archi-wrapped-editable-v1"}:
                raise _BadRecord("Wrapped revision changed during validation.")
            doc=doc["v1"]
        if not isinstance(doc,dict) or doc.get("id")!=pid or type(doc.get("revision")) is not int or doc["revision"]!=n:
            raise _BadRecord("Manifest does not match the project and revision.")
        raw=doc["model"]
        if is_courtyard(raw):
            model=courtyard_validate(raw)
            kind=_source_kind(doc["source"])
            if not ((kind=="brief" and doc["source"].get("method") in (COURTYARD_METHOD,SHORT_COURTYARD_METHOD))
                    or (kind in (snapshot.SOURCE,authoring.SOURCE) and set(doc["source"])=={"kind","sha256"})):
                raise _BadRecord("Courtyard source must be a reviewed concept, measured DXF or validated snapshot.")
        else:
            if "schema" in raw:
                raise _BadRecord("Unknown saved model schema.")
            model={k:raw[k] for k in _GRAPH_DIMS}
            model["openings"]=[]
            if not isinstance(raw["openings"],list) or len(raw["openings"])>60:
                raise _BadRecord("Invalid opening list.")
            for op in raw["openings"]:
                if not isinstance(op.get("id"),str) or not _MARK.fullmatch(op["id"]):
                    raise _BadRecord("Invalid opening identifier.")
                model["openings"].append({k:op[k] for k in ("id","wall",*_OPENING_DIMS)})
            if "partitions" in raw:
                model["partitions"]=raw["partitions"]
            if "window_assemblies" in raw:
                model["window_assemblies"]=raw["window_assemblies"]
            validate(model)
            topology=partition_profile(model.get("partitions",[]))
            source_claim=_source(doc["source"],model,include_provenance=True)
            source_profile=source_claim.get("dxf",{}).get("profile")
            authored=source_profile in ("ARCHI ENVELOPE V3","ARCHI ENVELOPE V4")
            if (topology>=3 or authored) and source_profile!=f"ARCHI ENVELOPE V{topology}":
                raise _BadRecord("Authored divider topology requires matching Envelope V3/V4 source evidence.")
        if "pdf_width_review" in doc["source"]:
            if _source_kind(doc["source"])!="pdf" or is_courtyard(model):
                raise _BadRecord("Width adjudication requires matching vector PDF model evidence.")
            vector_width.provenance(doc["source"]["pdf_width_review"],model)
        if _source_kind(doc["source"])==raster_bim.SOURCE or "raster_bim" in doc["source"]:
            if (_source_kind(doc["source"])!=raster_bim.SOURCE or is_courtyard(model)
                    or doc["source"].keys()!={"kind","sha256","raster_bim"}):
                raise _BadRecord("Raster evidence belongs to the explicit measured rectangular profile only.")
            raster_provenance(doc["source"]["raster_bim"],model,initial=n==1)
            if n==1 and not policy_for(doc)["exterior_locked"]:
                raise _BadRecord("The reviewed raster model must start with its exterior locked.")
        if "dxf_shell_review" in doc["source"]:
            if _source_kind(doc["source"])!="dxf" or is_courtyard(model) or "dxf" in doc["source"]:
                raise _BadRecord("The contour review belongs only to its explicit rectangular DXF shell.")
            dxf_shell.provenance(doc["source"]["dxf_shell_review"],model,initial=n==1)
            if n==1 and not policy_for(doc)["exterior_locked"]:
                raise _BadRecord("The reviewed DXF shell must start with its exterior locked.")
        source=_source(doc["source"],model,include_provenance=include_provenance)
        raw_ifc=doc["source"].get("ifc")
        declared_partition=(isinstance(raw_ifc,dict) and bool(IFC_PARTITION_MAP_KEYS & raw_ifc.keys()))
        if declared_partition or (_source_kind(doc["source"])=="ifc" and n==1 and model.get("partitions")):
            proof=_source(doc["source"],model,include_provenance=True).get("ifc",{})
            if not IFC_PARTITION_MAP_KEYS<=proof.keys():
                raise _BadRecord("Imported IFC partition provenance is incomplete or malformed.")
            if n==1:
                parts=model.get("partitions",[])
                if (not 1<=len(parts)<=2 or any("doorway" not in p or "topology" in p for p in parts)
                        or set(proof["partition_global_ids"])!={p["id"] for p in parts}
                        or set(proof["partition_opening_global_ids"])!={p["doorway"]["id"] for p in parts}):
                    raise _BadRecord("Imported IFC partition source identities disagree with the first authored model.")
        if doc["operation"].get("type") in v4_door_pair.NEXT:
            if wrapped is not None or n<8:
                raise _BadRecord("Invalid doorway follow-up history.")
            v4_chain._same(_door_tail(project,pid,n),doc)
            operation=doc["operation"]
        elif doc["operation"].get("type")==v4_door_pair.CENTER:
            if wrapped is not None or n!=7 or _current(project)<n:
                raise _BadRecord("Invalid doorway midpoint history.")
            operation=verify_pair(_center_base(project,pid),doc)
        elif doc["operation"].get("type")==v4_door_pair.PAIR:
            if wrapped is not None or n!=6 or _current(project)<n:
                raise _BadRecord("Invalid attached doorway history.")
            operation=verify_pair(_pair_base(project,pid),doc)
        elif doc["operation"].get("type")==v4_host_shift.TYPE:
            if wrapped is not None or not 2<=n<=5:
                raise _BadRecord("Invalid authored divider history.")
            base=v4_chain.verified_prefix(project,pid,n-1)
            operation=verify_v4_shift(base,doc)
        else:
            operation=_operation(doc["operation"],n)
            if not is_courtyard(model) and n>1 and topology==4:
                previous=_v4_reference(project,pid,n-1)
                restored=(_v4_reference(project,pid,operation["restored_from"])
                          if operation["type"]=="restore" else None)
                _v4_guard_ordinary(previous,doc,restore_from=restored)
        if is_courtyard(model) and operation["type"] not in ("import","design_context_update","rules_update","layer_lock_update","courtyard_entry_relocate","courtyard_window_add","courtyard_window_width","courtyard_window_frame_apply","courtyard_window_group_move","courtyard_window_glaze","courtyard_room_roof_apply","courtyard_interior_screen_add","courtyard_interior_passage_move","courtyard_restore","courtyard_underlay_add",court_resize.TYPE,room_link.TYPE,atomic.TYPE):
            raise _BadRecord("This courtyard schema does not support the archived operation.")
        if operation["type"]==room_link.TYPE:
            record=model.get("room_link")
            if (not is_courtyard(model) or record is None or
                    any(operation[k]!=record[k] for k in ("host","nodes","station_mm","height_mm"))):
                raise _BadRecord("Internal room passage operation disagrees with the saved graph.")
        if operation["type"]==court_resize.TYPE and (
                not is_courtyard(model) or _source_kind(doc["source"])!=authoring.SOURCE
                or model.get("room_roof") or court_resize.dims(model)!=operation["to_mm"]):
            raise _BadRecord("Measured court resize operation conflicts with its archived model or source.")
        if operation["type"]=="courtyard_restore" and not is_courtyard(model):
            raise _BadRecord("Courtyard restore requires a courtyard project.")
        if operation["type"] in ("courtyard_interior_screen_add","courtyard_interior_passage_move"):
            screen=model.get("interior_screen")
            if not is_courtyard(model) or screen is None:
                raise _BadRecord("Interior operation has no courtyard screen.")
            if operation["type"]=="courtyard_interior_screen_add":
                if operation["screen"]!=screen:
                    raise _BadRecord("Interior screen operation disagrees with the saved graph.")
                operation["screen"]=screen
            elif (screen["room"]!=operation["room"] or
                    screen.get("passage",{}).get("station_mm")!=operation["to_station_mm"]):
                raise _BadRecord("Interior passage operation disagrees with the saved graph.")
        if operation["type"]=="courtyard_room_roof_apply" and (not is_courtyard(model) or not model.get("room_roof")):
            raise _BadRecord("Courtyard roof operation disagrees with the saved graph.")
        if operation["type"]=="courtyard_window_glaze" and (not is_courtyard(model)
                or [row["opening"] for row in model.get("glazing",[])]!=[operation["opening"]]):
            raise _BadRecord("Courtyard glazing operation disagrees with its saved owning window.")
        if operation["type"]=="courtyard_window_group_move" and (not is_courtyard(model) or move_context(model,operation) is None):
            raise _BadRecord("Courtyard window group disagrees with the saved current stations.")
        if operation["type"]=="courtyard_window_frame_apply":
            windows=model.get("windows",[])
            frames=model.get("window_assemblies",[])
            if (not is_courtyard(model) or len(frames)!=1
                    or frames[0]["opening"]!=operation["opening"]
                    or not any(w["id"]==operation["opening"] and w["host"]==operation["host"] for w in windows)):
                raise _BadRecord("Courtyard frame operation disagrees with the saved graph.")
        if operation["type"]=="courtyard_window_width" and (not is_courtyard(model) or not any(
                (row["id"],row["host"],row["width_mm"])==(operation["opening"],operation["host"],operation["to_width_mm"])
                for row in model.get("windows",[]))):
            raise _BadRecord("Courtyard width operation disagrees with the saved graph.")
        if operation["type"]==atomic.TYPE:
            move,window=operation["steps"]
            if (not is_courtyard(model) or model["input"]["entry_side"]!=move["to_side"]
                    or window["window"] not in model.get("windows",[])):
                raise _BadRecord("Ordered courtyard edit disagrees with its saved entrance or named aperture.")
        if operation["type"]=="courtyard_window_add" and (not is_courtyard(model)
                or operation["window"] not in model.get("windows",[])):
            raise _BadRecord("Courtyard window operation disagrees with the saved graph.")
        if operation["type"]=="courtyard_entry_relocate" and (not is_courtyard(model)
                or operation["to_side"]!=model["input"]["entry_side"]):
            raise _BadRecord("Courtyard entrance operation disagrees with the saved graph.")
        if operation["type"]=="window_group_shift" and move_context(model,operation) is None:
            raise _BadRecord("Window group members disagree with the saved geometry.")
        if operation["type"]=="window_assembly_apply":
            wall_marks={o["id"] for o in model["openings"] if o["wall"]==operation["wall"]}
            frames={o["opening"] for o in model.get("window_assemblies",[])}
            if not set(operation["openings"])<=wall_marks & frames:
                raise _BadRecord("Window assembly operation disagrees with the saved geometry.")
        rule=policy_for(doc)
        if operation["type"] in ("courtyard_entry_relocate","courtyard_window_add","courtyard_window_width","courtyard_window_frame_apply","courtyard_window_group_move","courtyard_window_glaze","courtyard_room_roof_apply",court_resize.TYPE,atomic.TYPE) and rule["exterior_locked"]:
            raise _BadRecord("A courtyard exterior change cannot occur while exterior is locked.")
        if operation["type"]=="layer_lock_update":
            key=layer_lock_target(operation["target"])
            if (key not in layer_lock_catalog(model) or "layer_locks" not in rule
                    or (operation["target"] in rule["layer_locks"])!=operation["locked"]):
                raise _BadRecord("Saved layer lock operation and policy disagree.")
        exterior_marks=door_aperture.reservations({"model":model,**{k:doc[k] for k in (door_aperture.REGISTRY,) if k in doc}})
        if (door_aperture.REGISTRY in doc and
                (n<=1 or not door_aperture.supported({"model":model,"source":doc["source"]}))):
            raise _BadRecord("An unsupported project has exterior door mark reservations.")
        if operation["type"]==door_aperture.TYPE and (
                operation["aperture"] not in model.get("openings",[]) or
                operation["aperture"]["id"] not in exterior_marks or rule["exterior_locked"]):
            raise _BadRecord("Saved door aperture disagrees with its model or exterior rules.")
        window_marks=rect_window_aperture.reservations(doc)
        if (rect_window_aperture.REGISTRY in doc and
                (n<=1 or not rect_window_aperture.supported({"model":model,"source":doc["source"]}))):
            raise _BadRecord("An unsupported project has exterior window mark reservations.")
        if operation["type"]==rect_window_aperture.TYPE and (
                operation["aperture"] not in model.get("openings",[]) or
                operation["aperture"]["id"] not in window_marks or rule["exterior_locked"] or
                any(frame["opening"]==operation["aperture"]["id"] for frame in model.get("window_assemblies",[]))):
            raise _BadRecord("Saved window aperture disagrees with its unfilled geometry or exterior rules.")
        if operation["type"]=="partition_add" and operation.get("origin")=="chat":
            registry=doc.get("partition_registry")
            parts=registry.get("parts") if isinstance(registry,dict) else None
            if (not interior_chat.supported({"model":model,"source":doc["source"]}) or
                    operation["partition"] not in model.get("partitions",[]) or
                    not isinstance(parts,list) or len(parts)>256 or
                    not all(valid_partition_mark(mark) for mark in parts) or
                    parts!=sorted(set(parts)) or operation["partition_id"] not in parts):
                raise _BadRecord("Saved interior partition does not match the reviewed model and reserved mark.")
        if operation["type"]=="partition_add" and operation.get("origin")==dxf_interior.ORIGIN:
            p=operation["partition"]
            dxf_interior.record(operation["selection"],p,doc["source"])
            registry=doc.get("partition_registry",{})
            if (not rule["exterior_locked"] or p not in model.get("partitions",[]) or
                    operation["partition_id"]!=p["id"] or p["id"] not in registry.get("parts",[]) or
                    p["doorway"]["id"] not in registry.get("doors",[])):
                raise _BadRecord("Saved measured partition does not match the verified model or mark reservations.")
        design=context_for(doc)
        if operation["type"]=="design_context_update" and "design_context" not in doc:
            raise _BadRecord("Context operation lacks saved design context.")
        if operation["type"]=="rules_update" and operation["exterior_locked"]!=rule["exterior_locked"]:
            raise _BadRecord("Saved rule operation and project policy disagree.")
        checks=doc["checks"]
        solid_count,volume=checks["solids"],checks["volume_mm3"]
        expected_count=(COURTYARD_SOLIDS+len(model.get("window_assemblies",[]))+6*len(model.get("glazing",[]))+(4 if model.get("room_roof") else 0)+(1 if model.get("interior_screen") else 0) if is_courtyard(model)
                        else 5+len(model.get("partitions",[]))+len(model.get("window_assemblies",[])))
        if type(solid_count) is not int or solid_count!=expected_count or not _is_number(volume,1e18) or volume<=0:
            raise _BadRecord("Invalid saved geometry checks.")
        summary={
            "id":pid,"title":_title(pid),"revision":n,"model":model,
            "checks":{"solids":solid_count,"volume_mm3":volume},"operation":operation,
            "source":source,"warnings":[],"planner":"Saved Archi revision","policy":rule,"design_context":design,
        }
        if exterior_marks:
            summary[door_aperture.REGISTRY]=exterior_marks
        if window_marks:
            summary[rect_window_aperture.REGISTRY]=window_marks
        if "room_link_host_reservation" in doc:
            owner=doc["room_link_host_reservation"]
            if (not is_courtyard(model) or not isinstance(owner,str)
                    or re.fullmatch(r"room_divider_(?:northeast|southeast|southwest|northwest)",owner) is None
                    or model.get("room_link",{}).get("host",owner)!=owner):
                raise _BadRecord("Invalid reserved room passage ownership.")
            summary["room_link_host_reservation"]=owner
        elif operation["type"]==room_link.TYPE:
            raise _BadRecord("Internal room passage is missing its reserved host.")
        if "underlay" in doc:
            if not is_courtyard(model) or n<=1:
                raise _BadRecord("A control outline must be attached to a saved courtyard.")
            summary["underlay"]=underlay.validate_record(doc["underlay"],model)
        elif operation["type"]=="courtyard_underlay_add":
            raise _BadRecord("Control outline operation is missing its reference.")
        if "courtyard_reserved_windows" in doc:
            marks=doc["courtyard_reserved_windows"]
            if (not is_courtyard(model) or not isinstance(marks,list) or len(marks)>256
                    or any(not isinstance(w,str) or not re.fullmatch(r"W[0-9]{1,4}",w) for w in marks)
                    or marks!=sorted(set(marks))):
                raise _BadRecord("Invalid reserved window marks.")
            summary["courtyard_reserved_windows"]=marks
        if _source_kind(doc["source"])==snapshot.SOURCE:
            if not is_courtyard(model):
                raise _BadRecord("Portable snapshots require a courtyard model.")
            summary["snapshot_provenance"]=snapshot.provenance_for(model,doc["snapshot_provenance"])
        elif "snapshot_provenance" in doc:
            raise _BadRecord("Unexpected transferred snapshot provenance.")
        if _source_kind(doc["source"])==authoring.SOURCE:
            if not is_courtyard(model):
                raise _BadRecord("Measured courtyard provenance requires a courtyard model.")
            summary["authoring_provenance"]=authoring.validate_provenance(doc["authoring_provenance"])
            if ((summary["authoring_provenance"]["profile"]==authoring.PROFILE_OFFSET)
                    !=("court_center_mm" in model["input"])):
                raise _BadRecord("Measured DXF profile disagrees with its saved court center.")
            if n==1 and (not rule["exterior_locked"] or rule.get("layer_locks") or
                         24+len(model.get("windows",[]))!=summary["authoring_provenance"]["measured_entities"]
                         or set(model)&{"room_roof","interior_screen","window_assemblies","glazing","room_link"}):
                raise _BadRecord("Initial measured DXF must match its locked, bare measured profile.")
        elif "authoring_provenance" in doc:
            raise _BadRecord("Unexpected measured courtyard DXF provenance.")
        if is_courtyard(model) and doc["source"].get("method")==SHORT_COURTYARD_METHOD:
            summary["courtyard_review"]=validate_saved_review(doc["courtyard_review"],model,n,operation)
        elif "courtyard_review" in doc:
            raise _BadRecord("Unexpected courtyard review evidence for this project source.")
        return summary,mtime
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError, OverflowError) as exc:
        raise _BadRecord("Invalid app revision manifest.") from exc


def _title(pid):
    return f"Project {pid[:12].upper()}"


def _time(mtime):
    whole,ns=divmod(mtime,1_000_000_000)
    return datetime.fromtimestamp(whole,tz=timezone.utc).replace(microsecond=ns//1000).isoformat(timespec="microseconds").replace("+00:00","Z")


def _require_id(pid):
    if not isinstance(pid,str) or not _UUID4.fullmatch(pid):
        raise FileNotFoundError("Project not found.")


def list_projects(root):
    """Safe compact summaries only. Corrupt, unrelated and unsafe entries are omitted."""
    indexed=[]
    with _root(root) as store:
        for pid in _names(store):
            if not _UUID4.fullmatch(pid):
                continue
            try:
                with _directory(pid,store) as project:
                    n=_current(project)
                    doc,mtime=_manifest(project,pid,n)
            except _BadRecord:
                continue
            indexed.append((mtime,pid,{
                "id":pid,"title":doc["title"],"current_revision":n,
                "updated_at":_time(mtime),"source_kind":doc["source"]["kind"],
            }))
    indexed.sort(key=lambda item:(-item[0],item[1]))
    return {"projects":[item[2] for item in indexed]}


def _project_history(root,pid,*,chat=False):
    """List typed data from anchored, validated committed revision manifests."""
    _require_id(pid)
    with _root(root) as store:
        try:
            with _directory(pid,store) as project:
                n=_current(project)
                head=_manifest(project,pid,n)
                rows=[]
                for name in _names(project):
                    match=_REV.fullmatch(name)
                    if not match or int(match[1])>n:
                        continue
                    r=int(match[1])
                    try:
                        doc,mtime=head if r==n else _manifest(project,pid,r)
                        if doc["model"].get("schema")!=head[0]["model"].get("schema"):
                            continue
                    except _BadRecord:
                        continue
                    operation=doc["operation"]
                    if chat:
                        rows.append({"revision":r,"operation":operation,"summary":operation_summary(operation)})
                        continue
                    row={"revision":r,"current":r==n,"operation":operation["type"],"updated_at":_time(mtime)}
                    if "restored_from" in operation:
                        row["restored_from"]=operation["restored_from"]
                    if "partition_id" in operation:
                        row["partition_id"]=operation["partition_id"]
                    if operation["type"]=="layer_lock_update":
                        row.update(target=operation["target"],locked=operation["locked"])
                    if operation["type"]=="rules_update":
                        row["exterior_locked"]=operation["exterior_locked"]
                    if operation["type"]==atomic.TYPE:
                        move,window=operation["steps"]
                        row.update(from_side=move["from_side"],to_side=move["to_side"],opening=window["opening"],host=window["host"])
                    if operation["type"]=="courtyard_entry_relocate":
                        row.update(from_side=operation["from_side"],to_side=operation["to_side"])
                    if operation["type"]==room_link.TYPE:
                        row.update(opening=operation["opening"],host=operation["host"],nodes=operation["nodes"])
                    if operation["type"]==court_resize.TYPE:
                        row.update(from_mm=operation["from_mm"],to_mm=operation["to_mm"])
                    if operation["type"]=="courtyard_underlay_add":
                        row["profile"]=underlay.PROFILE
                    if operation["type"]=="courtyard_interior_screen_add":
                        row.update(layer=interior.LAYER,room=operation["screen"]["room"])
                    if operation["type"]=="courtyard_interior_passage_move":
                        row.update(layer=interior.LAYER,opening=operation["opening"],room=operation["room"],
                                   from_station_mm=operation["from_station_mm"],to_station_mm=operation["to_station_mm"])
                    if operation["type"]=="courtyard_room_roof_apply":
                        row.update(scope=operation["scope"],layers=operation["layers"])
                    if operation["type"]=="courtyard_window_glaze":
                        row.update(opening=operation["opening"],scope=operation["scope"])
                    if operation["type"]=="courtyard_window_group_move":
                        row.update(host=operation["host"],delta_mm=operation["delta_mm"],members=operation["members"])
                    if operation["type"]=="courtyard_window_width":
                        row.update(opening=operation["opening"],host=operation["host"],
                                   from_width_mm=operation["from_width_mm"],to_width_mm=operation["to_width_mm"])
                    if operation["type"] in ("courtyard_window_add","courtyard_window_frame_apply"):
                        row.update(opening=operation["opening"],host=operation["host"])
                    rows.append(row)
        except _BadRecord as exc:
            raise FileNotFoundError("Project not found.") from exc
    if chat:
        context=move_context(head[0]["model"],head[0]["operation"])
        if context is not None:
            context["source_revision"]=n
        return {"id":pid,"current_revision":n,"turns":sorted(rows,key=lambda row:row["revision"]),
                "complete":len(rows)==n,"context":context}
    return {"id":pid,"current_revision":n,"revisions":sorted(rows,key=lambda row:-row["revision"]),
            "complete":len(rows)==n}


def project_history(root,pid):
    """List committed revision summaries, latest first, from one pointer snapshot."""
    return _project_history(root,pid)


def project_chat(root,pid):
    """Chronological model-action conversation, with no stored user messages."""
    return _project_history(root,pid,chat=True)


def read_project_revision(root,pid,revision=None,*,include_provenance=False):
    """Open saved state; provenance is typed, opt-in, and never includes source contents."""
    _require_id(pid)
    if revision is not None and (type(revision) is not int or not 1<=revision<=_MAX_REV):
        raise FileNotFoundError("Revision not found.")
    with _root(root) as store:
        try:
            with _directory(pid,store) as project:
                n=_current(project)
                head,_=_manifest(project,pid,n,include_provenance=include_provenance)
                if revision is not None and revision>n:
                    raise _BadRecord("Revision is not committed.")
                doc=(head if revision is None or revision==n else
                     _manifest(project,pid,revision,include_provenance=include_provenance)[0])
                if doc["model"].get("schema")!=head["model"].get("schema"):
                    raise _BadRecord("Project revisions must share one model schema.")
        except _BadRecord as exc:
            raise FileNotFoundError("Project or revision not found.") from exc
    return {**doc,"current_revision":n}


def read_project_asset(root,pid,revision,name):
    """Read an allowed generated asset through the same owned, anchored revision store."""
    _require_id(pid)
    if not isinstance(name,str) or name not in _ASSET_LIMITS:
        raise FileNotFoundError("Project asset not found.")
    if revision is not None and (type(revision) is not int or not 1<=revision<=_MAX_REV):
        raise FileNotFoundError("Project asset not found.")
    with _root(root) as store:
        try:
            with _directory(pid,store) as project:
                n=_current(project)
                selected=n if revision is None else revision
                if selected>n:
                    raise _BadRecord("Revision is not committed.")
                head,_=_manifest(project,pid,n)
                if selected!=n:
                    asset_rev,_=_manifest(project,pid,selected)
                    if asset_rev["model"].get("schema")!=head["model"].get("schema"):
                        raise _BadRecord("Project revisions must share one model schema.")
                with _directory(f"revision-{selected}",project) as folder:
                    return _read_regular(folder,name,_ASSET_LIMITS[name])[0]
        except _BadRecord as exc:
            raise FileNotFoundError("Project asset not found.") from exc
