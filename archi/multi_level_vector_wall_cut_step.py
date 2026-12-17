"""Export five reviewed wall solids with one explicitly authorized through-opening."""

import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import tempfile

import cadquery as cq
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TColStd import TColStd_SequenceOfAsciiString

from multi_level_vector_review import (
    MAX_MANIFEST_BYTES, MAX_PDF_BYTES, review_vector_stack_opening_evidence,
)
from multi_level_vector_step import (
    MAX_STEP, MIN_FEATURE, _bounded, _close, _fraction, _inside, _need, _unique,
)
from multi_level_vector_wall_step import _digest, _dimension, _wall_layout

AUTHORITY = "reviewed-wall-opening-height-authority-v1"


def _geometry(pdf, manifest, walls, opening):
    evidence = review_vector_stack_opening_evidence(pdf, manifest)
    keys = {"profile", "opening_manifest_sha256", "wall_height_authority_sha256",
            "sill_offset_mm", "header_offset_mm"}
    _need(type(opening) is dict and opening.keys() == keys and opening["profile"] == AUTHORITY,
          "Supply explicit opening height authority.")
    _need(opening["opening_manifest_sha256"] == _digest(manifest) and
          opening["wall_height_authority_sha256"] == _digest(walls),
          "Opening height authority does not match both canonical input digests.")
    entries = _wall_layout(evidence, manifest["wall_review"], walls)
    loc = evidence["opening"]
    level = loc["level"]
    x,y,z,X,Y,Z = dict(entries)[level]
    o,e = map(_fraction, (loc["offset_mm"], loc["end_offset_mm"]))
    sill, header = map(_dimension, (opening["sill_offset_mm"], opening["header_offset_mm"]))
    _need(sill >= MIN_FEATURE and header - sill >= MIN_FEATURE and Z-z-header >= MIN_FEATURE,
          "Sill, opening height and material over the header must each be at least 0.01 mm.")
    if loc["axis"] == "X":
        hole = (x+o,y,z+sill,x+e,Y,z+header)
    else:
        hole = (x,y+o,z+sill,X,y+e,z+header)
    return evidence, entries, level, loc["axis"], hole


def _box(b):
    x,y,z,X,Y,Z = map(float,b)
    return cq.Solid.makeBox(X-x,Y-y,Z-z,cq.Vector(x,y,z))


def _volume(b):
    x,y,z,X,Y,Z = b
    return (X-x)*(Y-y)*(Z-z)


def _corners(bounds):
    x,y,z,X,Y,Z=bounds
    return [(a,b,c) for a in (x,X) for b in (y,Y) for c in (z,Z)]


def _zones(body, hole, axis):
    """Four disjoint boxes define the intended host material independently of the cut."""
    x,y,z,X,Y,Z = body
    a,b,c,A,B,C = hole
    if axis == "X":
        return ((x,y,z,a,Y,Z),(A,y,z,X,Y,Z),(a,y,z,A,Y,c),(a,y,C,A,Y,Z))
    return ((x,y,z,X,b,Z),(x,B,z,X,Y,Z),(x,b,z,X,B,c),(x,b,C,X,B,Z))


def _model(entries, level, axis, hole):
    a,b,c,A,B,C = hole
    # Cross both faces by 1 mm to avoid a coplanar terminating cutter.
    cutter = _box((a,b-1,c,A,B+1,C) if axis == "X" else (a-1,b,c,A+1,B,C))
    shapes=[]
    for key, body in entries:
        s = _box(body)
        if key == level:
            s = s.cut(cutter)
        solids = s.Solids()
        _need(s.isValid() and len(solids)==1, "The native wall cut must retain one valid host solid.")
        shapes.append(solids[0])
    return cq.Compound.makeCompound(shapes)


