"""Validated, original frame-only timber-grid extrusion for existing W apertures."""
import math
import re

import cadquery as cq
from intake import InputError

PROFILE="timber-grid-3x2-v1"
PRESET={"profile":PROFILE,"side_gap":20,"head_sill_gap":20,"reveal":45,"depth":60,
        "perimeter":60,"mullion":35,"transom":40}
DIMENSIONS=tuple(k for k in PRESET if k!="profile")
MARK=re.compile(r"W[0-9]{1,4}")
_EPS=1e-5
_MIN_PANE_MM=1


def layer_id(opening):
    return "assembly_"+opening.lower()


def marks(model):
    return [row["opening"] for row in model.get("window_assemblies",[])]

def _cad_box(dimensions,origin):
    return cq.Solid.makeBox(*dimensions,cq.Vector(*origin))


def _prism(side,u,n,z,du,dn,dz):
    if side in ("south","north"):
        return _cad_box((du,dn,dz),(u,n,z))
    return _cad_box((dn,du,dz),(n,u,z))


def _geometry(graph,host,profile):
    label=host["id"]; side=host["wall"]
    p,q,r,d,b,m,t = (profile[k] for k in
                    ("side_gap","head_sill_gap","reveal","depth","perimeter","mullion","transom"))
    wall=graph["thickness"]
    if r+d >= wall-_EPS:
        raise InputError(f"{label} frame must fit strictly between both wall faces.")
    width,height=host["width"]-2*p,host["height"]-2*q
    pane_w,pane_h=(width-2*b-2*m)/3,(height-2*b-t)/2
    if min(pane_w,pane_h)<_MIN_PANE_MM:
        raise InputError(f"{label} frame settings must leave six positive, measurable pane openings.")
    start_u=host["center"]-width/2
    start_z=host["base"]+q
    start_n={"south":r,"north":graph["depth"]-r-d,"west":r,"east":graph["length"]-r-d}[side]
    tools=[]
    for row in range(2):
        for col in range(3):
            u,z = start_u+b+col*(pane_w+m),start_z+b+row*(pane_h+t)
            tools.append((u,z))
    exact_area=width*height-6*pane_w*pane_h
    return (start_u,start_n,start_z,width,d,height,tools),{
        "opening":label,"wall":side,"pane_width_mm":pane_w,"pane_height_mm":pane_h,
        "plane_axis":"y" if side in ("north","south") else "x",
        "plane_coordinate_mm":start_n+d/2,"exterior_right_is_positive_u":side in ("east","south"),
        "silhouette_area_mm2":exact_area,"volume_mm3":exact_area*d,
    }



def validated_window_assemblies(model):
    records=model.get("window_assemblies",[])
    if not isinstance(records,list) or len(records)>2:
        raise InputError("Timber grid supports up to two existing windows on one wall per project revision.")
    hosts={o["id"]:o for o in model["openings"]}
    seen,walls=set(),set()
    result=[]
    for record in records:
        if not isinstance(record,dict) or record.keys()!={"opening",*PRESET}:
            raise InputError("Invalid typed window assembly.")
        mark=record["opening"]
        if not isinstance(mark,str) or not MARK.fullmatch(mark) or mark not in hosts or mark in seen:
            raise InputError("Each frame needs a distinct existing W mark.")
        seen.add(mark)
        if record["profile"]!=PROFILE or any(type(record[k]) not in (int,float) or record[k]!=PRESET[k]
                                             for k in DIMENSIONS):
            raise InputError("Only the named fixed timber-grid preset is supported.")
        host=hosts[mark]
        walls.add(host["wall"])
        if len(walls)>1:
            raise InputError("Timber grid supports windows on one wall per project revision.")
        result.append((record,host,*_geometry(model,host,record)))
    return sorted(result,key=lambda row:row[0]["opening"])


def add_window_assembly_solids(model, shapes):
    # Every frame stays strictly inside its unique validated, disjoint host
    # aperture; that bounds it away from wall, slab, other frames and interior.
    for record,host,geom,info in validated_window_assemblies(model):
        u,n,z,w,d,h,panes=geom
        side=host["wall"]
        pw,ph=info["pane_width_mm"],info["pane_height_mm"]
        frame=_prism(side,u,n,z,w,d,h).cut(*(_prism(side,a,n-1,b,pw,d+2,ph) for a,b in panes))
        if len(frame.Solids())!=1 or not frame.isValid() or not math.isclose(frame.Volume(),info["volume_mm3"],rel_tol=1e-10,abs_tol=1e-5):
            raise InputError(f"Could not verify one connected framing solid for {host['id']}.")
        shapes[layer_id(host["id"])]=frame
    return shapes
