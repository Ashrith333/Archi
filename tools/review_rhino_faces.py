"""Inventory explicit Rhino 7 BRep objects and section reviewer-picked planar faces."""
import argparse
from fractions import Fraction
import hashlib
import itertools
import json
import math
from pathlib import Path
import sys
from uuid import UUID

TOL_MM = 1e-7
BYTE_CAP = 16_000_000
FACE_CAP = 256
COORD_CAP_MM = 100_000
ORIGIN_CAP_MM = 10_000_000_000
ZERO_ORIGIN = (0, 0, 0)
F = Fraction

def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def cross_xy(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def trace(pts, y, start, end):
    hits = set()
    for a,b in zip(pts, pts[1:] + pts[:1]):
        if a[1] == y:
            hits.add((F(a[0]), F(a[2])))
        if min(a[1], b[1]) < y < max(a[1], b[1]):
            t = F(y-a[1], b[1]-a[1])
            hits.add((a[0]+t*(b[0]-a[0]), a[2]+t*(b[2]-a[2])))
    if len(hits) < 2:
        return None
    (x0,z0), (x1,z1) = sorted(hits)
    a,b = max(start,x0), min(end,x1)
    if a >= b:
        return None
    m = (z1-z0)/(x1-x0)
    return a,b,m,z0-m*x0


def sections(trace_records, start, end, level):
    cuts = {F(start), F(end)}
    for a,b,m,c,_ in trace_records:
        cuts.update((a,b))
        if m and a < (level-c)/m < b:
            cuts.add((level-c)/m)
    for (a,b,m,c,_),(d,e,n,f,_) in itertools.combinations(trace_records,2):
        if m != n and max(a,d) < (f-c)/(m-n) < min(b,e):
            cuts.add((f-c)/(m-n))
    cuts = sorted(cuts)
    rows = []
    for a,b in zip(cuts,cuts[1:]):
        x = (a+b)/2
        active = [(m*x+c,m,c,key) for lo,hi,m,c,key in trace_records if lo < x < hi]
        span = {"x_mm":[str(a),str(b)]}
        if not active:
            span.update(kind="missing", delta_z_mm=None, evidence_ids=[],
                        observation="unresolved_no_selected_trace")
        else:
            z,m,c,_ = max(active)
            span.update(kind="level" if z == level else "above" if z > level else "below",
                        observation="selected_trace_observed",
                        delta_z_mm=[str(m*a+c-level),str(m*b+c-level)],
                        evidence_ids=sorted({key for height,_,_,key in active if height == z}))
        rows.append(span)
    seams = []
    for left,right in zip(rows,rows[1:]):
        if left["delta_z_mm"] is None or right["delta_z_mm"] is None:
            continue
        delta = F(right["delta_z_mm"][0])-F(left["delta_z_mm"][1])
        if delta:
            seams.append({"x_mm":left["x_mm"][1],"right_minus_left_mm":str(delta)})
    return rows,seams


def corner(point, origin):
    source = point.X, point.Y, point.Z
    rounded = []
    for component in source:
        require(math.isfinite(component), "non-finite source corner")
        integer = round(component)
        require(abs(component - integer) <= TOL_MM,
                "corner not within the integer-mm coordinate profile")
        rounded.append(integer)
    # Snap the stored source coordinates with the existing tolerance, then
    # subtract the reviewer-declared integer origin in exact integer arithmetic.
    local = tuple(value - offset for value, offset in zip(rounded, origin))
    require(all(abs(value) <= COORD_CAP_MM and abs(raw - offset) <= COORD_CAP_MM
                for value, raw, offset in zip(local, source, origin)),
            "corner outside ±100,000 mm in the declared review frame")
    return local


def ordered(face, origin):
    require(face.IsPlanar(TOL_MM),"curved or unresolved selected face")
    clone=face.DuplicateFace(False)
    require(clone is not None and clone.IsValid and clone.IsSurface and len(clone.Edges)==4,
            "not an untrimmed four-edge face; trimmed faces or holes are unsupported")
    graph={}
    for edge in clone.Edges:
        require(edge.IsLinear(TOL_MM),"nonlinear edge")
        a,b=corner(edge.PointAtStart, origin),corner(edge.PointAtEnd, origin)
        require(a!=b,"degenerate edge")
        graph.setdefault(a,set()).add(b)
        graph.setdefault(b,set()).add(a)
    require(len(graph)==4 and all(len(x)==2 for x in graph.values()),"not a simple four-edge boundary")
    p=[min(graph)]
    while len(p)<4:
        remaining=graph[p[-1]]-set(p)
        require(bool(remaining),"disconnected boundary")
        p.append(min(remaining))
    require(p[0] in graph[p[-1]],"open boundary")
    turns=[cross_xy(p[i],p[(i+1)%4],p[(i+2)%4]) for i in range(4)]
    require(all(x>0 for x in turns) or all(x<0 for x in turns),"vertical or folded projection")
    a,b,c,d=p
    ab=[j-i for i,j in zip(a,b)]
    ac=[j-i for i,j in zip(a,c)]
    ad=[j-i for i,j in zip(a,d)]
    require(sum((ab[(i+1)%3]*ac[(i+2)%3]-ab[(i+2)%3]*ac[(i+1)%3])*ad[i]
                for i in range(3))==0,"snapped corners not coplanar")
    return p


def read_model(rhino, path, digest):
    require(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest),
            "expected a lowercase SHA-256 digest")
    with path.open("rb") as stream:
        data = stream.read(BYTE_CAP + 1)
    require(len(data) <= BYTE_CAP, "file exceeds size cap")
    require(hashlib.sha256(data).hexdigest() == digest, "file digest does not match")
    doc = rhino.File3dm.FromByteArray(data)
    require(doc is not None and doc.ArchiveVersion == 70
            and doc.Settings.ModelUnitSystem == rhino.UnitSystem.Millimeters,
            "expected a Rhino 7 file in millimetres")
    return doc