def _verify(path, entries, level, axis, hole):
    r = STEPControl_Reader()
    _need(r.ReadFile(str(path)) == IFSelect_RetDone, "Cannot reopen wall opening STEP.")
    length, angle, solid_angle = (TColStd_SequenceOfAsciiString() for _ in range(3))
    r.FileUnits(length, angle, solid_angle)
    _need({length.Value(i).ToCString() for i in range(1,length.Length()+1)} == {"millimetre"},
          "Reopened STEP must declare millimetres only.")
    r.SetSystemLengthUnit(1.0)
    _need(r.TransferRoots() > 0, "No STEP shape transferred.")
    shape = cq.Shape.cast(r.OneShape())
    solids = sorted(shape.Solids(),key=lambda s:s.BoundingBox().zmin)
    _need(shape.isValid() and len(solids)==len(shape.Shells())==5 and
          (len(shape.Faces()),len(shape.Edges()),len(shape.Vertices()))==(34,72,48),
          "STEP must contain five walls with exactly one rectangular through-opening.")
    report=[]
    for s,(key, bounds) in zip(solids,entries):
        shell, = s.Shells()
        box=s.BoundingBox()
        got=(box.xmin,box.ymin,box.zmin,box.xmax,box.ymax,box.zmax)
        cut=key==level
        _need(s.isValid() and shell.wrapped.Closed() and
              len(s.Faces())==(10 if cut else 6) and
              all(f.geomType()=="PLANE" for f in s.Faces()) and
              all(e.geomType()=="LINE" for e in s.Edges()) and
              all(_close(a,b) for a,b in zip(got,bounds)),
              "STEP wall topology or bounds differ from reviewed geometry.")
        expected_vertices=_corners(bounds)+(_corners(hole) if cut else [])
        vertices=[v.toTuple() for v in s.Vertices()]
        _need(len(vertices)==len(expected_vertices) and
              all(sum(all(_close(a,b) for a,b in zip(got,expected)) for got in vertices)==1
                  for expected in expected_vertices),
              "STEP wall or opening vertices differ from the reviewed geometry.")
        zones=_zones(bounds,hole,axis) if cut else (bounds,)
        volume=_volume(bounds)-(_volume(hole) if cut else 0)
        _need(math.isclose(s.Volume(),float(volume),rel_tol=1e-9,abs_tol=.01),
              "STEP wall volume differs from the analytic expectation.")
        for zone in zones:
            a,b,c,A,B,C = zone
            _inside(s, (a+A)/2, (b+B)/2, (c+C)/2, True)
            common=s.intersect(_box(zone))
            _need(math.isclose(common.Volume(),float(_volume(zone)),rel_tol=1e-9,abs_tol=.01),
                  "STEP material differs from the expected wall zones.")
        if cut:
            a,b,c,A,B,C=hole
            for pos in (0.1,0.5,0.9):
                x=(a+A)/2 if axis=="X" else a+(A-a)*pos
                y=b+(B-b)*pos if axis=="X" else (b+B)/2
                _inside(s,x,y,(c+C)/2,False)
            _need(not s.intersect(_box(hole)).Solids(), "The intended through-opening contains solid material.")
        report.append({"level":key,"bounds_mm":list(map(str,bounds)),"volume_mm3":str(volume)})
    return report


def export_wall_cut_step(pdf, manifest, wall_height_authority, opening_height_authority, destination):
    evidence, entries, level, axis, hole = _geometry(pdf,manifest,wall_height_authority,opening_height_authority)
    authority_digest=_digest(opening_height_authority)
    target=Path(destination)
    _need(target.suffix.lower()==".step","Supply an explicit new .step destination.")
    _need(not os.path.lexists(target),"Output already exists; choose a new path.")
    with tempfile.TemporaryDirectory(prefix=".wall-cut-export-",dir=target.parent) as directory:
        stage=Path(directory)/"wall-cut.step"
        _need(_model(entries,level,axis,hole).exportStep(str(stage))==IFSelect_RetDone,
              "Failed to write native STEP.")
        data=_bounded(stage,MAX_STEP)
        walls=_verify(stage,entries,level,axis,hole)
        stage.chmod(0o600)
        os.link(stage,target)
    return {"kind":"reviewed_wall_opening_step","units":"mm","pdf_sha256":evidence["pdf_sha256"],
            "opening_manifest_sha256": opening_height_authority["opening_manifest_sha256"],
            "wall_height_authority_sha256": opening_height_authority["wall_height_authority_sha256"],
            "opening_height_authority_sha256":authority_digest,
            "step_sha256":sha256(data).hexdigest(),"bytes":len(data),"walls":walls,
            "opening":{"level":level,"axis":axis,"bounds_mm":list(map(str,hole)),
                       "vertical_source":"separate_reviewed_sill_and_header_offsets"},
            "scope":"One rectangular wall cut only; no door or window type, clearance, IFC semantics, or compliance."}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("pdf","opening_manifest","wall_heights","opening_heights","step"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--confirm-reviewed-wall-cut-export",required=True,action="store_true")
    args=parser.parse_args()
    try:
        def read(path):
            return json.loads(_bounded(path,MAX_MANIFEST_BYTES),object_pairs_hook=_unique)
        result=export_wall_cut_step(_bounded(args.pdf,MAX_PDF_BYTES),read(args.opening_manifest),
                                   read(args.wall_heights),read(args.opening_heights),args.step)
    except (ValueError,RuntimeError,OSError,RecursionError) as exc:
        parser.exit(2,f"Export refused: {exc}\n")
    print(json.dumps(result,sort_keys=True,allow_nan=False))


if __name__=="__main__":
    main()
