"""Optional semantic IFC4 export for bounded Archi envelope and courtyard graphs.

Exports native SweptSolid walls/slab and hosted opening voids, not editable
families, native RVT, or a claim of certified IFC Model View Definition.
"""
import math
from uuid import NAMESPACE_URL, uuid4, uuid5

from model import InputError, is_courtyard, validate
from partition import partition_footprint

try:
    import ifcopenshell
except (ImportError, OSError):
    ifcopenshell = None


COURTYARD_FILE_DESCRIPTION="Archi IFC4 semantic courtyard"


def ifc_available():
    return ifcopenshell is not None


def build_ifc(model, *, project_id=None):
    """Author geometric SweptSolid products and semantic voids; no meshes or fake fills."""
    if not ifc_available():
        raise InputError("IFC export requires the optional IfcOpenShell package.")
    validate(model)
    courtyard=is_courtyard(model)
    if courtyard and model.get("window_assemblies"):
        raise InputError("Courtyard IFC export does not yet represent window framing.")
    f = ifcopenshell.file(schema="IFC4")
    f.header.file_description.description = (COURTYARD_FILE_DESCRIPTION if courtyard else "Archi IFC4 semantic envelope",)
    f.header.file_name.originating_system = "Archi"
    namespace = uuid5(NAMESPACE_URL, "archi-ifc-project:" + str(project_id)) if project_id is not None else uuid4()
    e = f.create_entity

    def root(kind, *, name, identity=None, **fields):
        # Same project + semantic role yields the same ID on later revisions.
        # Repeated standard display names (e.g. Pset_WallCommon) use a
        # per-element identity without changing the IFC standard name.
        key = name if identity is None else identity
        guid = ifcopenshell.guid.compress(uuid5(namespace, f"{kind}:{key}").hex)
        return e(kind, GlobalId=guid, Name=name, **fields)

    def point(coords):
        return e("IfcCartesianPoint", Coordinates=tuple(map(float, coords)))

    def axis3(x=0, y=0, z=0):
        return e("IfcAxis2Placement3D", Location=point((x, y, z)))

    def place(parent=None, coords=(0, 0, 0)):
        return e("IfcLocalPlacement", PlacementRelTo=parent, RelativePlacement=axis3(*coords))

    context = e(
        "IfcGeometricRepresentationContext", ContextType="Model",
        CoordinateSpaceDimension=3, Precision=1e-5, WorldCoordinateSystem=axis3(),
    )
    body = e(
        "IfcGeometricRepresentationSubContext", ContextIdentifier="Body", ContextType="Model",
        ParentContext=context, TargetView="MODEL_VIEW",
    )
    unit_spec = e(
        "IfcUnitAssignment",
        Units=[e("IfcSIUnit", UnitType=kind, Prefix="MILLI", Name=name) for kind, name in (
            ("LENGTHUNIT", "METRE"), ("AREAUNIT", "SQUARE_METRE"), ("VOLUMEUNIT", "CUBIC_METRE")
        )],
    )
    project = root("IfcProject", name="Archi project", RepresentationContexts=[context], UnitsInContext=unit_spec)
    site = root("IfcSite", name="Site", CompositionType="ELEMENT", ObjectPlacement=place())
    building = root("IfcBuilding", name="Building", CompositionType="ELEMENT", ObjectPlacement=place(site.ObjectPlacement))
    storey = root("IfcBuildingStorey", name="Ground", CompositionType="ELEMENT", ObjectPlacement=place(building.ObjectPlacement), Elevation=0.0)
    for parent, child in ((project, site), (site, building), (building, storey)):
        root("IfcRelAggregates", name=f"{parent.is_a()} contains {child.is_a()}", RelatingObject=parent, RelatedObjects=[child])

    def representation(length, width, height):
        # IFC rectangle profiles are centred on Position, so translate by half the extent
        # to anchor the body at product-local southwest and use product-local +Z extrusion.
        if not all(math.isfinite(v) and v > 0 for v in (length, width, height)):
            raise InputError("Invalid rectangular solid dimensions")
        at = e("IfcAxis2Placement2D", Location=point((length/2, width/2)))
        profile = e("IfcRectangleProfileDef", ProfileType="AREA", Position=at, XDim=float(length), YDim=float(width))
        solid = e(
            "IfcExtrudedAreaSolid", SweptArea=profile, Position=axis3(),
            ExtrudedDirection=e("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)), Depth=float(height),
        )
        shape = e("IfcShapeRepresentation", ContextOfItems=body, RepresentationIdentifier="Body",
                  RepresentationType="SweptSolid", Items=[solid])
        return e("IfcProductDefinitionShape", Representations=[shape])

    if courtyard:
        _courtyard_products(model,e,root,place,representation,storey)
        return f

    length, depth, thickness, height, slab_thickness = (float(model[k]) for k in ("length","depth","thickness","height","slab"))
    if 2*thickness>=min(length, depth):
        raise InputError("Wall thickness consumes the clear footprint")
    wall_geometry = {
        "south": ((0,0,0), (length,thickness,height)),
        "north": ((0,depth-thickness,0), (length,thickness,height)),
        "west": ((0,thickness,0), (thickness,depth-2*thickness,height)),
        "east": ((length-thickness,thickness,0), (thickness,depth-2*thickness,height)),
    }
    walls = {
        side: root("IfcWall", name=side.capitalize()+" wall", PredefinedType="STANDARD",
                   ObjectPlacement=place(storey.ObjectPlacement, pos), Representation=representation(*size))
        for side, (pos,size) in wall_geometry.items()
    }
    slab = root("IfcSlab", name="Floor slab", PredefinedType="FLOOR",
                ObjectPlacement=place(storey.ObjectPlacement, (0,0,-slab_thickness)),
                Representation=representation(length,depth,slab_thickness))
    partitions=[]
    for part in sorted(model.get("partitions",[]),key=lambda spec:spec["id"]):
        label=part["id"]
        x0,y0,x1,y1=partition_footprint(part)
        host=root("IfcWall",name=f"Partition {label}",Tag=label,PredefinedType="PARTITIONING",
                  ObjectPlacement=place(storey.ObjectPlacement,(x0,y0,0)),
                  Representation=representation(x1-x0,y1-y0,part["height"]))
        partitions.append(host)
        properties=[e("IfcPropertySingleValue",Name=key,NominalValue=e("IfcBoolean",False))
                    for key in ("IsExternal","LoadBearing")]
        pset=root("IfcPropertySet",name="Pset_WallCommon",identity=f"{label}:Pset_WallCommon",
                  HasProperties=properties)
        root("IfcRelDefinesByProperties",name=f"Partition {label} wall properties",
             RelatedObjects=[host],RelatingPropertyDefinition=pset)
        door=part.get("doorway")
        if door is None:
            continue
        mark=door["id"]
        clear_width,clear_height=door["width"],door["height"]
        lo=door["center"]-clear_width/2
        # Door void exactly spans both host thickness faces at floor level;
        # no opening cutter crosses into another partition or the slab.
        if part["axis"]=="x":
            pos,size=(lo-x0,0,0),(clear_width,y1-y0,clear_height)
        else:
            pos,size=(0,lo-y0,0),(x1-x0,clear_width,clear_height)
        opening=root("IfcOpeningElement",name=mark,Tag=mark,ObjectType="Door void",
                     PredefinedType="OPENING",ObjectPlacement=place(host.ObjectPlacement,pos),
                     Representation=representation(*size))
        root("IfcRelVoidsElement",name=mark+" void",RelatingBuildingElement=host,RelatedOpeningElement=opening)
    if partitions:
        wall_type=root("IfcWallType",name="Freestanding interior partition",PredefinedType="PARTITIONING")
        root("IfcRelDefinesByType",name="Interior partition type assignment",
             RelatedObjects=partitions,RelatingType=wall_type)
    root("IfcRelContainedInSpatialStructure", name="Ground-floor elements",
         RelatedElements=[*walls.values(), slab, *partitions], RelatingStructure=storey)

    for op in model["openings"]:
        side, label = op["wall"], op["id"]
        width, op_height, sill = float(op["width"]), float(op["height"]), float(op["base"])
        lo, hi = float(op["center"])-width/2, float(op["center"])+width/2
        if side not in walls or not thickness < lo < hi < (length if side in ("north","south") else depth)-thickness or not 0 <= sill < sill+op_height < height:
            raise InputError(f"Out-of-envelope opening: {label}")
        # Extend only through the wall thickness to make Boolean subtraction robust.
        # Keep clear opening dimensions (along wall and height) untouched.
        pad = 1.0
        if side in ("north","south"):
            pos, size = (lo,-pad,sill), (width,thickness+2*pad,op_height)
        else:
            pos, size = (-pad,lo-thickness,sill), (thickness+2*pad,width,op_height)
        host = walls[side]
        opening = root(
            "IfcOpeningElement", name=label, PredefinedType="OPENING",
            ObjectType="Door void" if label.startswith("D") else "Window void",
            ObjectPlacement=place(host.ObjectPlacement, pos), Representation=representation(*size),
        )
        root("IfcRelVoidsElement", name=label+" void", RelatingBuildingElement=host, RelatedOpeningElement=opening)

    return f


def _courtyard_specs(model):
    height=model["input"]["dimensions_mm"]["wall_height"]
    parts={}
    for part in model["walls"]:
        tag=part["id"]
        x,y,X,Y=part["rect_mm"]
        parts[tag]=("IfcWall","STANDARD",(x,y,0),(X-x,Y-y,height))
    for part in model["panels"]:
        tag=part["id"]
        x,y,X,Y=part["rect_mm"]
        kind="FLOOR" if tag.startswith("floor_") else "USERDEFINED"
        parts[tag]=("IfcSlab",kind,(x,y,part["bottom_mm"]),(X-x,Y-y,part["thickness_mm"]))
    voids={}
    for portal in model["portals"]:
        host=portal["host"]
        _,_,(x,y,_),(dx,dy,_)=parts[host]
        lo,hi=portal["station_mm"]
        z,h=portal["base_mm"],portal["height_mm"]
        if portal["axis"]=="x":
            anchor=(lo,y,z)
            size=(hi-lo,dy,h)
        else:
            anchor=(x,lo,z)
            size=(dx,hi-lo,h)
        voids[portal["id"]]=(host,anchor,size)
    for window in model.get("windows",()):
        host=window["host"]
        _,_,(x,y,_),(dx,dy,_)=parts[host]
        width,height,z=window["width_mm"],window["height_mm"],window["sill_mm"]
        lo=window["center_mm"]-width/2
        if window["axis"]=="x":
            anchor,size=(lo,y,z),(width,dy,height)
        else:
            anchor,size=(x,lo,z),(dx,width,height)
        voids[window["id"]]=(host,anchor,size)
    return parts,voids


def _courtyard_products(model,e,root,place,representation,storey):
    parts,voids=_courtyard_specs(model)
    products={}
    for tag,(kind,predefined,anchor,size) in parts.items():
        details={}
        if kind=="IfcSlab" and predefined=="USERDEFINED":
            details["ObjectType"]="Covered walkway canopy panel"
        product=root(kind,name=tag.replace("_"," ").title(),identity=tag,Tag=tag,PredefinedType=predefined,
                     ObjectPlacement=place(storey.ObjectPlacement,anchor),Representation=representation(*size),**details)
        products[tag]=product
        if kind=="IfcWall":
            prop=e("IfcPropertySingleValue",Name="IsExternal",NominalValue=e("IfcBoolean",tag.startswith("outside_")))
            pset=root("IfcPropertySet",name="Pset_WallCommon",identity=f"{tag}:Pset_WallCommon",HasProperties=[prop])
            root("IfcRelDefinesByProperties",name=f"{tag} wall properties",RelatedObjects=[product],
                 RelatingPropertyDefinition=pset)
    root("IfcRelContainedInSpatialStructure",name="Ground-floor elements",
         RelatedElements=list(products.values()),RelatingStructure=storey)
    for tag,(host,anchor,size) in voids.items():
        relative=tuple(a-b for a,b in zip(anchor,parts[host][2]))
        kind="Window void (no glazing or frame)" if tag.startswith("W") else "Door void"
        element=root("IfcOpeningElement",name=tag,Tag=tag,ObjectType=kind,PredefinedType="OPENING",
                     ObjectPlacement=place(products[host].ObjectPlacement,relative),Representation=representation(*size))
        root("IfcRelVoidsElement",name=tag+" void",RelatingBuildingElement=products[host],RelatedOpeningElement=element)


def _check_courtyard_readback(model,f):
    from ifcopenshell.util.placement import get_local_placement
    from ifcopenshell.util.unit import calculate_unit_scale
    from ifcopenshell.validate import json_logger, validate as check_schema

    if f.schema!="IFC4" or not math.isclose(calculate_unit_scale(f),.001,rel_tol=0,abs_tol=1e-12):
        raise InputError("IFC courtyard readback must retain IFC4 and millimetres.")
    check=json_logger()
    check_schema(f,check)
    if check.statements:
        raise InputError("IFC courtyard readback did not pass native IFC4 schema validation.")
    roots=[item.GlobalId for item in f.by_type("IfcRoot")]
    if any(not guid for guid in roots) or len(set(roots))!=len(roots):
        raise InputError("IFC courtyard readback contains missing or duplicate GlobalIds.")
    parts,voids=_courtyard_specs(model)
    actual=[*f.by_type("IfcWall"),*f.by_type("IfcSlab"),*f.by_type("IfcOpeningElement")]
    tags={item.Tag:item for item in actual}
    if len(actual)!=len(parts)+len(voids) or len(tags)!=len(actual) or set(tags)!=set(parts)|set(voids):
        raise InputError("IFC courtyard readback has the wrong native product count or layer scope.")
    allowed_ids={item.id() for item in actual}|{item.id() for item in
                                               [*f.by_type("IfcSite"),*f.by_type("IfcBuilding"),*f.by_type("IfcBuildingStorey")]}
    if {item.id() for item in f.by_type("IfcProduct")}!=allowed_ids or f.by_type("IfcRelFillsElement"):
        raise InputError("IFC courtyard readback contains unsupported products or fillings.")
    relationships=f.by_type("IfcRelVoidsElement")
    if len(relationships)!=len(voids) or any(
        rel.RelatedOpeningElement.Tag not in voids
        or voids[rel.RelatedOpeningElement.Tag][0]!=rel.RelatingBuildingElement.Tag
        for rel in relationships
    ) or len({rel.RelatedOpeningElement.Tag for rel in relationships})!=len(voids):
        raise InputError("IFC courtyard readback changed a native portal host.")
    containment=f.by_type("IfcRelContainedInSpatialStructure")
    if len(containment)!=1 or not containment[0].RelatingStructure.is_a("IfcBuildingStorey"):
        raise InputError("IFC courtyard readback lost its single storey containment.")
    elems=containment[0].RelatedElements
    if len(elems)!=len(parts) or {item.id() for item in elems}!={tags[tag].id() for tag in parts}:
        raise InputError("IFC courtyard readback changed the contained building elements.")
    specs={**parts,**{key:("IfcOpeningElement","OPENING",anchor,size)
                    for key,(_,anchor,size) in voids.items()}}
    for tag,(kind,predefined,anchor,size) in specs.items():
        item=tags[tag]
        matrix=get_local_placement(item.ObjectPlacement)
        body,=item.Representation.Representations
        extrusion,=body.Items
        profile=extrusion.SweptArea
        raw_size=(profile.XDim,profile.YDim,extrusion.Depth)
        offset=profile.Position.Location.Coordinates
        def same(left,right):
            return len(left)==len(right) and all(math.isclose(a,b,rel_tol=0,abs_tol=1e-6)
                                                 for a,b in zip(left,right))
        if (item.is_a()!=kind or item.PredefinedType!=predefined
                or (predefined=="USERDEFINED" and item.ObjectType!="Covered walkway canopy panel")
                or body.RepresentationType!="SweptSolid" or extrusion.is_a()!="IfcExtrudedAreaSolid"
                or profile.is_a()!="IfcRectangleProfileDef"
                or not same(matrix[:3,3],anchor) or not same(raw_size,size)
                or not same(matrix[:3,:3].flatten(),(1,0,0,0,1,0,0,0,1))
                or not same(offset,(size[0]/2,size[1]/2))
                or not same(extrusion.Position.Location.Coordinates,(0,0,0))
                or not same(extrusion.ExtrudedDirection.DirectionRatios,(0,0,1))):
            raise InputError(f"IFC courtyard readback changed the world placement or extrusion for {tag}.")


def write_ifc(model, path, *, project_id=None):
    """Write an IFC4 artifact for a supported canonical Archi revision."""
    build_ifc(model, project_id=project_id).write(str(path))
    if is_courtyard(model):
        try:
            _check_courtyard_readback(model,ifcopenshell.open(str(path)))
        except InputError:
            raise
        except (AttributeError, IndexError, TypeError, RuntimeError, ValueError) as exc:
            raise InputError("Could not verify the written IFC courtyard artifact.") from exc
