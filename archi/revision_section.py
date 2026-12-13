"""Read-only global XY occupied-area differences at a transverse saved CAD cut."""
from __future__ import annotations

import math

import cadquery as cq
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
from OCP.TopTools import TopTools_ListOfShape

from section_view import SectionError, _EPS, _clean, _ring, _span

METHOD = "occt_xy_section_occupancy_difference"
_MAX_PARTS = 23
_MAX_REGIONS = 128
_MAX_POINTS = 8192
_AREA_TOL = 1e-4


def _section(shapes, z):
    if not 0 < len(shapes) <= _MAX_PARTS:
        raise SectionError("This plan cut supports a bounded rectangular model with up to 23 CAD parts.")
    if any(not isinstance(s,cq.Shape) or s.isNull() or not s.isValid() or len(s.Solids())!=1
           for s in shapes.values()):
        raise SectionError("Plan comparison needs one valid CAD solid per layer.")
    spans={key:_span(s.BoundingBox(),"z") for key,s in shapes.items()}
    if not min(a for a,_ in spans.values())+_EPS < z < max(b for _,b in spans.values())-_EPS:
        raise SectionError("Place the plan cut inside both saved models, away from their boundaries.")
    plane=cq.Plane(origin=(0,0,z),normal=(0,0,1))
    faces=[]
    for key,s in shapes.items():
        for face in s.Faces():
            a,b=_span(face.BoundingBox(),"z")
            if face.geomType()=="PLANE" and abs(a-z)<=_EPS and abs(b-z)<=_EPS:
                raise SectionError("The plan cut coincides with a saved CAD face. Move it slightly and try again.")
        a,b=spans[key]
        if a < z < b:
            faces.extend(cq.Workplane(plane).add(s).section().val().Faces())
    if not faces or len(faces)>_MAX_REGIONS:
        raise SectionError("This cut must produce a bounded non-empty set of planar CAD regions in both revisions.")
    return faces


def _boolean(algorithm, first, second):
    args=TopTools_ListOfShape()
    args.Append(cq.Compound.makeCompound(first).wrapped)
    tools=TopTools_ListOfShape()
    tools.Append(cq.Compound.makeCompound(second).wrapped)
    op=algorithm()
    op.SetArguments(args)
    op.SetTools(tools)
    op.SetNonDestructive(True)
    op.SetRunParallel(False)
    op.Build()
    if not op.IsDone() or (hasattr(op,"HasErrors") and op.HasErrors()) or op.Shape().IsNull():
        raise SectionError("The CAD kernel could not verify this plan difference.")
    return cq.Shape.cast(op.Shape()).Faces()


def _regions(faces, z, *, linework=True):
    if len(faces)>_MAX_REGIONS:
        raise SectionError("This plan cut contains too many disjoint CAD regions.")
    regions=[]
    areas=[]
    points=0
    for face in faces:
        a,b=_span(face.BoundingBox(),"z")
        if face.geomType()!="PLANE" or abs(a-z)>_EPS or abs(b-z)>_EPS or not face.isValid():
            raise SectionError("The plan cut has invalid or non-planar CAD regions.")
        area=face.Area()
        if not math.isfinite(area) or area<=0:
            raise SectionError("The CAD kernel returned an invalid section area.")
        areas.append(area)
        if not linework:
            continue
        outline,outer_area=_ring(face.outerWire(),0,1)
        holes=sorted(_ring(wire,0,1,is_hole=True) for wire in face.innerWires())
        if not math.isclose(area,outer_area-math.fsum(value for _,value in holes),
                            rel_tol=0,abs_tol=_AREA_TOL):
            raise SectionError("Plan linework does not conserve the verified CAD face area.")
        rings=[outline,*[outline for outline,_ in holes]]
        points+=sum(len(loop) for loop in rings)
        if points>_MAX_POINTS:
            raise SectionError("This plan cut exceeds the supported linework size.")
        regions.append({"loops_mm":rings,"area_mm2":_clean(area)})
    return {"regions":sorted(regions,key=lambda row:row["loops_mm"]),"area_mm2":_clean(math.fsum(areas))}


def compare_sections(before, after, *, from_revision, to_revision, z_mm):
    """Intersect then subtract. This is a physical plane, never a projection."""
    if any(type(n) is not int or n<1 for n in (from_revision,to_revision)) or from_revision==to_revision:
        raise SectionError("Choose two distinct saved revision numbers.")
    if type(z_mm) not in (int,float) or not -1_000_000 <= z_mm <= 1_000_000:
        raise SectionError("Enter a finite local Z coordinate in millimetres.")
    try:
        a,b=_section(before,z_mm),_section(after,z_mm)
        before_view,after_view=_regions(a,z_mm),_regions(b,z_mm,linework=False)
        removed=_regions(_boolean(BRepAlgoAPI_Cut,a,b),z_mm)
        added=_regions(_boolean(BRepAlgoAPI_Cut,b,a),z_mm)
        common=_regions(_boolean(BRepAlgoAPI_Common,a,b),z_mm,linework=False)
        for full,difference in ((before_view,removed),(after_view,added)):
            if not math.isclose(full["area_mm2"],common["area_mm2"]+difference["area_mm2"],
                                rel_tol=0,abs_tol=_AREA_TOL):
                raise SectionError("The plan comparison did not conserve occupied CAD area.")
    except SectionError:
        raise
    except (RuntimeError,ValueError,ArithmeticError) as exc:
        raise SectionError("Could not verify exact occupied geometry at this plan cut.") from exc
    return {"method":METHOD,"units":"mm2","from_revision":from_revision,"to_revision":to_revision,
            "committed":False,"plane":{"axis":"z","coordinate_mm":z_mm,"u_world_axis":"x","v_world_axis":"y"},
            "before":before_view,"after_area_mm2":after_view["area_mm2"],
            "added":added,"removed":removed}
