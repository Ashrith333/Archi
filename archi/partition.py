"""Validated explicit interior partitions for the rectangular authoring graph."""
from __future__ import annotations

import math
import re

import cadquery as cq

from intake import InputError

_P = re.compile(r"P[0-9]{1,4}")
_D = re.compile(r"D[0-9]{1,4}")
_PART_FIELDS = {"id","axis","start","end","centerline","thickness","height"}
_DOOR_FIELDS = {"id","center","width","height"}
_EPS = 1e-5  # minimum geometric clearance in mm; not a design tolerance.
_MAX_PARTITIONS = 16


def _is_positive(value, *, zero=False):
    return type(value) in (int,float) and (0<=value if zero else _EPS < value) and value < 1e6


def partition_footprint(spec):
    low,high = spec["centerline"]-spec["thickness"]/2,spec["centerline"]+spec["thickness"]/2
    if spec["axis"]=="x":
        return spec["start"],low,spec["end"],high
    return low,spec["start"],high,spec["end"]


def partition_layer_id(mark):
    return "partition_"+mark.lower()


def _validate_spanning(graph, part, footprint):
    """Confirm exact full-span butt ends and avoid every exterior aperture band."""
    t,L,D=graph["thickness"],graph["length"],graph["depth"]
    x0,y0,x1,y1=footprint
    if part["axis"]=="x":
        aligned=x0==t and x1==L-t and t+_EPS<y0<y1<D-t-_EPS
        hosts,lo,hi=("west","east"),y0,y1
    else:
        aligned=y0==t and y1==D-t and t+_EPS<x0<x1<L-t-_EPS
        hosts,lo,hi=("south","north"),x0,x1
    if not aligned:
        raise InputError("Spanning divider requires exact opposite inner-face endpoints and positive corner clearance.")
    _avoid_exterior_openings(graph, hosts, lo, hi, "Spanning divider")


def _avoid_exterior_openings(graph, hosts, lo, hi, label):
    for aperture in graph["openings"]:
        if aperture["wall"] in hosts:
            left=aperture["center"]-aperture["width"]/2
            right=aperture["center"]+aperture["width"]/2
            if lo<=right+_EPS and left<=hi+_EPS:
                raise InputError(f'{label} join cannot meet the projected exterior opening band {aperture["id"]}.')


def partition_profile(parts):
    """Return the numbered DXF envelope implied by a validated partition list."""
    if any(part.get("topology")=="branch" for part in parts):
        return 4
    if any(part.get("topology")=="spanning" for part in parts):
        return 3
    return 2 if parts else 1


def _validate_branch(graph, main, branch):
    """An exact butt contact with a perpendicular host, not a CAD union."""
    if branch["host"]!=main["id"] or branch["axis"]==main["axis"] or branch["height"]>main["height"]:
        raise InputError("The branch must be perpendicular to its declared spanning host and no higher than it.")
    t=graph["thickness"]
    # Along the branch axis: exterior face, main low/high faces, exterior face.
    center, half=main["centerline"],main["thickness"]/2
    end=graph["depth"] if branch["axis"]=="y" else graph["length"]
    entry=branch["start"],branch["end"]
    if entry==(t,center-half):
        outside="south" if branch["axis"]=="y" else "west"
    elif entry==(center+half,end-t):
        outside="north" if branch["axis"]=="y" else "east"
    else:
        raise InputError("The branch must meet exactly one exterior inner face and the nearest face of the spanning divider.")
    lo=branch["centerline"]-branch["thickness"]/2
    hi=branch["centerline"]+branch["thickness"]/2
    if not main["start"]+_EPS<lo<hi<main["end"]-_EPS:
        raise InputError("The branch contact must stay clear of the spanning divider ends.")
    door=main["doorway"]
    door_lo,door_hi=door["center"]-door["width"]/2,door["center"]+door["width"]/2
    if lo<=door_hi+_EPS and door_lo<=hi+_EPS:
        raise InputError(f'The branch contact cannot touch the projected host doorway band {door["id"]}.')
    _avoid_exterior_openings(graph,(outside,),lo,hi,"Branch divider")


