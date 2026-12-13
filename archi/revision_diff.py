"""Revision-pinned, per-layer OCCT occupied-volume comparisons."""
from __future__ import annotations

from collections.abc import Mapping
import math

import cadquery as cq
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
from OCP.TopTools import TopTools_ListOfShape

from model import InputError

_METHOD = "occt_symmetric_boolean_difference"
_MAX_LAYERS = 41  # Five shell layers plus up to sixteen partitions and two frames per revision.


class DiffError(InputError):
    """Inputs are invalid or CAD could not reliably verify the exact comparison."""


def _clean(n):
    n = round(n, 6)
    return 0.0 if n == 0.0 else n


def _cad_volume(shape, *, one_solid=False):
    if not isinstance(shape, cq.Shape) or shape.isNull() or not shape.isValid():
        raise DiffError("An input or resulting B-rep was invalid.")
    solids = shape.Solids()
    if one_solid and len(solids)!=1:
        raise DiffError("This comparison requires one valid solid per source layer.")
    volumes=[]
    for solid in solids:
        if not solid.isValid():
            raise DiffError("The resulting B-rep contains an invalid solid.")
        v=solid.Volume()
        if not math.isfinite(v) or v<=0:
            raise DiffError("The CAD kernel produced an invalid occupied volume.")
        volumes.append(v)
    return math.fsum(volumes)


def _boolean_volume(algorithm, first, second):
    op=algorithm()
    args=TopTools_ListOfShape()
    args.Append(first.wrapped)
    tools=TopTools_ListOfShape()
    tools.Append(second.wrapped)
    op.SetArguments(args)
    op.SetTools(tools)
    op.SetNonDestructive(True)
    op.SetRunParallel(False)
    op.Build()
    if not op.IsDone() or (hasattr(op,"HasErrors") and op.HasErrors()):
        raise DiffError("The CAD Boolean operation did not complete.")
    result=op.Shape()
    if result.IsNull():
        raise DiffError("The CAD Boolean operation returned no shape.")
    return _cad_volume(cq.Shape.cast(result))


def compare_revisions(before_shapes, after_shapes, *, from_revision, to_revision):
    """Verify directional cut volumes plus common volume without changing the inputs.

    Layers are compared independently by name. Totals sum layer volumes
    (canonical Archi envelopes have disjoint occupied layer volumes).
    """
    if any(type(n) is not int or n<1 for n in (from_revision,to_revision)):
        raise DiffError("Provide two positive source revision numbers.")
    if not isinstance(before_shapes,Mapping) or not isinstance(after_shapes,Mapping):
        raise DiffError("Comparison requires named CAD shapes from two revisions.")
    layers=set(before_shapes)|set(after_shapes)
    if not 0<len(layers)<=_MAX_LAYERS or any(not isinstance(k,str) or not k or len(k)>80 for k in layers):
        raise DiffError("Comparison requires a bounded set of named CAD layers.")

    rows=[]
    for layer in sorted(layers):
        a,b = before_shapes.get(layer),after_shapes.get(layer)
        try:
            left=_cad_volume(a,one_solid=True) if layer in before_shapes else 0.0
            right=_cad_volume(b,one_solid=True) if layer in after_shapes else 0.0
            # Bound the tolerance in physical mm³; never let building scale
            # suppress increasingly large differences.
            tol=max(1e-5,min(1e-2,max(left,right)*1e-12))
            if a is None or b is None:
                removed,added = left,right
                state="added" if a is None else "removed"
            else:
                removed=_boolean_volume(BRepAlgoAPI_Cut,a,b)
                added=_boolean_volume(BRepAlgoAPI_Cut,b,a)
                common=_boolean_volume(BRepAlgoAPI_Common,a,b)
                if (not math.isclose(left,removed+common,rel_tol=0,abs_tol=tol)
                        or not math.isclose(right,added+common,rel_tol=0,abs_tol=tol)):
                    raise DiffError("CAD comparison did not conserve occupied volume.")
                removed=0.0 if removed<=tol else removed
                added=0.0 if added<=tol else added
                state="modified" if removed or added else "unchanged"
        except (DiffError, RuntimeError, ValueError, ArithmeticError) as exc:
            raise DiffError(f"Could not verify exact occupied-volume comparison for layer {layer}.") from exc
        rows.append({
            "layer":layer,"before_mm3":_clean(left),"after_mm3":_clean(right),
            "added_mm3":_clean(added),"removed_mm3":_clean(removed),
            "net_mm3":_clean(added-removed),"status":state,"tolerance_mm3":tol,
        })
    totals={key:_clean(math.fsum(row[key] for row in rows)) for key in
            ("before_mm3","after_mm3","added_mm3","removed_mm3","net_mm3")}
    return {"from_revision":from_revision,"to_revision":to_revision,
            "method":_METHOD,"units":"mm3","layers":rows,"totals":totals}
