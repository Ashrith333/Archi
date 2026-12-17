"""Local opt-in IFC4 export of five source-reviewed rectangular slab solids."""
import argparse
import io
import json
import math
import os
from hashlib import sha256
from pathlib import Path
import tempfile
from uuid import NAMESPACE_URL, uuid5
import cadquery as cq

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepTools import BRepTools
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS_Shape

from multi_level_vector_review import MAX_MANIFEST_BYTES, MAX_PDF_BYTES, review_vector_stack
from multi_level_vector_step import _bounded, _close, _inside, _layout, _need, _unique

try:
    import ifcopenshell as ifc
    import ifcopenshell.geom
    import ifcopenshell.guid
    from ifcopenshell.ifcopenshell_wrapper import SERIALIZED
    from ifcopenshell.util.placement import get_local_placement
    from ifcopenshell.util.unit import calculate_unit_scale
    from ifcopenshell.validate import json_logger, validate
except ImportError:
    ifc = None

MAX_IFC_BYTES = 256 * 1024
CUT_PAD_MM = 1


def _build(layout, source, manifest_hash):
    xs, ys, levels = layout
    f = ifc.file(schema="IFC4")
    f.header.file_description.description = ("Archi reviewed five-level slab example",)
    f.header.file_name.originating_system = "Archi"
    namespace = uuid5(NAMESPACE_URL, "archi-reviewed-five-slab-ifc4:" + source + ":" + manifest_hash)
    e = f.create_entity

    def root(kind, key, **fields):
        return e(kind, GlobalId=ifc.guid.compress(uuid5(namespace, kind + ":" + key).hex),
                 Name=key, **fields)

    def point(coords):
        return e("IfcCartesianPoint", Coordinates=tuple(map(float, coords)))

    def axis(p=(0, 0, 0)):
        return e("IfcAxis2Placement3D", Location=point(p))

    def place(p=(0, 0, 0), parent=None):
        return e("IfcLocalPlacement", PlacementRelTo=parent, RelativePlacement=axis(p))

    ctx = e("IfcGeometricRepresentationContext", ContextType="Model", CoordinateSpaceDimension=3,
            Precision=1e-5, WorldCoordinateSystem=axis())
    body = e("IfcGeometricRepresentationSubContext", ContextIdentifier="Body", ContextType="Model",
             ParentContext=ctx, TargetView="MODEL_VIEW")
    units = e("IfcUnitAssignment", Units=[
        e("IfcSIUnit", UnitType=k, Prefix="MILLI", Name=n)
        for k, n in (("LENGTHUNIT", "METRE"), ("AREAUNIT", "SQUARE_METRE"),
                     ("VOLUMEUNIT", "CUBIC_METRE"))])

    def rectangle(length, width, depth):
        profile = e("IfcRectangleProfileDef", ProfileType="AREA", XDim=float(length), YDim=float(width),
                    Position=e("IfcAxis2Placement2D", Location=point((length / 2, width / 2))))
        extrusion = e("IfcExtrudedAreaSolid", SweptArea=profile, Position=axis(), Depth=float(depth),
                      ExtrudedDirection=e("IfcDirection", DirectionRatios=(0., 0., 1.)))
        rep = e("IfcShapeRepresentation", ContextOfItems=body, RepresentationIdentifier="Body",
                RepresentationType="SweptSolid", Items=[extrusion])
        return e("IfcProductDefinitionShape", Representations=[rep])

    project = root("IfcProject", "Archi reviewed slab stack", RepresentationContexts=[ctx], UnitsInContext=units)
    site = root("IfcSite", "Site", CompositionType="ELEMENT", ObjectPlacement=place())
    building = root("IfcBuilding", "Building", CompositionType="ELEMENT",
                    ObjectPlacement=place(parent=site.ObjectPlacement))
    storeys = []
    for mark, base, top in levels:
        st = root("IfcBuildingStorey", mark, CompositionType="ELEMENT", Elevation=float(top),
                  ObjectPlacement=place((0, 0, top), building.ObjectPlacement))
        storeys.append(st)
        slab = root("IfcSlab", mark + "-SLAB", Tag=mark + "-SLAB", PredefinedType="FLOOR",
                    ObjectPlacement=place((0, 0, base-top), st.ObjectPlacement),
                    Representation=rectangle(xs[-1], ys[-1], top-base))
        root("IfcRelContainedInSpatialStructure", mark + "-contains", RelatingStructure=st, RelatedElements=[slab])
        if mark == "L2":
            opening = root("IfcOpeningElement", "L2-VOID", Tag="L2-VOID", PredefinedType="OPENING",
                           ObjectPlacement=place((xs[1], ys[1], -CUT_PAD_MM), slab.ObjectPlacement),
                           Representation=rectangle(xs[2]-xs[1], ys[2]-ys[1], top-base+2*CUT_PAD_MM))
            root("IfcRelVoidsElement", "L2-slab-void", RelatingBuildingElement=slab,
                 RelatedOpeningElement=opening)
    for parent, children, tag in ((project, [site], "project-site"), (site, [building], "site-building"),
                                  (building, storeys, "building-storeys")):
        root("IfcRelAggregates", tag, RelatingObject=parent, RelatedObjects=children)
    return f.to_string().encode("ascii")


