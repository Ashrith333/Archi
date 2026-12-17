"""Export separately authorized wall heights on source-reviewed rectangles, as local STEP."""

import argparse
from fractions import Fraction
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import tempfile

import cadquery as cq
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TColStd import TColStd_SequenceOfAsciiString

from multi_level_vector_review import MAX_MANIFEST_BYTES, MAX_PDF_BYTES, review_vector_stack_wall_evidence
from multi_level_vector_step import MAX_COORDINATE, MAX_STEP, _bounded, _close, _fraction, _inside, _layout, _need, _unique

AUTHORITY = "reviewed-wall-height-authority-v1"
DECIMAL = re.compile(r"[0-9]{1,7}(?:\.[0-9]{1,6})?", re.ASCII)
LEVELS = tuple(f"L{i}" for i in range(1, 6))


def _digest(obj):
    return sha256(json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _dimension(value):
    _need(type(value) is str and DECIMAL.fullmatch(value),
          "Supply positive, bounded decimal millimetres as strings.")
    parsed = Fraction(value)
    _need(Fraction("0.01") <= parsed <= MAX_COORDINATE, "Height is outside the native export range.")
    return parsed


def _wall_layout(evidence, manifest, authority):
    keys = {"profile", "wall_manifest_sha256", "height_mm_by_level", "top_floor_ceiling_elevation_mm"}
    _need(type(authority) is dict and authority.keys() == keys and authority["profile"] == AUTHORITY,
          "Supply the separate reviewed wall height authority.")
    _need(authority["wall_manifest_sha256"] == _digest(manifest),
          "Wall height authority does not match the canonical wall manifest digest.")
    heights = authority["height_mm_by_level"]
    _need(type(heights) is dict and heights.keys() == set(LEVELS),
          "Supply a separate explicit height for each level L1 to L5.")
    ceiling = _dimension(authority["top_floor_ceiling_elevation_mm"])
    _, _, slabs = _layout(evidence)
    positions = {level: tuple(map(_fraction, row["outline_mm"])) for row in evidence["walls"]
                 for level in row["levels"]}
    result = []
    for index, (level, _, bottom) in enumerate(slabs):
        upper = slabs[index + 1][1] if index + 1 < len(slabs) else ceiling
        top = bottom + _dimension(heights[level])
        _need(top <= upper, f"{level} wall top exceeds the reviewed vertical limit.")
        x, y, X, Y = positions[level]
        result.append((level, (x, y, bottom, X, Y, top)))
    return result


def _shape(rows):
    models = []
    for _, (x, y, z, X, Y, Z) in rows:
        solid = cq.Solid.makeBox(float(X-x), float(Y-y), float(Z-z), cq.Vector(float(x), float(y), float(z)))
        _need(solid.isValid() and len(solid.Solids()) == 1, "Native wall construction failed.")
        models.append(solid)
    return cq.Compound.makeCompound(models)


def _read_step(path, rows):
    r = STEPControl_Reader()
    _need(r.ReadFile(str(path)) == IFSelect_RetDone, "Cannot reopen wall STEP.")
    length, angle, solid_angle = (TColStd_SequenceOfAsciiString() for _ in range(3))
    r.FileUnits(length, angle, solid_angle)
    _need({length.Value(i).ToCString() for i in range(1, length.Length()+1)} == {"millimetre"},
          "Reopened wall STEP must declare millimetres only.")
    r.SetSystemLengthUnit(1.0)
    _need(r.TransferRoots() > 0, "No wall STEP shape transferred.")
    shape = cq.Shape.cast(r.OneShape())
    solids = sorted(shape.Solids(), key=lambda b: b.BoundingBox().zmin)
    _need(shape.isValid() and (len(solids), len(shape.Shells()), len(shape.Faces()),
          len(shape.Wires()), len(shape.Edges()), len(shape.Vertices())) == (5, 5, 30, 30, 60, 40),
          "STEP must contain only the five declared rectangular solids.")
    report = []
    for solid, (level, expected) in zip(solids, rows):
        shell, = solid.Shells()
        _need(shell.wrapped.Closed() and solid.isValid(), "Reopened wall is not a valid closed solid.")
        bb = solid.BoundingBox()
        _need(all(_close(got, want) for got, want in zip(
            (bb.xmin, bb.ymin, bb.zmin, bb.xmax, bb.ymax, bb.zmax), expected)),
            "Reopened wall bounds differ from the declared dimensions.")
        x, y, z, X, Y, Z = expected
        coords = ((x, X), (y, Y), (z, Z))
        corners = {(a, b, c) for a in coords[0] for b in coords[1] for c in coords[2]}
        vertices = [v.toTuple() for v in solid.Vertices()]
        _need(len(vertices) == 8 and all(sum(all(_close(a, b) for a,b in zip(vertex, corner))
                                              for vertex in vertices) == 1 for corner in corners),
              "Reopened wall has an unexpected vertex.")
        _need(len(solid.Faces()) == 6 and len(solid.Edges()) == 12 and
              all(f.geomType() == "PLANE" for f in solid.Faces()) and
              all(e.geomType() == "LINE" and len(e.Vertices()) == 2 and
                  sum(_close(a, b) for a, b in zip(*(v.toTuple() for v in e.Vertices()))) == 2
                  for e in solid.Edges()), "Reopened wall is not an axis-aligned box.")
        volume = (X-x)*(Y-y)*(Z-z)
        _need(math.isclose(solid.Volume(), float(volume), rel_tol=1e-9, abs_tol=.01),
              "Reopened wall volume differs from the analytic reference.")
        _inside(solid, (x+X)/2, (y+Y)/2, (z+Z)/2, True)
        report.append({"level":level, "bounds_mm":list(map(str,expected)), "volume_mm3":str(volume)})
    return report


def export_wall_step(pdf, manifest, authority, destination):
    """Reopen and verify original evidence; publish only after native STEP readback."""
    evidence = review_vector_stack_wall_evidence(pdf, manifest)
    rows = _wall_layout(evidence, manifest, authority)
    authority_digest = _digest(authority)
    target = Path(destination)
    _need(target.suffix.lower() == ".step", "Supply an explicit new .step destination.")
    _need(not os.path.lexists(target), "Output already exists; choose a new path.")
    with tempfile.TemporaryDirectory(prefix=".wall-export-", dir=target.parent) as tmp:
        stage = Path(tmp) / "walls.step"
        _need(_shape(rows).exportStep(str(stage)) == IFSelect_RetDone, "Failed to write native STEP.")
        data = _bounded(stage, MAX_STEP)
        report = _read_step(stage, rows)
        stage.chmod(0o600)
        os.link(stage, target)
    return {"kind":"reviewed_wall_rectangles_step", "units":"mm",
            "pdf_sha256":evidence["pdf_sha256"], "wall_manifest_sha256":authority["wall_manifest_sha256"],
            "authority_sha256":authority_digest, "step_sha256":sha256(data).hexdigest(),
            "height_source":"separate_reviewed_input_not_source_extracted",
            "bytes":len(data), "walls":report,
            "scope":"Interior wall solids only; no openings, slabs, IFC, or construction verification."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pdf", type=Path)
    p.add_argument("wall_manifest", type=Path)
    p.add_argument("height_authority", type=Path)
    p.add_argument("step", type=Path)
    p.add_argument("--confirm-reviewed-wall-export", required=True, action="store_true")
    args = p.parse_args()
    try:
        def read(path):
            return json.loads(_bounded(path, MAX_MANIFEST_BYTES), object_pairs_hook=_unique)
        result = export_wall_step(_bounded(args.pdf, MAX_PDF_BYTES), read(args.wall_manifest),
                                  read(args.height_authority), args.step)
    except (OSError, ValueError, RuntimeError, RecursionError) as exc:
        p.exit(2, f"Export refused: {exc}\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
