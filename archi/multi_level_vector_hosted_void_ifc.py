"""Opt-in local IFC4 export of reviewed slabs and walls with separate hosted voids."""
import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import tempfile
from uuid import NAMESPACE_URL, uuid5

import cadquery as cq
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.gp import gp_Dir, gp_Pln, gp_Pnt

import multi_level_vector_ifc as ifc_base
import multi_level_vector_wall_ifc as stack
import multi_level_vector_wall_cut_step as wall_cut
from multi_level_vector_review import MAX_MANIFEST_BYTES, MAX_PDF_BYTES
from multi_level_vector_step import _bounded, _inside, _layout, _need, _unique
from multi_level_vector_wall_step import _digest

PROFILE = "reviewed_slabs_and_walls_with_hosted_voids_ifc4"


def _cutter(hole, axis):
    x, y, z, X, Y, Z = hole
    p = ifc_base.CUT_PAD_MM
    return (x, y-p, z, X, Y+p, Z) if axis == "X" else (x-p, y, z, X+p, Y, Z)


def _add_wall_opening(data, rows, level, axis, hole, opening_digest):
    ifc = ifc_base.ifc
    f = ifc.file.from_string(data.decode("ascii"))
    f.header.file_description.description = ("Archi reviewed slabs and walls with hosted voids",)
    host, = (w for w in f.by_type("IfcWall") if w.Tag == level+"-WALL")
    body, = f.by_type("IfcGeometricRepresentationSubContext")
    base = dict(rows)[level][:3]
    x,y,z,X,Y,Z = _cutter(hole, axis)
    dimx,dimy = X-x,Y-y
    ns = uuid5(NAMESPACE_URL, "archi-reviewed-hosted-wall-void:" + host.GlobalId + ":" + opening_digest)
    e = f.create_entity

    def point(*coords):
        return e("IfcCartesianPoint", Coordinates=tuple(map(float, coords)))

    def place(*coords):
        return e("IfcAxis2Placement3D", Location=point(*coords))

    profile = e("IfcRectangleProfileDef", ProfileType="AREA", XDim=float(dimx),YDim=float(dimy),
                Position=e("IfcAxis2Placement2D", Location=point(dimx/2,dimy/2)))
    extrusion = e("IfcExtrudedAreaSolid", SweptArea=profile, Depth=float(Z-z),
                  Position=place(0,0,0),
                  ExtrudedDirection=e("IfcDirection", DirectionRatios=(0.,0.,1.)))
    rep = e("IfcShapeRepresentation", ContextOfItems=body, RepresentationType="SweptSolid",
            RepresentationIdentifier="Body", Items=[extrusion])
    local = e("IfcLocalPlacement", PlacementRelTo=host.ObjectPlacement,
              RelativePlacement=place(x-base[0],y-base[1],z-base[2]))
    label = level+"-WALL-VOID"
    opening = e("IfcOpeningElement", GlobalId=ifc.guid.compress(uuid5(ns,"opening").hex),
                Name=label, Tag=label, ObjectPlacement=local, PredefinedType="OPENING",
                Representation=e("IfcProductDefinitionShape", Representations=[rep]))
    e("IfcRelVoidsElement", GlobalId=ifc.guid.compress(uuid5(ns,"void-relation").hex),
      Name=level+"-wall-void", RelatingBuildingElement=host, RelatedOpeningElement=opening)
    return f.to_string().encode("ascii")


