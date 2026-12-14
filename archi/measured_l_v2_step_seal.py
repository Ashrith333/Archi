"""Verify native readback without changing the STEP bytes or any sealed record."""
from io import BytesIO
import math

import cadquery as cq
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader

from measured_l_geometry import Refusal, save_step
from revision_diff import compare_revisions


def reopen_verified_step(raw,shapes,revision):
    """Read pinned STEP in memory and verify its actual solids against the typed recipe."""
    reader=STEPControl_Reader()
    if (reader.ReadStream("measured-l-local.step",BytesIO(raw))!=IFSelect_RetDone or
            reader.TransferRoots()!=len(shapes)):
        raise Refusal("Could not reopen the complete STEP before sealing.")
    restored=cq.Shape.cast(reader.OneShape()).Solids()
    if len(restored)!=len(shapes):
        raise Refusal("The reopened STEP did not preserve the exact solid count.")
    def key(value):
        b=value.BoundingBox()
        return (b.xmin,b.ymin,b.zmin,b.xmax,b.ymax,b.zmax)
    indexed={}
    for name,shape in shapes.items():
        candidates=[obj for obj in restored if all(math.isclose(x,y,abs_tol=.001,rel_tol=0)
                      for x,y in zip(key(shape),key(obj)))]
        if len(candidates)!=1:
            raise Refusal("Could not pair a reopened native solid with its exact intended layer.")
        indexed[name]=candidates[0]
    diff=compare_revisions(shapes,indexed,from_revision=revision,to_revision=revision)
    if any(row["status"]!="unchanged" for row in diff["layers"]):
        raise Refusal("One layer of the reopened STEP differs from the intended solid.")
    return indexed


def sealed_step(shapes,revision):
    raw=save_step(shapes)
    reopen_verified_step(raw,shapes,revision)
    return raw
