"""Explicit local IFC4 export of a reviewed five-storey stack and uncut interior walls."""
import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import tempfile
from uuid import NAMESPACE_URL, uuid5

import cadquery as cq

import multi_level_vector_ifc as slabs
from multi_level_vector_review import MAX_MANIFEST_BYTES, MAX_PDF_BYTES, review_vector_stack_wall_evidence
from multi_level_vector_step import _bounded, _inside, _layout, _need, _unique
from multi_level_vector_wall_step import _digest, _wall_layout


def _augment(layout, rows, source, manifest_hash, authority_hash):
    ifc = slabs.ifc
    target = ifc.file.from_string(slabs._build(layout, source, manifest_hash).decode("ascii"))
    target.header.file_description.description = ("Archi reviewed five-storey slabs and uncut interior walls",)
    body, = target.by_type("IfcGeometricRepresentationSubContext")
    containment = {r.RelatingStructure.Name: r for r in target.by_type("IfcRelContainedInSpatialStructure")}
    namespace = uuid5(NAMESPACE_URL, f"archi-reviewed-five-walls-ifc4:{source}:{manifest_hash}:{authority_hash}")
    e = target.create_entity

    def point(*coords):
        return e("IfcCartesianPoint", Coordinates=tuple(map(float, coords)))

    for level, (x, y, z, X, Y, Z) in rows:
        rel = containment[level]
        dimx, dimy = X-x, Y-y
        profile = e("IfcRectangleProfileDef", ProfileType="AREA", XDim=float(dimx), YDim=float(dimy),
                    Position=e("IfcAxis2Placement2D", Location=point(dimx/2, dimy/2)))
        solid = e("IfcExtrudedAreaSolid", SweptArea=profile, Depth=float(Z-z),
                  Position=e("IfcAxis2Placement3D", Location=point(0,0,0)),
                  ExtrudedDirection=e("IfcDirection", DirectionRatios=(0.,0.,1.)))
        shape = e("IfcShapeRepresentation", ContextOfItems=body, RepresentationType="SweptSolid",
                  RepresentationIdentifier="Body", Items=[solid])
        place = e("IfcLocalPlacement", PlacementRelTo=rel.RelatingStructure.ObjectPlacement,
                  RelativePlacement=e("IfcAxis2Placement3D", Location=point(x,y,0)))
        label = f"{level}-WALL"
        wall = e("IfcWall", GlobalId=ifc.guid.compress(uuid5(namespace,label).hex), Name=label, Tag=label,
                 ObjectPlacement=place, Representation=e("IfcProductDefinitionShape", Representations=[shape]),
                 PredefinedType="SOLIDWALL")
        rel.RelatedElements = (*rel.RelatedElements, wall)
    return target.to_string().encode("ascii")


def _verify_full(data, layout, rows):
    """Native IFC geometry and relationship readback of the complete serialized file."""
    ifc = slabs.ifc
    f = ifc.file.from_string(data.decode("ascii"))
    _need(f.schema == "IFC4" and abs(slabs.calculate_unit_scale(f)-.001) < 1e-12,
          "Expected IFC4 and millimetre units.")
    schema = slabs.json_logger()
    slabs.validate(f, schema)
    _need(not schema.statements, "Combined IFC4 schema validation failed.")
    ids = [o.GlobalId for o in f.by_type("IfcRoot")]
    _need(len(ids) == len(set(ids)), "Combined IFC4 identity is not unique.")
    relations = f.by_type("IfcRelContainedInSpatialStructure")
    by_level = {r.RelatingStructure.Name:r for r in relations}
    walls = f.by_type("IfcWall")
    _need(len(relations) == len(walls) == 5 and set(by_level) == {x[0] for x in rows},
          "Expected one slab and one wall in each of five storeys.")
    matches, report = [], []
    settings = ifc.geom.settings()
    settings.set("use-world-coords", True)
    settings.set("convert-back-units", True)
    settings.set("iterator-output", slabs.SERIALIZED)
    for level, bounds in rows:
        rel = by_level[level]
        st = rel.RelatingStructure
        label = f"{level}-WALL"
        wall, = (p for p in rel.RelatedElements if p.is_a() == "IfcWall")
        slab, = (p for p in rel.RelatedElements if p.is_a() == "IfcSlab")
        _need(len(rel.RelatedElements) == 2 and st.is_a()=="IfcBuildingStorey" and wall in walls and
              len(wall.ContainedInStructure)==1 and not wall.HasOpenings and
              wall.Name==wall.Tag==label and wall.PredefinedType == "SOLIDWALL" and
              len(wall.Representation.ShapeOfProduct)==1 and
              wall.ObjectPlacement.PlacementRelTo == st.ObjectPlacement and
              slabs._same(slabs.get_local_placement(wall.ObjectPlacement)[:3,3], bounds[:3]),
              "Wrong wall type, placement, uncut state or containment.")
        s = slabs._read_solid(wall, settings)
        _need(slabs._same(slabs._bounds(s), bounds), "Wrong native wall bounds.")
        x,y,z,X,Y,Z = bounds
        volume = (X-x)*(Y-y)*(Z-z)
        _need(math.isclose(slabs._volume(s), float(volume), rel_tol=1e-9, abs_tol=.01),
              "Wrong native wall volume.")
        native = cq.Shape.cast(s)
        for xx,yy,zz in ((x+(X-x)*f, y+(Y-y)*g, z+(Z-z)*h)
                         for f in (.01,.5,.99) for g in (.01,.5,.99) for h in (.01,.5,.99)):
            _inside(native, xx,yy,zz,True)
        matches.append((rel, slab, wall))
        report.append({"level":level, "bounds_mm":list(map(str,bounds)), "volume_mm3":str(volume)})
    _need(len({wall.id() for _,_,wall in matches})==5, "A wall is not uniquely contained.")
    # Apply unchanged slab QA to the actual serialized slab entities and exact
    # relations, not a regenerated slab recipe. Removing detached wall products
    # leaves every slab placement, representation, hierarchy, and void intact.
    for rel, slab, wall in matches:
        rel.RelatedElements = [slab]
        representation = wall.Representation
        f.remove(wall)
        f.remove(representation)
    slab_report = slabs._verify(f.to_string().encode("ascii"), layout)
    return slab_report, report


