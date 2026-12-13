"""Six native concept glazing sheets owned by one framed courtyard W mark."""
import re

import cadquery as cq

from courtyard_frame import validated_frames
from courtyard_ring import CourtyardError, validate_graph

PROFILE="inset-clear-pane-6mm-v1"
THICKNESS=6
GAP=2
_COMMAND=re.compile(r"(?:please\s+)?glaze\s+(W[0-9]{1,4})\s*\.?",re.I)


def parse_glazing(instruction):
    m=_COMMAND.fullmatch(instruction.strip()) if isinstance(instruction,str) and len(instruction)<=80 else None
    return m[1].upper() if m is not None else None


def scope_id(opening):
    return "glazing_"+opening.lower()


def pane_ids(opening):
    scope=scope_id(opening)
    return [f"{scope}_p{row}{col}" for row in (1,2) for col in (1,2,3)]


def validate_glazing(base, rows):
    frames=validated_frames(base)
    if not isinstance(rows,list) or len(rows)!=1 or len(frames)!=1:
        raise CourtyardError("Glazing requires one reviewed courtyard timber-grid frame.")
    record=rows[0]
    owner=frames[0][0]["opening"]
    want={"opening":owner,"profile":PROFILE,"thickness_mm":THICKNESS,"edge_gap_mm":GAP}
    if (not isinstance(record,dict) or record!=want
            or type(record["thickness_mm"]) not in (int,float) or type(record["edge_gap_mm"]) not in (int,float)):
        raise CourtyardError("Glazing must retain the fixed named pane geometry and owning W mark.")
    if min(frames[0][3][k] for k in ("pane_width_mm","pane_height_mm"))<=2*GAP+1:
        raise CourtyardError("The clear pane is too small for the measured glazing clearance.")
    if frames[0][2][4]<=THICKNESS:
        raise CourtyardError("The glazing does not fit within this frame depth.")
    return [want]


def pane_specs(graph):
    model=graph
    if "glazing" not in model:
        return {}
    (frame,host,geom,details),=validated_frames(model)
    _,normal,_,_,depth,_,panes=geom
    pw,ph=(details[k]-2*GAP for k in ("pane_width_mm","pane_height_mm"))
    near=normal+(depth-THICKNESS)/2
    mark=frame["opening"].lower()
    specs={}
    for i,(u,z) in enumerate(panes):
        u,z=u+GAP,z+GAP
        position=(u,near,z) if host["wall"] in ("north","south") else (near,u,z)
        size=(pw,THICKNESS,ph) if host["wall"] in ("north","south") else (THICKNESS,pw,ph)
        row,col=divmod(i,3)
        specs[f"glazing_{mark}_p{row+1}{col+1}"]=(position,size)
    if len(specs)!=6:
        raise CourtyardError("Could not identify the six independent timber-grid pane openings.")
    return specs


def add_glazing_solids(graph,bodies):
    for key,(pos,size) in pane_specs(graph).items():
        pane=cq.Solid.makeBox(*size,cq.Vector(*pos))
        if not pane.isValid() or len(pane.Solids())!=1 or pane.Volume()<=0:
            raise CourtyardError(f"Could not construct valid independent CAD pane {key}.")
        bodies[key]=pane
    return bodies


def apply_glazing(graph,mark):
    base=validate_graph(graph)
    if base.get("glazing"):
        raise CourtyardError("This timber grid already has its supported glazing set.")
    if not any(row["opening"]==mark for row,_,_,_ in validated_frames(base)):
        raise CourtyardError("A reviewed timber-grid frame on precisely that W mark is required.")
    record={"opening":mark,"profile":PROFILE,"thickness_mm":THICKNESS,"edge_gap_mm":GAP}
    candidate=validate_graph({**base,"glazing":[record]})
    return candidate,{"type":"courtyard_window_glaze","opening":mark,"profile":PROFILE,
                      "scope":scope_id(mark),"layers":pane_ids(mark)}


def layer_groups(model):
    return [{"id":scope_id(r["opening"]),"label":f'Glazing {r["opening"]}',"layer_ids":pane_ids(r["opening"])}
            for r in model.get("glazing",[])]