def _read_solid(product, settings):
    # Build geometry from serialized/reopened IFC and then read the resulting
    # native OpenCascade BRep. Never compare only the input recipe or a bbox.
    geom = ifc.geom.create_shape(settings, product).geometry
    raw = geom.brep_data
    shape = TopoDS_Shape()
    BRepTools.Read_s(shape, io.BytesIO(raw.encode("ascii") if isinstance(raw, str) else raw), BRep_Builder())
    _need(not shape.IsNull(), "IFC did not produce a native shape.")
    ex = TopExp_Explorer(shape, TopAbs_SOLID)
    _need(ex.More(), "IFC did not produce a solid.")
    solid = ex.Current()
    ex.Next()
    _need(not ex.More() and BRepCheck_Analyzer(solid, True).IsValid(),
          "Expected exactly one valid native solid.")
    return solid


def _bounds(solid):
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(solid, b, False, False)
    return b.Get()


def _volume(solid):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(solid, props)
    return props.Mass()


def _same(actual, expected):
    return len(actual) == len(expected) and all(_close(a, b) for a, b in zip(actual, expected))


def _verify(data, layout):
    xs, ys, levels = layout
    f = ifc.file.from_string(data.decode("ascii"))
    _need(f.schema == "IFC4" and abs(calculate_unit_scale(f)-.001) < 1e-12,
          "Expected IFC4 with millimetre length units.")
    schema = json_logger()
    validate(f, schema)
    _need(not schema.statements, "IFC4 schema validation failed.")
    ids = [o.GlobalId for o in f.by_type("IfcRoot")]
    _need(len(ids) == len(set(ids)), "IFC4 identity is not unique.")
    project, = f.by_type("IfcProject")
    site, = f.by_type("IfcSite")
    building, = f.by_type("IfcBuilding")
    all_storeys = f.by_type("IfcBuildingStorey")
    stores = {s.Name: s for s in all_storeys}
    _need(len(all_storeys) == 5 and set(stores) == {row[0] for row in levels},
          "Wrong IFC4 storeys.")
    aggregates = f.by_type("IfcRelAggregates")
    _need(len(aggregates) == 3 and
          {r.RelatingObject.id(): {o.id() for o in r.RelatedObjects} for r in aggregates} ==
          {project.id(): {site.id()}, site.id(): {building.id()},
           building.id(): {x.id() for x in stores.values()}},
          "Invalid IFC4 spatial hierarchy.")
    rels = f.by_type("IfcRelContainedInSpatialStructure")
    _need(len(rels) == 5 and {r.RelatingStructure.id() for r in rels} ==
          {s.id() for s in stores.values()}, "Invalid IFC4 storey containment.")
    opening, = f.by_type("IfcOpeningElement")
    cut, = f.by_type("IfcRelVoidsElement")
    slabs = f.by_type("IfcSlab")
    _need(len(slabs) == 5 and {x.id() for x in f.by_type("IfcProduct")} ==
          {x.id() for x in (site, building, *stores.values(), opening, *slabs)} and
          not f.by_type("IfcRelFillsElement"), "Unexpected IFC4 products or fills.")
    _need(cut.RelatedOpeningElement == opening and opening.PredefinedType == "OPENING",
          "Missing native subtractive opening.")
    settings = ifc.geom.settings()
    settings.set("use-world-coords", True)
    settings.set("convert-back-units", True)
    settings.set("iterator-output", SERIALIZED)
    report = []
    for mark, base, top in levels:
        st = stores[mark]
        rel, = (r for r in rels if r.RelatingStructure == st)
        slab, = rel.RelatedElements
        hole = mark == "L2"
        _need(slab.is_a() == "IfcSlab" and slab.PredefinedType == "FLOOR" and slab.Tag == mark + "-SLAB" and
              st.Elevation == float(top) and st.ObjectPlacement.PlacementRelTo == building.ObjectPlacement and
              _same(get_local_placement(st.ObjectPlacement)[:3,3], (0,0,top)) and
              slab.ObjectPlacement.PlacementRelTo == st.ObjectPlacement and
              _same(get_local_placement(slab.ObjectPlacement)[:3,3], (0,0,base)) and
              (cut.RelatingBuildingElement == slab) == hole, "Wrong slab or void assignment.")
        if hole:
            _need(opening.ObjectPlacement.PlacementRelTo == slab.ObjectPlacement and
                  _same(_bounds(_read_solid(opening, settings)),
                        (xs[1], ys[1], base-CUT_PAD_MM, xs[2], ys[2], top+CUT_PAD_MM)),
                  "Wrong native opening placement or dimensions.")
        solid = _read_solid(slab, settings)
        _need(_same(_bounds(solid), (0,0,base,xs[-1],ys[-1],top)),
              "Wrong native slab placement or dimensions.")
        area = xs[-1]*ys[-1] - ((xs[2]-xs[1])*(ys[2]-ys[1]) if hole else 0)
        volume = area*(top-base)
        _need(math.isclose(_volume(solid), float(volume), rel_tol=1e-9, abs_tol=.01),
              "Wrong net native slab volume.")
        # Center and nearby cells stay in their intended states on every floor.
        # Top and bottom internal probes catch partial depth subtractions.
        native_solid = cq.Shape.cast(solid)
        for z in ((base+top)/2, base+(top-base)/100, top-(top-base)/100):
            for i, (x, X) in enumerate(zip(xs, xs[1:])):
                for j, (y, Y) in enumerate(zip(ys, ys[1:])):
                    _inside(native_solid, (x+X)/2, (y+Y)/2, z, not (hole and i==j==1))
        report.append({"level":mark, "base_mm":str(base), "top_mm":str(top),
                       "volume_mm3":str(volume), "through_void":hole})
    return report