def build_verified_wall_ifc(pdf, manifest, authority):
    _need(slabs.ifc is not None, "Combined IFC4 export requires optional IfcOpenShell.")
    evidence = review_vector_stack_wall_evidence(pdf, manifest)
    layout = _layout(evidence)
    rows = _wall_layout(evidence, manifest, authority)
    source = evidence["pdf_sha256"]
    _need(source == sha256(pdf).hexdigest(), "Review source digest mismatch.")
    manifest_hash, authority_hash = _digest(manifest), _digest(authority)
    data = _augment(layout, rows, source, manifest_hash, authority_hash)
    _need(0 < len(data) <= slabs.MAX_IFC_BYTES, "Generated IFC4 exceeds the supported size.")
    floors, walls = _verify_full(data, layout, rows)
    return data, {"kind":"reviewed_slabs_and_uncut_walls_ifc4", "units":"mm",
                  "pdf_sha256":source, "wall_manifest_sha256":manifest_hash,
                  "height_authority_sha256":authority_hash, "ifc_sha256":sha256(data).hexdigest(),
                  "bytes":len(data), "slabs":floors, "walls":walls,
                  "height_source":"separate_reviewed_input_not_source_extracted",
                  "scope":"Five slabs and five uncut interior walls. No wall openings, doors, materials or construction verification."}


def export_wall_ifc(pdf, manifest, authority, destination):
    out = Path(destination)
    _need(out.suffix.lower() == ".ifc" and not os.path.lexists(out),
          "Choose a new .ifc destination; existing paths are never replaced.")
    data, report = build_verified_wall_ifc(pdf, manifest, authority)
    with tempfile.TemporaryDirectory(prefix=".wall-ifc-", dir=out.parent) as parent:
        stage = Path(parent) / "geometry.ifc"
        with os.fdopen(os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(data)
        stage.chmod(0o600)
        _need(_bounded(stage, slabs.MAX_IFC_BYTES) == data, "Staged IFC4 changed.")
        os.link(stage, out)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("wall_manifest", type=Path)
    parser.add_argument("height_authority", type=Path)
    parser.add_argument("ifc", type=Path, help="New private .ifc destination")
    parser.add_argument("--confirm-reviewed-walls-and-slabs", required=True, action="store_true")
    a = parser.parse_args()
    try:
        def read(path):
            return json.loads(_bounded(path, MAX_MANIFEST_BYTES), object_pairs_hook=_unique)
        result = export_wall_ifc(_bounded(a.pdf, MAX_PDF_BYTES), read(a.wall_manifest), read(a.height_authority), a.ifc)
    except (OSError, TypeError, ValueError, RuntimeError, AttributeError, RecursionError) as exc:
        parser.exit(2, f"IFC export refused: {exc}\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
