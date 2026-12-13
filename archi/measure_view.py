"""Revision-pinned distances between exact CAD boundary vertices."""
from __future__ import annotations

from hashlib import sha256
import math
import re

import cadquery as cq

from model import InputError

_DIGITS = 7
_RESOLUTION_MM = 10.0**(-_DIGITS)
_MAX_PARTS = 32
_MAX_VERTICES = 4096
_ID = re.compile(r"v_[0-9a-f]{24}")


def _clean(n):
    value = round(n, _DIGITS)
    return 0.0 if value == 0.0 else value


def _vertex_id(layer, xyz):
    key = "archi-vertex-v1\0" + layer + "\0" + ",".join(f"{n:.{_DIGITS}f}" for n in xyz)
    return "v_" + sha256(key.encode("utf-8")).hexdigest()[:24]


def vertex_catalog(shapes, *, revision):
    """Enumerate layer-aware snap points from native B-reps, not display meshes.

    IDs are stable for identical layer/world coordinates in an Archi project;
    intentionally are not a topological identity that follows moved geometry.
    """
    if type(revision) is not int or revision < 1:
        raise InputError("Measurements require a positive source revision.")
    if not shapes or len(shapes) > _MAX_PARTS:
        raise InputError(f"Measurement supports one to {_MAX_PARTS} named CAD parts.")
    if any(not isinstance(layer,str) or not layer or "\0" in layer or not isinstance(shape,cq.Shape)
           for layer,shape in shapes.items()):
        raise InputError("Measurement needs named CAD B-reps.")
    records, all_ids = [], set()
    for layer,shape in sorted(shapes.items()):
        points = set()
        for vertex in shape.Vertices():
            world = vertex.toTuple()
            if not all(math.isfinite(n) and abs(n)<=1_000_000 for n in world):
                raise InputError("CAD vertex is outside the supported measurement range.")
            points.add(tuple(_clean(n) for n in world))
            if len(records)+len(points) > _MAX_VERTICES:
                raise InputError(f"Measurement supports up to {_MAX_VERTICES} distinct snap points.")
        for point in sorted(points):
            ident = _vertex_id(layer, point)
            if ident in all_ids:
                raise InputError("CAD vertex identifier collision. No measurements returned.")
            all_ids.add(ident)
            records.append({"id":ident,"layer":layer,"world_mm":list(point)})
    if not records:
        raise InputError("This revision has no CAD vertices to measure.")
    return {"source_revision":revision,"units":"mm","coordinate_precision_mm":_RESOLUTION_MM,"vertices":records}


def measure_vertices(shapes, *, revision, first_id, second_id):
    """Measure A→B in model coordinates after resolving both IDs in this revision."""
    if not all(isinstance(v,str) and _ID.fullmatch(v) for v in (first_id,second_id)):
        raise InputError("Select two valid exact CAD vertex identifiers.")
    if first_id==second_id:
        raise InputError("Select two distinct CAD vertices.")
    catalog = vertex_catalog(shapes,revision=revision)
    by_id = {v["id"]:v for v in catalog["vertices"]}
    if first_id not in by_id or second_id not in by_id:
        raise InputError("A selected vertex does not exist in this model revision.")
    a,b=by_id[first_id],by_id[second_id]
    diffs=[_clean(to-fr) for fr,to in zip(a["world_mm"],b["world_mm"])]
    return {
        "source_revision":revision,"units":"mm","coordinate_precision_mm":_RESOLUTION_MM,
        "method":"brep_vertex_to_vertex","from":a,"to":b,
        "delta_mm":dict(zip("xyz",diffs)),"distance_mm":_clean(math.hypot(*diffs)),
    }