def build_verified_ifc(pdf, manifest):
    """Revalidate original inputs and independently reopen generated IFC4 in memory."""
    _need(ifc is not None, "IFC4 slab export requires optional IfcOpenShell.")
    evidence = review_vector_stack(pdf, manifest)
    _need(evidence.get("pdf_sha256") == sha256(pdf).hexdigest(), "Review source digest mismatch.")
    layout = _layout(evidence)
    source = evidence["pdf_sha256"]
    digest = sha256(json.dumps(manifest, allow_nan=False, sort_keys=True, separators=(",",":")).encode()).hexdigest()
    data = _build(layout, source, digest)
    _need(0 < len(data) <= MAX_IFC_BYTES, "Generated IFC4 exceeds the supported size.")
    slabs = _verify(data, layout)
    return data, {"kind":"reviewed_rectangular_slab_ifc4", "units":"mm", "pdf_sha256":source,
                  "manifest_sha256":digest, "ifc_sha256":sha256(data).hexdigest(), "bytes":len(data),
                  "footprint_mm":evidence["footprint_mm"], "void":evidence["void"], "slabs":slabs,
                  "scope":"Typed slab solids only; no walls, columns, materials or construction verification."}


def export_ifc(pdf, manifest, destination):
    """Verify native IFC bytes before linking a byte-checked private disk copy."""
    out = Path(destination)
    _need(out.suffix.lower() == ".ifc" and not os.path.lexists(out),
          "Choose a new .ifc destination; existing paths are never replaced.")
    data, report = build_verified_ifc(pdf, manifest)
    with tempfile.TemporaryDirectory(prefix=".slab-ifc-", dir=out.parent) as parent:
        stage = Path(parent) / "geometry.ifc"
        with os.fdopen(os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(data)
        stage.chmod(0o600)
        _need(_bounded(stage, MAX_IFC_BYTES) == data, "Staged IFC4 changed.")
        os.link(stage, out)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("review", type=Path, help="Reviewed manifest bound to the PDF digest.")
    parser.add_argument("ifc", type=Path, help="New private .ifc destination; never replaces an existing file.")
    parser.add_argument("--confirm-reviewed-slab-export", required=True, action="store_true")
    args = parser.parse_args()
    try:
        manifest = json.loads(_bounded(args.review, MAX_MANIFEST_BYTES), object_pairs_hook=_unique)
        result = export_ifc(_bounded(args.pdf, MAX_PDF_BYTES), manifest, args.ifc)
    except (OSError, TypeError, ValueError, RuntimeError, AttributeError) as exc:
        parser.exit(2, f"IFC export refused: {exc}\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