def _wall_section(solid, bounds, axis, hole):
    """Verify the contours of one cut through the already-reopened native host."""
    off = 1 if axis == "X" else 0
    along = 1 - off
    coord = (bounds[off] + bounds[off + 3]) / 2
    point, normal = [0., 0., 0.], [0., 0., 0.]
    point[off], normal[off] = float(coord), 1.
    plane = gp_Pln(gp_Pnt(*point), gp_Dir(*normal))
    # Bound the finite plane using the admitted host extents, not IFC entities.
    margin = 1 + max(abs(float(v)) for v in bounds)
    face = BRepBuilderAPI_MakeFace(plane, -margin, margin, -margin, margin).Face()
    cut = BRepAlgoAPI_Common(solid.wrapped, face)
    _need(cut.IsDone(), "Native wall section could not be cut.")
    faces = cq.Shape.cast(cut.Shape()).Faces()
    _need(len(faces) == 1 and faces[0].isValid(), "Expected one valid native wall section face.")
    section = faces[0]
    inner = section.innerWires()
    _need(len(inner) == 1, "Expected one enclosed opening in the native wall section.")

    def check_wire(wire, expected):
        lo, low, hi, high = (expected[i] for i in (along, 2, along + 3, 5))
        expected_corners = sorted((float(u), float(z)) for u in (lo,hi) for z in (low,high))
        vertices = wire.Vertices()
        _need(len(vertices) == len(wire.Edges()) == 4 and wire.IsClosed() and
              all(edge.geomType() == "LINE" for edge in wire.Edges()),
              "Expected straight closed rectangular section contours.")
        xyz = [(v.X, v.Y, v.Z) for v in vertices]
        actual_corners = sorted((p[along], p[2]) for p in xyz)
        # Match points irrespective of order and tiny round-off in the first coordinate.
        unmatched = actual_corners[:]
        for u,z in expected_corners:
            hits = [i for i,(a,b) in enumerate(unmatched)
                    if math.isclose(a,u,rel_tol=0,abs_tol=1e-5) and
                    math.isclose(b,z,rel_tol=0,abs_tol=1e-5)]
            _need(len(hits)==1, "Native section contour differs from the reviewed coordinates.")
            unmatched.pop(hits[0])
        _need(all(math.isclose(p[off],float(coord),rel_tol=0,abs_tol=1e-5) for p in xyz),
              "Native section is not on the expected plane.")
        return [str(v) for v in (lo,low,hi,high)]

    outer = check_wire(section.outerWire(),bounds)
    opening = check_wire(inner[0],hole)
    area = (bounds[along+3]-bounds[along])*(bounds[5]-bounds[2]) - (
        (hole[along+3]-hole[along])*(hole[5]-hole[2]))
    _need(math.isclose(section.Area(),float(area),rel_tol=1e-9,abs_tol=.01),
          "Native wall section area differs.")
    return {"fixed_axis":"Y" if axis=="X" else "X","fixed_coordinate_mm":str(coord),
            "horizontal_axis":axis,"vertical_axis":"Z","outer_bounds_mm":outer,
            "opening_bounds_mm":opening,"net_area_mm2":str(area)}


def _verify(data, layout, rows, level, axis, hole):
    """Verify the actual reopened IFC relationship, cutter and net native solids."""
    ifc = ifc_base.ifc
    f = ifc.file.from_string(data.decode("ascii"))
    _need(f.schema == "IFC4" and abs(ifc_base.calculate_unit_scale(f)-.001) < 1e-12,
          "Expected IFC4 and millimetre units.")
    schema = ifc_base.json_logger()
    ifc_base.validate(f, schema)
    _need(not schema.statements, "Hosted void IFC4 schema validation failed.")
    ids = [o.GlobalId for o in f.by_type("IfcRoot")]
    _need(len(ids) == len(set(ids)), "Hosted void IFC4 identity is not unique.")
    products, rels = f.by_type("IfcOpeningElement"), f.by_type("IfcRelVoidsElement")
    _need(len(products)==len(rels)==2 and not f.by_type("IfcRelFillsElement"),
          "Expected exactly two openings and no door or window fills.")
    _need({r.RelatedOpeningElement.id() for r in rels}=={o.id() for o in products},
          "Openings must have two distinct relations.")
    wall_cuts = [r for r in rels if r.RelatingBuildingElement.is_a()=="IfcWall"]
    slab_cuts = [r for r in rels if r.RelatingBuildingElement.is_a()=="IfcSlab"]
    _need(len(wall_cuts)==len(slab_cuts)==1 and
          slab_cuts[0].RelatingBuildingElement.Tag=="L2-SLAB",
          "Expected a separate L2 slab void and one wall void.")
    rel = wall_cuts[0]
    wall, opening = rel.RelatingBuildingElement, rel.RelatedOpeningElement
    label = level+"-WALL-VOID"
    _need(wall.Tag==level+"-WALL" and opening.Name==opening.Tag==label and
          opening.PredefinedType=="OPENING" and
          opening.ObjectPlacement.PlacementRelTo==wall.ObjectPlacement and
          not opening.ContainedInStructure and len(opening.VoidsElements)==1,
          "Wrong native wall-opening host, type or placement.")
    settings = ifc.geom.settings()
    settings.set("use-world-coords",True)
    settings.set("convert-back-units",True)
    settings.set("iterator-output",ifc_base.SERIALIZED)
    cutter_bounds = _cutter(hole,axis)
    cutter = ifc_base._read_solid(opening,settings)
    _need(ifc_base._same(ifc_base._bounds(cutter),cutter_bounds) and
          math.isclose(ifc_base._volume(cutter),float(wall_cut._volume(cutter_bounds)),
                       rel_tol=1e-9,abs_tol=.01),
          "Wrong native wall cutter bounds or volume.")

    bounds = dict(rows)[level]
    net = ifc_base._read_solid(wall,settings)
    solid = cq.Shape.cast(net)
    expected_volume = wall_cut._volume(bounds)-wall_cut._volume(hole)
    _need(ifc_base._same(ifc_base._bounds(net),bounds) and
          math.isclose(ifc_base._volume(net),float(expected_volume),rel_tol=1e-9,abs_tol=.01)
          and len(solid.Shells())==1 and solid.Shells()[0].wrapped.Closed(),
          "Wrong native cut wall bounds, volume or closure.")
    for zone in wall_cut._zones(bounds,hole,axis):
        a,b,c,A,B,C = zone
        _inside(solid,(a+A)/2,(b+B)/2,(c+C)/2,True)
        _need(math.isclose(solid.intersect(wall_cut._box(zone)).Volume(),
                          float(wall_cut._volume(zone)), rel_tol=1e-9,abs_tol=.01),
              "Native material outside the wall opening differs.")
    a,b,c,A,B,C = hole
    for t in (.1,.5,.9):
        x = (a+A)/2 if axis=="X" else a+(A-a)*t
        y = b+(B-b)*t if axis=="X" else (b+B)/2
        _inside(solid,x,y,(c+C)/2,False)
    _need(not solid.intersect(wall_cut._box(hole)).Solids(),
          "The intended wall through-opening contains solid material.")

    section = _wall_section(solid,bounds,axis,hole)

    # Verify every underlying native slab and gross wall against the original
    # serializer, including the real L2 slab void. Remove only the tested wall
    # cut in this disposable readback, never from the output bytes.
    representation = opening.Representation
    f.remove(rel)
    f.remove(opening)
    f.remove(representation)
    slab_report,wall_report = stack._verify_full(f.to_string().encode("ascii"),layout,rows)
    for row in wall_report:
        row["through_void"] = row["level"]==level
        if row["through_void"]:
            row["volume_mm3"] = str(expected_volume)
    return slab_report, wall_report, section


