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
    for aperture in graph["openings"]:
        if aperture["wall"] in hosts:
            left=aperture["center"]-aperture["width"]/2
            right=aperture["center"]+aperture["width"]/2
            if lo<=right+_EPS and left<=hi+_EPS:
                raise InputError(f'Spanning divider join cannot meet the projected exterior opening band {aperture["id"]}.')


def validate_partitions(graph):
    parts=graph.get("partitions",[])
    if not isinstance(parts,list) or len(parts)>_MAX_PARTITIONS:
        raise InputError(f"Use a list of no more than {_MAX_PARTITIONS} isolated interior partitions.")
    outlines=[]
    ids=set()
    door_ids={item["id"] for item in graph["openings"]}
    t,L,D=graph["thickness"],graph["length"],graph["depth"]
    for p in parts:
        if not isinstance(p,dict) or not _PART_FIELDS<=p.keys() or set(p)-_PART_FIELDS-{"doorway","topology"}:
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
            if p["topology"]!="spanning" or len(parts)!=1 or "doorway" not in p:
                raise InputError("Envelope V3 permits one explicit spanning divider with one doorway and no other partitions.")
            _validate_spanning(graph,p,(x0,y0,x1,y1))
        elif not (t+_EPS<x0<x1<L-t-_EPS and t+_EPS<y0<y1<D-t-_EPS):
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
