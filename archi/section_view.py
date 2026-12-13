"""Exact fixed-axis OCCT section contours, in model millimetres."""
from __future__ import annotations

import math

import cadquery as cq

from model import InputError

_AXES = {"x": (0, 1, 2), "y": (1, 0, 2), "z": (2, 0, 1)}
_AXIS_NAMES = "xyz"
_EPS = 1e-6  # Coordinate coincidence guard in mm.
_ROUND = 7  # Remove floating point representation noise in returned paths.


class SectionError(InputError):
    """Requested section is invalid or outside this conservative linework profile."""


def _span(bbox, axis):
    return getattr(bbox, axis + "min"), getattr(bbox, axis + "max")


def _clean(value):
    out = round(value, _ROUND)
    return 0.0 if out == 0 else out


def _signed_area(points):
    # Translate to a local origin before evaluating signed area to avoid cancellation.
    bx, by = points[0]
    local = [(x-bx, y-by) for x, y in points]
    return .5*sum(
        p[0]*q[1] - p[1]*q[0]
        for p, q in zip(local, local[1:]+local[:1])
    )


def _ring(wire, u, v, *, is_hole=False):
    if not wire.IsClosed() or any(e.geomType() != "LINE" for e in wire.Edges()):
        raise SectionError("A section contour was not a closed straight-edge path.")
    points = []
    for vertex in wire.Vertices():
        p = vertex.toTuple()
        xy = (_clean(p[u]), _clean(p[v]))
        if not points or xy != points[-1]:
            points.append(xy)
    if points and points[0] == points[-1]:
        points.pop()
    if len(points) < 3 or len(set(points)) != len(points):
        raise SectionError("A section contour is degenerate.")
    area = _signed_area(points)
    if abs(area) <= _EPS**2:
        raise SectionError("A section contour is too small to measure at this tolerance.")
    if (area < 0) != is_hole:
        points.reverse()
    start = points.index(min(points))
    points = points[start:] + points[:start]
    return tuple(points + points[:1]), abs(area)


def cut_section(shapes, *, axis, coordinate_mm, revision):
    """Slice named B-rep parts; return source revision, axes, closed paths and exact areas."""
    if not isinstance(axis, str) or axis not in _AXES:
        raise SectionError("Use a fixed world axis: x, y, or z.")
    if type(coordinate_mm) not in (int,float) or not -1e6 <= coordinate_mm <= 1e6:
        raise SectionError("Section coordinate must be finite millimetres within the supported range.")
    if type(revision) is not int or revision < 1:
        raise SectionError("Section requires a positive source revision.")
    if not shapes or len(shapes) > 32:
        raise SectionError("This section profile requires one to 32 named B-rep parts.")
    if any(not isinstance(key,str) or not isinstance(shape,cq.Shape) for key,shape in shapes.items()):
        raise SectionError("Section input must map layer names to CAD shapes.")

    lo, hi = zip(*(_span(s.BoundingBox(), axis) for s in shapes.values()))
    if not min(lo)+_EPS < coordinate_mm < max(hi)-_EPS:
        raise SectionError("Place the section inside the model extents, not on their boundary.")
    for layer, shape in shapes.items():
        for face in shape.Faces():
            a, b = _span(face.BoundingBox(), axis)
            if face.geomType()=="PLANE" and abs(a-coordinate_mm)<=_EPS and abs(b-coordinate_mm)<=_EPS:
                raise SectionError(f"Section coincides with a {layer} face. Move the cut slightly and retry.")

    index, u, v = _AXES[axis]
    origin=tuple(coordinate_mm if j==index else 0 for j in range(3))
    normal=tuple(1 if j==index else 0 for j in range(3))
    xdir=tuple(1 if j==u else 0 for j in range(3))
    plane=cq.Plane(origin=origin, xDir=xdir, normal=normal)

    regions = []
    for layer, shape in sorted(shapes.items()):
        a, b = _span(shape.BoundingBox(), axis)
        if not a < coordinate_mm < b:
            continue
        section = cq.Workplane(plane).add(shape).section().val()
        for face in section.Faces():
            outer, outer_area = _ring(face.outerWire(), u, v)
            holes = sorted(_ring(wire, u, v, is_hole=True) for wire in face.innerWires())
            true_area = face.Area()
            polygon_area = outer_area - sum(area for _,area in holes)
            if not math.isfinite(true_area) or true_area <= 0 or not math.isclose(polygon_area,true_area,rel_tol=1e-8,abs_tol=1e-5):
                raise SectionError("Section could not be represented by accurate closed linework.")
            regions.append((layer,outer,[path for path,_ in holes],true_area))
            if len(regions)>512:
                raise SectionError("This cut contains too many disjoint regions.")
    if not regions:
        raise SectionError("This plane did not produce closed section faces.")

    paths = []
    layer_area = {}
    for i, (layer,outer,holes,area) in enumerate(sorted(regions)):
        layer_area[layer] = layer_area.get(layer,0.0)+area
        paths.append({"layer":layer,"region":i,"role":"outer","closed":True,"points_mm":[list(p) for p in outer]})
        paths.extend({"layer":layer,"region":i,"role":"hole","closed":True,"points_mm":[list(p) for p in hole]} for hole in holes)
    layer_area = {k:_clean(v) for k,v in sorted(layer_area.items())}
    return {
        "source_revision": revision, "units": "mm",
        "plane": {"axis": axis, "coordinate_mm": coordinate_mm,
                  "u_world_axis": _AXIS_NAMES[u], "v_world_axis": _AXIS_NAMES[v]},
        "paths": paths, "layer_area_mm2": layer_area,
        "section_area_mm2": _clean(sum(layer_area.values())),
    }