def build_verified_hosted_void_ifc(pdf, manifest, wall_heights, opening_heights):
    _need(ifc_base.ifc is not None, "Hosted void IFC4 requires optional IfcOpenShell.")
    evidence,rows,level,axis,hole = wall_cut._geometry(pdf,manifest,wall_heights,opening_heights)
    layout = _layout(evidence)
    source = evidence["pdf_sha256"]
    _need(source==sha256(pdf).hexdigest(),"Review source digest mismatch.")
    md,wd,od = map(_digest,(manifest,wall_heights,opening_heights))
    base = stack._augment(layout,rows,source,_digest(manifest["wall_review"]),wd)
    data = _add_wall_opening(base,rows,level,axis,hole,od)
    _need(0<len(data)<=ifc_base.MAX_IFC_BYTES,"Generated IFC4 exceeds the supported size.")
    slabs,walls,section = _verify(data,layout,rows,level,axis,hole)
    return data, {"kind":PROFILE,"units":"mm","pdf_sha256":source,"opening_manifest_sha256":md,
                  "wall_height_authority_sha256":wd,"opening_height_authority_sha256":od,
                  "ifc_sha256":sha256(data).hexdigest(),"bytes":len(data),"slabs":slabs,"walls":walls,
                  "opening":{"host":level+"-WALL","axis":axis,"bounds_mm":list(map(str,hole)),
                             "vertical_source":"separate_reviewed_sill_and_header_offsets",
                             "section_readback":section},
                  "scope":"Five slabs and walls, one slab void and one wall void; no fillers, type inference or construction verification."}


def export_hosted_void_ifc(pdf, manifest, wall_heights, opening_heights, destination):
    target = Path(destination)
    _need(target.suffix.lower()==".ifc" and not os.path.lexists(target),
          "Choose a new .ifc destination; existing paths are never replaced.")
    data, report = build_verified_hosted_void_ifc(pdf,manifest,wall_heights,opening_heights)
    with tempfile.TemporaryDirectory(prefix=".hosted-ifc-",dir=target.parent) as parent:
        stage=Path(parent)/"geometry.ifc"
        with os.fdopen(os.open(stage,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as stream:
            stream.write(data)
        _need(_bounded(stage,ifc_base.MAX_IFC_BYTES)==data,"Staged IFC4 changed.")
        os.link(stage,target)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("pdf","opening_manifest","wall_heights","opening_heights","ifc"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--confirm-reviewed-hosted-voids",required=True,action="store_true")
    args=parser.parse_args()
    try:
        def read(path):
            return json.loads(_bounded(path,MAX_MANIFEST_BYTES),object_pairs_hook=_unique)
        report=export_hosted_void_ifc(_bounded(args.pdf,MAX_PDF_BYTES),read(args.opening_manifest),
                                      read(args.wall_heights),read(args.opening_heights),args.ifc)
    except (OSError,TypeError,ValueError,RuntimeError,AttributeError,RecursionError) as exc:
        parser.exit(2,f"IFC export refused: {exc}\n")
    print(json.dumps(report,sort_keys=True,allow_nan=False))


if __name__=="__main__":
    main()
