"""Transient two-room STEP. No manifest, client geometry, persisted draft or Save."""
from io import BytesIO
from itertools import combinations

from layout_alternatives import InvalidBrief
from layout_v3_certificate import need
from locked_layout_preview import native, prepare

_LIMIT = 4 * 1024**2


def _select(head, prior, request):
    need(type(request) is dict, "Expected measurements and the selected room order.")
    body = request.copy()
    order = body.pop("entry_order", None)
    need(type(order) is list and len(order) == 2 and all(type(v) is str for v in order),
         "Select two room names in entry order.")
    need(not prior.get("policy", {}).get("exterior_locked"), "Expected the first exterior lock.")
    study = prepare(head, prior, body)
    matches = [v for v in study["candidates"] if v["entry_order"] == order]
    need(len(matches) == 1, "That order is unavailable. Preview the layout again.")
    return body, matches[0]


def _divider_boxes(shell, body, order):
    """Derive independent test volumes from measurements, not the exported model."""
    entry, = [v for v in shell["openings"] if v["id"] == body["entry"]]
    side, center = entry["wall"], entry["center"]
    horizontal = side in ("south", "north")
    forward = side in ("south", "west")
    across, along = shell["length"], shell["depth"]
    if not horizontal:
        across, along = along, across
    t, thick = shell["thickness"], body["thickness"]
    depth = body["first_depth"] if order[0] == body["first"] else body["second_depth"]
    offset = t + depth if forward else along - t - depth - thick
    width, clear = body["door_width"], body["path_width"]

    def prism(x, y, dx, dy, dz):
        return (x, y, 0, dx, dy, dz) if horizontal else (y, x, 0, dy, dx, dz)

    return (prism(t, offset, across-2*t, thick, shell["height"]),
            prism(center-width/2, offset, width, thick, body["door_height"]),
            prism(center-clear/2, 0 if forward else t, clear, along-t, body["path_height"]))


def _native_step(head, body, option, first, locked):
    import cadquery as cq
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
    from OCP.TopAbs import TopAbs_COMPOUND, TopAbs_SOLID
    from OCP.TopoDS import TopoDS_Iterator
    from model import box, solids

    def common(a, b):
        op = BRepAlgoAPI_Common(a.wrapped, b.wrapped)
        need(op.IsDone(), "Cannot verify material.")
        return sum(s.Volume() for s in cq.Shape.cast(op.Shape()).Solids())

    def bounds(s):
        bb = s.BoundingBox()
        return tuple(round(getattr(bb, k), 5) for k in
                     ("xmin", "ymin", "zmin", "xmax", "ymax", "zmax"))

    def count(shape, depth=0):
        if shape.ShapeType() == TopAbs_SOLID:
            return 1
        need(depth < 8 and shape.ShapeType() == TopAbs_COMPOUND, "Unexpected STEP component.")
        it = TopoDS_Iterator(shape)
        total = 0
        while it.More():
            total += count(it.Value(), depth+1)
            it.Next()
        need(total > 0, "Empty STEP assembly.")
        return total

    def reopen(raw, expected):
        need(type(raw) is bytes and 0 < len(raw) <= _LIMIT, "Unsupported preview STEP size.")
        reader = STEPControl_Reader()
        need(reader.ReadStream("preview.step", BytesIO(raw)) == IFSelect_RetDone
             and reader.NbRootsForTransfer() == 1, "Expected one STEP assembly.")
        reader.SetSystemLengthUnit(1.0)
        need(reader.TransferRoots() == 1, "STEP transfer failed.")
        whole = reader.OneShape()
        need(count(whole) == len(expected), "Unexpected STEP body count.")
        actual = cq.Shape.cast(whole).Solids()
        indexed = {bounds(s): s for s in actual}
        need(len(indexed) == len(actual) == len(expected), "Duplicate STEP body.")
        for shape in expected.values():
            got = indexed.pop(bounds(shape), None)
            need(got is not None and got.isValid() and got.Volume() > 0, "Invalid STEP solid.")
            overlap = common(got, shape)
            need(abs(overlap - got.Volume()) < .01 and abs(overlap - shape.Volume()) < .01,
                 "STEP material differs from the measured layout.")
        return actual

    need(0 < len(first) <= _LIMIT and 0 < len(locked) <= _LIMIT, "Unsupported source STEP size.")
    # Reuse the same live native cut and path review as the on-screen option.
    review = native(head, locked, body, {"candidates": [option], "refused": []})
    row, = review["options"]
    need(review["native_verified"] is True and row["entry_order"] == option["entry_order"],
         "The native preview changed.")
    shell = solids(head["model"])
    need(len(shell) == 5, "Expected four walls and a slab.")
    reopen(first, shell)
    reopen(locked, shell)
    shapes = solids(option["candidate_model"])
    need(set(shapes) == set(shell) | {"partition_p9001"}, "Unexpected preview geometry.")
    writer = STEPControl_Writer()
    assembly = cq.Compound.makeCompound(list(shapes.values()))
    need(writer.Transfer(assembly.wrapped, STEPControl_AsIs) == IFSelect_RetDone,
         "STEP export transfer failed.")
    stream = BytesIO()
    need(writer.WriteStream(stream) == IFSelect_RetDone, "STEP export failed.")
    data = stream.getvalue()
    oracle = _divider_boxes(head["model"], body, option["entry_order"])
    wall, gap, path = (box(*args) for args in oracle)
    rows = reopen(data, dict(shell, partition_p9001=wall.cut(gap)))
    need(all(common(a, b) < .01 for a, b in combinations(rows, 2)), "Overlapping STEP solids.")
    need(all(common(s, path) < .01 and common(s, gap) < .01 for s in rows),
         "The STEP blocks the doorway or entry.")
    return data


def _bound_export(read_state, request):
    head, prior, first, locked = state = read_state()
    body, option = _select(head, prior, request)
    data = _native_step(head, body, option, first, locked)
    need(read_state() == state, "Source changed. Preview the current project again.")
    return data


def download(root, pid, request):
    """Called under the existing writer lock. Only trusted, anchored store readers."""
    from intake import InputError
    from project_library import read_project_asset, read_project_revision

    def read_state():
        head = read_project_revision(root, pid, include_provenance=True)
        prior = read_project_revision(root, pid, 1, include_provenance=True)
        need(head["id"] == prior["id"] == pid and head["current_revision"] == 2,
             "Preview the latest locked rectangular brief.")
        return (head, prior, read_project_asset(root, pid, 1, "model.step"),
                read_project_asset(root, pid, 2, "model.step"))

    try:
        return _bound_export(read_state, request)
    except FileNotFoundError:
        raise
    except InvalidBrief as exc:
        raise InputError(str(exc)) from None
    except (ValueError, RuntimeError, TypeError, KeyError, OverflowError, AttributeError):
        raise InputError("Cannot verify this unsaved STEP preview.") from None
