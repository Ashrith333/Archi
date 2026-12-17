"""Export five source-reviewed rectangular slab solids. Local CLI only."""

from __future__ import annotations

import argparse
from fractions import Fraction
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import tempfile

import cadquery as cq
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.gp import gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TColStd import TColStd_SequenceOfAsciiString
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT

from multi_level_vector_review import MAX_MANIFEST_BYTES, MAX_PDF_BYTES, review_vector_stack

EPS = 1e-5  # geometric comparison tolerance, in millimetres
MIN_FEATURE = 0.01  # keep intended separations above kernel tolerance
MAX_COORDINATE = 1_000_000
MAX_STEP = 1 * 1024 * 1024


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def _bounded(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    _need(0 < len(data) <= limit, "File is empty or exceeds the supported size.")
    return data


def _unique(pairs):
    result = {}
    for key, value in pairs:
        _need(key not in result, "Duplicate review field.")
        result[key] = value
    return result


def _fraction(value):
    _need(type(value) is str and 0 < len(value) <= 80, "Invalid reviewed coordinate.")
    number = Fraction(value)
    _need(str(number) == value and abs(number) <= MAX_COORDINATE,
          "Reviewed coordinate outside the native export range.")
    return number


def _layout(evidence):
    grid = evidence["grid_mm"]
    footprint = evidence.get("footprint_mm")
    _need(type(footprint) is list and len(footprint) == 4,
          "A verified closed slab outline is required; grid lines alone are not a footprint.")
    x_min, y_min, width, depth = map(_fraction, footprint)
    _need(x_min == y_min == 0 and (width, depth) ==
          tuple(_fraction(grid[axis][-1]) for axis in ("x", "y")),
          "Reviewed closed slab outline must agree with the outer grid at local zero.")
    first = evidence["void"]
    _need(first["level"] == "L2", "This STEP profile requires a first-floor (L2) void.")
    a, b, c, d = map(_fraction, first["box_mm"])
    xs, ys = (0, a, c, width), (0, b, d, depth)
    _need(all(t - s >= MIN_FEATURE for seq in (xs, ys) for s, t in zip(seq, seq[1:])),
          "Void, footprint and edge distances must be strictly separated.")
    levels = evidence["levels"]
    _need([entry["id"] for entry in levels] == ["L1", "L2", "L3", "L4", "L5"],
          "Five explicit reviewed levels required.")
    z_prev = None
    rows = []
    for item in levels:
        top = _fraction(item["elevation_mm"])
        thickness = _fraction(item["slab_thickness_mm"])
        base = top - thickness
        _need(thickness >= MIN_FEATURE and abs(base) <= MAX_COORDINATE and
              (top == 0 if z_prev is None else base - z_prev >= MIN_FEATURE),
              "Five separated slab solids required, with L1 top at zero.")
        rows.append((item["id"], base, top))
        z_prev = top
    return xs, ys, tuple(rows)


def _shape(xs, ys, levels):
    bodies = []
    for mark, base, top in levels:
        z, thickness = float(base), float(top - base)
        solid = cq.Solid.makeBox(float(xs[-1]), float(ys[-1]), thickness, cq.Vector(0, 0, z))
        if mark == "L2":
            cutter = cq.Solid.makeBox(float(xs[2] - xs[1]), float(ys[2] - ys[1]), thickness + 2,
                                      cq.Vector(float(xs[1]), float(ys[1]), z - 1))
            solid = solid.cut(cutter)
        _need(solid.isValid() and len(solid.Solids()) == 1, "Native slab construction failed.")
        bodies.append(solid.Solids()[0])
    return cq.Compound.makeCompound(bodies)


def _close(actual, target, tolerance=EPS):
    return math.isfinite(actual) and abs(actual - float(target)) <= tolerance


def _inside(solid, x, y, z, inside):
    classifier = BRepClass3d_SolidClassifier(solid.wrapped, gp_Pnt(float(x), float(y), float(z)), EPS)
    _need(classifier.State() == (TopAbs_IN if inside else TopAbs_OUT),
          "Reopened slab material/void classification differs.")


def _read_step(path, layout):
    """Check STEP units, closed topology, bounds and occupancy after independent native readback."""
    xs, ys, levels = layout
    reader = STEPControl_Reader()
    _need(reader.ReadFile(str(path)) == IFSelect_RetDone, "Cannot reopen native STEP.")
    length, angle, solid_angle = (TColStd_SequenceOfAsciiString() for _ in range(3))
    reader.FileUnits(length, angle, solid_angle)
    units = {length.Value(i).ToCString() for i in range(1, length.Length() + 1)}
    _need(units == {"millimetre"}, "Reopened STEP must declare millimetres only.")
    reader.SetSystemLengthUnit(1.0)
    _need(reader.TransferRoots() > 0, "No STEP shape transferred.")
    shape = cq.Shape.cast(reader.OneShape())
    _need(shape is not None and shape.isValid(), "Reopened STEP topology is invalid.")
    solids = sorted(shape.Solids(), key=lambda solid: solid.BoundingBox().zmax)
    _need(len(solids) == 5 and len(shape.Faces()) == 34 and len(shape.Shells()) == 5 and
          len(shape.Edges()) == 72 and len(shape.Vertices()) == 48,
          "STEP must contain only the five declared solids and no stray topology.")
    report = []
    for solid, (mark, base, top) in zip(solids, levels):
        hole = mark == "L2"
        shell, = solid.Shells()
        _need(shell.wrapped.Closed() and solid.isValid(), "Reopened slab must be a valid closed shell.")
        bbox = solid.BoundingBox()
        _need(all(_close(v, want) for v, want in zip(
            (bbox.xmin, bbox.ymin, bbox.zmin, bbox.xmax, bbox.ymax, bbox.zmax),
            (0, 0, base, xs[-1], ys[-1], top))), "Reopened slab bounds differ from reviewed dimensions.")
        shape_x = xs if hole else (0, xs[-1])
        shape_y = ys if hole else (0, ys[-1])
        axis_planes = (shape_x, shape_y, (base, top))
        faces = solid.Faces()
        _need(len(faces) == (10 if hole else 6), "Unexpected reopened slab faces.")
        # A face must lie on one reviewed coordinate plane and have only straight,
        # axis-aligned boundary edges. That makes point classification at each
        # cell's midpoint a test of the whole open cell, not just a sample.
        for face in faces:
            _need(face.geomType() == "PLANE", "Non-planar slab surface.")
            bb = face.BoundingBox()
            ranges = ((bb.xmin, bb.xmax), (bb.ymin, bb.ymax), (bb.zmin, bb.zmax))
            _need(sum(any(_close(lo, p) and _close(hi, p) for p in planes)
                      for (lo, hi), planes in zip(ranges, axis_planes)) == 1,
                  "Unexpected reopened slab face station.")
            for edge in face.Edges():
                vertices = edge.Vertices()
                _need(edge.geomType() == "LINE" and len(vertices) == 2, "Non-linear slab edge.")
                p, q = (v.toTuple() for v in vertices)
                _need(sum(_close(x, y) for x, y in zip(p, q)) == 2 and
                      all(any(_close(coord, at) for at in planes)
                          for point in (p, q) for coord, planes in zip(point, axis_planes)),
                      "Unexpected reopened slab edge station.")
        area = xs[-1] * ys[-1] - ((xs[2] - xs[1]) * (ys[2] - ys[1]) if hole else 0)
        volume = area * (top - base)
        _need(math.isclose(solid.Volume(), float(volume), rel_tol=1e-9, abs_tol=0.01),
              "Reopened slab volume differs from the analytic reference.")
        z = (base + top) / 2
        for i, (x1, x2) in enumerate(zip(xs, xs[1:])):
            for j, (y1, y2) in enumerate(zip(ys, ys[1:])):
                _inside(solid, (x1 + x2) / 2, (y1 + y2) / 2, z, not (hole and i == j == 1))
        report.append({"level": mark, "base_mm": str(base), "top_mm": str(top),
                       "volume_mm3": str(volume), "through_void": hole})
    return report


def export_step(pdf, manifest, destination):
    """Re-verify original PDF and review manifest; never accept a detached receipt."""
    evidence = review_vector_stack(pdf, manifest)
    _need(evidence.get("pdf_sha256") == sha256(pdf).hexdigest(), "Review source digest mismatch.")
    layout = _layout(evidence)
    manifest_hash = sha256(json.dumps(manifest, allow_nan=False, sort_keys=True,
                                      separators=(",", ":")).encode()).hexdigest()
    out = Path(destination)
    _need(out.suffix.lower() == ".step", "An explicit new .step destination is required.")
    _need(not os.path.lexists(out), "Output already exists; choose a new path.")
    # Stage only beside the requested output. Verify before linking and never
    # replace an existing path, including a dangling symlink.
    with tempfile.TemporaryDirectory(prefix=".slab-export-", dir=out.parent) as temp:
        stage = Path(temp) / "geometry.step"
        shape = _shape(*layout)
        _need(shape.exportStep(str(stage)) == IFSelect_RetDone, "Failed to write native STEP.")
        data = _bounded(stage, MAX_STEP)
        slabs = _read_step(stage, layout)
        stage.chmod(0o600)
        os.link(stage, out)
    return {"kind": "reviewed_rectangular_slab_step", "units": "mm",
            "pdf_sha256": evidence["pdf_sha256"], "step_sha256": sha256(data).hexdigest(),
            "manifest_sha256": manifest_hash,
            "footprint_mm": evidence["footprint_mm"], "void": evidence["void"],
            "bytes": len(data), "slabs": slabs, "scope": "Slab solids only; no walls, columns or construction verification."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("review", type=Path, help="Reviewed manifest bound to the PDF digest.")
    parser.add_argument("step", type=Path, help="New .step destination; never replaces an existing file.")
    parser.add_argument("--confirm-reviewed-slab-export", required=True, action="store_true",
                        help="Confirm the reviewed inputs and export slabs only.")
    args = parser.parse_args()
    try:
        manifest = json.loads(_bounded(args.review, MAX_MANIFEST_BYTES), object_pairs_hook=_unique)
        result = export_step(_bounded(args.pdf, MAX_PDF_BYTES), manifest, args.step)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(2, f"Export refused: {exc}\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
