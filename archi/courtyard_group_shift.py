"""Atomic host-scoped shift of exactly two reviewed courtyard W marks."""
from decimal import Decimal
import math
import re

from courtyard_ring import CourtyardError, solids, validate_graph
from model import mesh_data
from revision_diff import compare_revisions
from window_assembly import layer_id
from courtyard_glazing import pane_ids

_NUM=r"([0-9]{1,5}(?:\.[0-9]{1,4})?)\s*(mm|cm|m|in|ft)"
_MOVE_TAIL=rf"{_NUM}\s+(east|west|north|south)\s*\.?"
_EXPLICIT=re.compile(rf"(?:please\s+)?move\s+both\s+windows\s+on\s+the\s+(north|east|south|west)\s+wall\s+{_MOVE_TAIL}",re.I)
_FOLLOW_UP=re.compile(rf"(?:please\s+)?move\s+them\s+another\s+{_MOVE_TAIL}",re.I)
_FACTORS={"mm":1,"cm":10,"m":1000,"in":Decimal("25.4"),"ft":Decimal("304.8")}


def windows_on_host(graph,host):
    return sorted((w for w in graph.get("windows",[]) if w["host"]==host),key=lambda row:row["id"])


def group_context(graph,operation):
    """No remembered pronoun unless the last typed group still exactly matches."""
    if not isinstance(operation,dict) or operation.get("type")!="courtyard_window_group_move":
        return None
    members=operation.get("members")
    host=operation.get("host")
    rows=windows_on_host(graph,host)
    shift=operation.get("delta_mm")
    if (not isinstance(members,list) or len(members)!=2 or len(rows)!=2
            or type(shift) not in (float,int) or not -30000<=shift<=30000 or shift==0):
        return None
    for w,r in zip(rows,members):
        if (not isinstance(r,dict) or w["host"]!=host or w["id"]!=r.get("opening")
                or r.get("to_mm")!=w["center_mm"] or type(r.get("from_mm")) not in (int,float)
                or not 0<r["from_mm"]<=30000
                or not math.isclose(r["from_mm"]+shift,r["to_mm"],rel_tol=0,abs_tol=1e-6)):
            return None
    return {"kind":"courtyard_window_group","host":host,"wall":host.removeprefix("outside_"),
            "axis":rows[0]["axis"],"openings":[row["id"] for row in rows]}


def is_group_request(text):
    return bool(isinstance(text,str) and re.match(r"\s*(?:please\s+)?move\s+(?:both\s+windows\b|them\b)",text,re.I))


def _resolve(model,instruction,previous):
    if not isinstance(instruction,str) or len(instruction)>200:
        raise CourtyardError("Enter one bounded group-window move.")
    text=instruction.strip()
    if m:=_EXPLICIT.fullmatch(text):
        side,value,unit,direction=m.groups()
        host="outside_"+side.lower()
    elif m:=_FOLLOW_UP.fullmatch(text):
        context=group_context(model,previous)
        if context is None:
            raise CourtyardError("No current courtyard window pair for ‘them’; name the wall explicitly.")
        host=context["host"]
        value,unit,direction=m.groups()
    else:
        raise CourtyardError("Name the pair, e.g. Move both windows on the north wall 150 mm east.")
    rows=windows_on_host(model,host)
    if len(rows)!=2:
        raise CourtyardError("Place exactly two reviewed windows on the named wall first.")
    along=("east","west") if rows[0]["axis"]=="x" else ("north","south")
    direction=direction.lower()
    if direction not in along:
        raise CourtyardError(f"This pair must move along its wall: {along[0]} or {along[1]}.")
    amount=Decimal(value)*_FACTORS[unit.lower()]
    if not 0<amount<=30000:
        raise CourtyardError("Use a positive bounded group distance.")
    return host,float(amount if direction==along[0] else -amount)


def prepare_group(model,instruction,*,previous=None):
    baseline=validate_graph(model)
    host,delta=_resolve(baseline,instruction,previous)
    rows=windows_on_host(baseline,host)
    changed=[{**row,"center_mm":row["center_mm"]+delta} for row in rows]
    by_mark={row["id"]:row for row in changed}
    candidate=validate_graph({**baseline,"windows":[by_mark.get(row["id"],row) for row in baseline["windows"]]})
    op={"type":"courtyard_window_group_move","host":host,"delta_mm":delta,
        "members":[{"opening":old["id"],"from_mm":old["center_mm"],"to_mm":new["center_mm"]}
                   for old,new in zip(rows,changed)]}
    return candidate,op


def preview_group(baseline,candidate,op,revision):
    host=op["host"]
    before,after=solids(baseline),solids(candidate)
    members={row["opening"] for row in op["members"]}
    # The single optional frame and panes on another facade do not move.
    keys=[host,*[layer_id(o["opening"]) for o in candidate.get("window_assemblies",[]) if o["opening"] in members],
          *[pane for row in candidate.get("glazing",[]) if row["opening"] in members for pane in pane_ids(row["opening"])]]
    flow=compare_revisions({k:before[k] for k in keys},{k:after[k] for k in keys},
                           from_revision=revision,to_revision=revision)
    by_layer={n["layer"]:{"method":flow["method"],**n} for n in flow["layers"]}
    for key in keys:
        row=by_layer[key]
        if row["status"]!="modified" or not math.isclose(row["added_mm3"],row["removed_mm3"],
                                                        abs_tol=row["tolerance_mm3"],rel_tol=0):
            raise CourtyardError("Could not verify each relocated layer with unchanged material volume.")
    meshes=mesh_data({k:after[k] for k in keys})
    return {"model":candidate,"meshes":meshes,"mesh":meshes[0],"layer_id":host,
            "change":{k:v for k,v in by_layer[host].items() if k!="layer"},
            "changes":[by_layer[k] for k in keys],"base_revision":revision,"units":"mm"}