def validate_partitions(graph):
    parts=graph.get("partitions",[])
    if not isinstance(parts,list) or len(parts)>_MAX_PARTITIONS:
        raise InputError(f"Use a list of no more than {_MAX_PARTITIONS} isolated interior partitions.")
    outlines=[]
    attached=[]
    ids=set()
    door_ids={item["id"] for item in graph["openings"]}
    t,L,D=graph["thickness"],graph["length"],graph["depth"]
    for p in parts:
        if not isinstance(p,dict) or not _PART_FIELDS<=p.keys() or set(p)-_PART_FIELDS-{"doorway","topology","host"}:
            raise InputError("Partition requires ID, axis, start, end, centerline, thickness and height.")
        mark=p["id"]
        if not isinstance(mark,str) or not _P.fullmatch(mark) or mark in ids:
            raise InputError("Each partition must have a distinct mark such as P01.")
        ids.add(mark)
        if p["axis"] not in ("x","y") or any(not _is_positive(p[key],zero=key=="start")
                for key in ("start","end","centerline","thickness","height")):
            raise InputError(f"{mark} needs an x/y axis and finite dimensions in mm.")
        if p["end"]-p["start"]<=_EPS or p["height"]>graph["height"]:
            raise InputError(f"{mark} must have increasing endpoints and not exceed envelope wall height.")
        x0,y0,x1,y1=partition_footprint(p)
        if "topology" in p:
            role=p["topology"]
            if (role not in ("spanning","branch") or "doorway" not in p
                    or (role=="branch")!=("host" in p)):
                raise InputError("Each authored divider needs its role and one doorway; only a branch can declare a host.")
            if role=="spanning":
                _validate_spanning(graph,p,(x0,y0,x1,y1))
            attached.append(p)
        else:
            if "host" in p or not (t+_EPS<x0<x1<L-t-_EPS and t+_EPS<y0<y1<D-t-_EPS):
                raise InputError(f"{mark} must stay strictly inside the clear exterior-wall boundary.")
            for prior,(a,b,c,d) in outlines:
                if not (x1+_EPS<a or c+_EPS<x0 or y1+_EPS<b or d+_EPS<y0):
                    raise InputError(f"{mark} crosses, touches or overlaps {prior}; partition joins are unsupported.")
            outlines.append((mark,(x0,y0,x1,y1)))
        if "doorway" not in p:
            continue
        door=p["doorway"]
        if not isinstance(door,dict) or door.keys()!=_DOOR_FIELDS:
            raise InputError(f"{mark} allows one bounded, threshold-free rectangular doorway.")
        label=door["id"]
        if not isinstance(label,str) or not _D.fullmatch(label) or label in door_ids:
            raise InputError(f"{mark} doorway ID must not repeat an exterior or partition opening.")
        door_ids.add(label)
        if any(not _is_positive(door[k]) for k in ("center","width","height")):
            raise InputError(f"{mark} doorway requires finite, positive dimensions in mm.")
        lo,hi=door["center"]-door["width"]/2,door["center"]+door["width"]/2
        if not p["start"]+_EPS<lo<hi<p["end"]-_EPS or door["height"]>=p["height"]-_EPS:
            raise InputError(f"{mark} doorway must leave two solid jambs and a lintel.")
    if attached:
        spanning=[p for p in attached if p["topology"]=="spanning"]
        branch=[p for p in attached if p["topology"]=="branch"]
        if len(spanning)!=1 or len(branch)>1 or len(attached)!=len(parts):
            raise InputError("Authored divider profiles allow one spanning divider and, in V4 only, one perpendicular branch.")
        if branch:
            _validate_branch(graph,spanning[0],branch[0])
    return parts


def add_partition_solids(graph, built):
    """Populate the named solids with validated partition B-reps.

    Rectangle footprints are proven separate by validate_partitions, so the
    exact bodies cannot overlap in volume. Spanning ends contact shell faces.
    """
    for p in validate_partitions(graph):
        mark=p["id"]
        x0,y0,x1,y1=partition_footprint(p)
        x,y,z=x1-x0,y1-y0,p["height"]
        body=cq.Solid.makeBox(x,y,z,cq.Vector(x0,y0,0))
        expected=x*y*z
        if "doorway" in p:
            door=p["doorway"]
            start=door["center"]-door["width"]/2
            width,height=door["width"],door["height"]
            if p["axis"]=="x":
                cutter=cq.Solid.makeBox(width,y+2,height,cq.Vector(start,y0-1,0))
            else:
                cutter=cq.Solid.makeBox(x+2,width,height,cq.Vector(x0-1,start,0))
            body=body.cut(cutter)
            expected-=width*p["thickness"]*height
        if len(body.Solids())!=1 or not body.isValid() or not math.isclose(body.Volume(),expected,rel_tol=1e-10,abs_tol=1e-6):
            raise InputError(f"Could not verify an exact solid for {mark}.")
        built[partition_layer_id(mark)]=body
    return built


def valid_partition_mark(mark):
    return isinstance(mark,str) and _P.fullmatch(mark) is not None


def valid_partition_door_mark(mark):
    return isinstance(mark,str) and _D.fullmatch(mark) is not None