def face_profile_status(rhino, geometry):
    if geometry is None:
        return "not_found"
    if not isinstance(geometry, rhino.Brep):
        return "unsupported_not_brep"
    if len(geometry.Faces) > FACE_CAP:
        return "unsupported_face_count_exceeds_cap"
    if not geometry.IsValid or not geometry.IsSolid:
        return "unsupported_not_valid_closed_brep"
    return "inspected"


def review_frame(origin):
    return {"units": "mm", "coordinates": "review_local",
            "source_origin_mm": list(origin),
            "source_mapping": "source_xyz_mm = review_local_xyz_mm + source_origin_mm"}


def inventory(rhino, doc, digest, objects, origin):
    require(1 <= len(objects) <= 16 and len(set(objects)) == len(objects),
            "provide 1–16 distinct object GUIDs")
    records = []
    for spec in objects:
        uid = UUID(spec)
        require(str(uid) == spec, "provide an exact canonical object GUID")
        obj = doc.Objects.FindId(uid)
        geometry = obj.Geometry if obj is not None else None
        rec = {"object_guid": spec, "faces": [], "status": face_profile_status(rhino, geometry)}
        if rec["status"] == "inspected":
            for index, face in enumerate(geometry.Faces):
                item = {"face_index": index}
                try:
                    outline = ordered(face, origin)
                except (RuntimeError, AttributeError):
                    item.update(status="unsupported", reason="native face inspection failed")
                except ValueError as error:
                    item.update(status="unsupported", reason=str(error))
                else:
                    item.update(status="candidate", selector=f"{spec}:{index}", boundary_mm=outline,
                                elevation_range_mm=[min(p[2] for p in outline), max(p[2] for p in outline)])
                rec["faces"].append(item)
        records.append(rec)
    return {"source_sha256": digest, "requested_objects": records, "selected_face": None,
            "frame": review_frame(origin), "corner_rounding_max_mm": TOL_MM,
            "caveat": "No candidate is chosen or assigned an architectural role. No walkability or compliance conclusion."}


def section(rhino, doc, args, origin):
    require(all(abs(v) <= COORD_CAP_MM for v in (args.y, args.start, args.end, args.level))
            and args.start < args.end, "invalid section coordinates")
    require(1 <= len(args.face) <= 32 and len(set(args.face)) == len(args.face),
            "provide 1–32 distinct face selectors")
    traces, used = [], []
    for spec in args.face:
        raw_id, raw_index = spec.split(":")
        uid, index = UUID(raw_id), int(raw_index)
        require(f"{uid}:{index}" == spec, "copy an exact GUID:face-index selector")
        obj = doc.Objects.FindId(uid)
        geometry = obj.Geometry if obj is not None else None
        status = face_profile_status(rhino, geometry)
        require(status == "inspected", f"selected object refused: {status}")
        require(0 <= index < len(geometry.Faces), "face index not in selected object")
        outline = ordered(geometry.Faces[index], origin)
        fragment = trace(outline, args.y, args.start, args.end)
        selected = {"face": spec, "boundary_mm": outline,
                    "trace_status": "no_positive_length_intersection", "section_trace": None}
        if fragment:
            a, b, m, c = fragment
            selected.update(trace_status="selected_trace_observed",
                            section_trace={"x_mm": [str(a), str(b)],
                                           "delta_z_mm": [str(m*x+c-args.level) for x in (a,b)]})
            traces.append((*fragment, spec))
        used.append(selected)
    intervals, jumps = sections(traces, args.start, args.end, args.level)
    return {"source_sha256": args.sha256, "selected_faces": used, "y_mm": args.y,
            "level_mm": args.level, "intervals": intervals, "section_level_jumps": jumps,
            "frame": review_frame(origin), "corner_rounding_max_mm": TOL_MM,
            "caveat": "One section line through selected faces only. Missing means no selected evidence. "
                      "No determination of access, walkability, physical continuity, structure or compliance."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    ip = subparsers.add_parser("inventory", help="list face candidates for explicit object GUIDs")
    sp = subparsers.add_parser("section", help="measure explicitly selected faces on one line")
    for sub in (ip, sp):
        sub.add_argument("file", type=Path)
        sub.add_argument("--sha256", required=True)
        sub.add_argument("--origin", nargs=3, type=int, action="append", metavar=("X", "Y", "Z"),
                         help="explicit source position of review origin; integer millimetres")
    ip.add_argument("--object", action="append", required=True)
    sp.add_argument("--face", action="append", required=True)
    for name in ("y", "start", "end", "level"):
        sp.add_argument("--" + name, type=int, required=True)
    args = parser.parse_args()
    try:
        require(args.origin is None or len(args.origin) == 1, "provide at most one --origin")
        origin = tuple(args.origin[0]) if args.origin else ZERO_ORIGIN
        require(all(abs(value) <= ORIGIN_CAP_MM for value in origin), "review origin outside ±10,000,000,000 mm")
        import rhino3dm
        doc = read_model(rhino3dm, args.file, args.sha256)
        if args.command == "inventory":
            result = inventory(rhino3dm, doc, args.sha256, args.object, origin)
        else:
            result = section(rhino3dm, doc, args, origin)
    except ImportError:
        print("Review refused: install the optional Rhino dependency rhino3dm", file=sys.stderr)
        return 2
    except (ValueError, OSError, TypeError, RuntimeError, AttributeError) as error:
        print(f"Review refused: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
