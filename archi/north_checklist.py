"""Portable allowlisted Studio Review Checklist; no executable inputs or writes."""
import hashlib
import hmac
import json
import re

from courtyard_lineage import LineageError
from five_room_divider_save import source_reference
from five_room_followon_store import FiveRoomRegistry
from intake import InputError
from north_divider_move import DOORS,ROOMS
from north_revision_compare import doorway,equivalent,exterior,room,rows
from north_split_adapter import GRAPH,json_bytes
from project_library import _BadRecord,_MAX_ENTRIES,_pairs,_require_id

SCHEMA="archi-studio-review"
VERSION=1
MAX_TEMPLATE=3000
# Escaped JSON transport can expand a valid 3,000-byte portable file.
MAX_REQUEST=20*1024
PIN=re.compile(r"[a-f0-9]{64}",re.ASCII)
LOCKED="recorded_exterior_lock"
MATCH="recorded_exterior_court_match"
WIDTH="min_north_room_width"
SPAN="min_north_walk_opening_span"
THRESHOLDS={WIDTH,SPAN}
SUPPORTED={LOCKED,MATCH,*THRESHOLDS}


class StaleChecklist(ValueError):
    """The exact selected snapshot or validated template no longer matches."""


def parse_template(raw):
    if type(raw) is not str or not 0<len(raw)<=MAX_TEMPLATE:
        raise InputError("Use a small portable Studio Review Checklist JSON file (up to 3,000 ASCII characters).")
    if not raw.isascii():
        raise InputError("Studio Review Checklist JSON accepts only its ASCII schema keys and numeric values.")
    try:
        value=json.loads(raw,object_pairs_hook=_pairs)
    except (ValueError,RecursionError,TypeError) as exc:
        raise InputError("Use valid checklist JSON with unique fields.") from exc
    if (type(value) is not dict or value.keys()!={"schema","version","checks"} or
            value["schema"]!=SCHEMA or type(value["version"]) is not int or value["version"]!=VERSION or
            type(value["checks"]) is not list or not 1<=len(value["checks"])<=4):
        raise InputError("Use version 1 with one to four ordered Studio Review checks.")
    ids=set()
    for check in value["checks"]:
        if type(check) is not dict or type(check.get("id")) is not str or check["id"] not in SUPPORTED or check["id"] in ids:
            raise InputError("Each checklist check must be one distinct, supported check ID.")
        key=check["id"]
        ids.add(key)
        if key in THRESHOLDS:
            if check.keys()!={"id","minimum_mm"} or type(check["minimum_mm"]) is not int or not 1<=check["minimum_mm"]<=30000:
                raise InputError("Set geometric thresholds to exact whole millimetres between 1 and 30,000.")
        elif check.keys()!={"id"}:
            raise InputError("Recorded lock and baseline comparison do not take any threshold or extra fields.")
    digest=hashlib.sha256(json_bytes(value)).hexdigest()
    return value,digest


def inspect(body):
    if type(body) is not dict or body.keys()!={"template_json"}:
        raise InputError("Send the portable checklist JSON only.")
    template,pin=parse_template(body["template_json"])
    return {"template":template,"template_fingerprint":pin}


def _registry(root,pid):
    _require_id(pid)
    try:
        reader=FiveRoomRegistry(root,pid,committed_reference=source_reference)
        if not reader._split:
            raise LineageError("No native North split.")
        return reader
    except (LineageError,_BadRecord,KeyError,TypeError) as exc:
        raise InputError("Choose a saved five-room North project to run this checklist.") from exc


def _snapshot(reader,n):
    if type(n) is not int or not reader._split<=n<=reader.latest<=_MAX_ENTRIES:
        raise InputError("Choose an exact saved revision from the first five-room North split onward.")
    row=reader._at(n)
    if (row.schema!=GRAPH or row.stage not in ("split","divider-edit","door-edit")
            or row.doc["id"]!=reader.pid or row.doc["revision"]!=n):
        raise InputError("This is not an exact supported saved North revision.")
    return row.doc,hashlib.sha256(row.raw).hexdigest()


def discover(root,pid,lock):
    with lock:
        reader=_registry(root,pid)
        return {"project_id":pid,"current_revision":reader.latest,
                "revisions":[{"revision":n,"pin":_snapshot(reader,n)[1]} for n in range(reader.latest,reader._split-1,-1)]}


def _binding(reader,item):
    if (type(item) is not dict or item.keys()!={"revision","pin"} or
            type(item["pin"]) is not str or not PIN.fullmatch(item["pin"])):
        raise InputError("Choose a saved revision with its exact snapshot pin.")
    doc,pin=_snapshot(reader,item["revision"])
    if not hmac.compare_digest(pin,item["pin"]):
        raise StaleChecklist("That saved revision does not match this project. Reopen the checklist.")
    return doc


def _measure(check,doc,baseline):
    key=check["id"]
    model=doc["model"]
    result={"id":key}
    if key==LOCKED:
        locked=doc["policy"]["exterior_locked"] is True and model["exterior_locked"] is True
        return {**result,"status":"pass" if locked else "fail","measure":{"exterior_locked":locked}}
    if key==MATCH:
        if baseline is None:
            return {**result,"status":"unknown","measure":None}
        previous=baseline["model"]
        match={"exterior_matches":equivalent(exterior(previous),exterior(model)),
               "court_matches":equivalent(previous["court"],model["court"])}
        return {**result,"status":"pass" if all(match.values()) else "fail","measure":match}
    saved_rooms=rows(model,"rooms")
    minimum=check["minimum_mm"]
    if key==WIDTH:
        measured=[{"id":mark,"name":saved_rooms[mark]["name"],"mm":room(saved_rooms[mark])["clear_width_mm"]}
                  for mark in ROOMS]
    else:
        saved_doors=rows(model,"portals")
        measured=[]
        for mark,door_id in zip(ROOMS,DOORS):
            a,b=doorway(saved_doors[door_id],mark)
            measured.append({"id":door_id,"name":saved_rooms[mark]["name"],"mm":b-a})
    return {**result,"minimum_mm":minimum,"status":"pass" if all(m["mm"]>=minimum for m in measured) else "fail",
            "measure":measured}


def run(root,pid,body,lock):
    if type(body) is not dict or body.keys()!={"selected","baseline","template_json","template_fingerprint"}:
        raise InputError("Send a selected saved revision, an optional earlier baseline, and the exact reviewed checklist.")
    template,digest=parse_template(body["template_json"])
    provided=body["template_fingerprint"]
    if type(provided) is not str or not PIN.fullmatch(provided) or not hmac.compare_digest(digest,provided):
        raise StaleChecklist("The checklist changed since validation. Review it and run again.")
    with lock:
        reader=_registry(root,pid)
        doc=_binding(reader,body["selected"])
        baseline=None if body["baseline"] is None else _binding(reader,body["baseline"])
        if baseline is not None and (baseline["revision"]>=doc["revision"] or baseline["model"]["base"]!=doc["model"]["base"]):
            raise InputError("Choose an earlier saved North baseline from this same split lineage.")
        try:
            # Verify the pinned drawing already exists, without regenerating it.
            reader.asset(doc["revision"],"plan-z1000.svg")
            results=[_measure(check,doc,baseline) for check in template["checks"]]
        except (LineageError,_BadRecord,KeyError,TypeError) as exc:
            raise InputError("The saved snapshot or its pinned drawing could not be verified.") from exc
        return {"project_id":pid,"selected":body["selected"],"baseline":body["baseline"],
                "template_fingerprint":digest,"results":results,
                "plan_url":f"/api/projects/{pid}/export/split-plan?revision={doc['revision']}"}
