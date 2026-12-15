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


ROOM_ROOF_SUPPORTED = True
INTERIOR_SCREEN_SUPPORTED = True
ROOM_LINK_SUPPORTED = True
OFFSET_COURT_SUPPORTED = True


def ifc_available():
    return ifcopenshell is not None


def build_ifc(model, *, project_id=None):
    """Author geometric SweptSolid products and semantic voids; no meshes or fake fills."""
    if not ifc_available():
        raise InputError("IFC export requires the optional IfcOpenShell package.")
    validate(model)
    courtyard=is_courtyard(model)
    f,e,root,place,representation,storey,body=_scene(project_id,courtyard)
    if courtyard:
        _courtyard_products(model,e,root,place,representation,storey,body)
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
    authored_tee=any(part.get("topology")=="branch" for part in model.get("partitions",[]))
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
        type_name="Authored interior divider" if authored_tee else "Freestanding interior partition"
        wall_type=root("IfcWallType",name=type_name,PredefinedType="PARTITIONING")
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
            "IfcOpeningElement", name=label, Tag=label, PredefinedType="OPENING",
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
    screen=model.get("interior_screen")
    if screen:
        from courtyard_interior import LAYER as screen_layer, screen_rect
        x,y,X,Y=screen_rect(screen)
        parts[screen_layer]=("IfcWall","STANDARD",(x,y,0),(X-x,Y-y,screen["height_mm"]))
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
    if screen and (door:=screen.get("passage")):
        _,_,(x,y,_),(dx,dy,_)=parts[screen_layer]
        width,height=door["width_mm"],door["height_mm"]
        lo=door["station_mm"]-width/2
        anchor,size=((lo,y,0),(width,dy,height)) if screen["axis"]=="x" else ((x,lo,0),(dx,width,height))
        voids[door["id"]]=(screen_layer,anchor,size)
    return parts,voids


_FRAME_LABEL="Timber-grid frame only; six open panes, no glazing"
_GLAZED_FRAME_LABEL="Timber-grid frame body; separate inset glazing sheets"
_GLAZING_LABEL="Inset glazing assembly; six separate sheets, no seals or performance rating"
_GLAZING_MATERIAL="Glazing (concept)"


def _courtyard_frame_specs(model):
    if not model.get("window_assemblies"):
        return {}
    from courtyard_frame import validated_frames
    result={}
    for record,_,geometry,info in validated_frames(model):
        u,n,z,w,d,h,panes=geometry
        horizontal=info["plane_axis"]=="y"
        origin=(u,n+d,z) if horizontal else (n,u,z)
        along,normal=((1,0,0),(0,-1,0)) if horizontal else ((0,1,0),(1,0,0))
        p,q=info["pane_width_mm"],info["pane_height_mm"]
        outer=((0,0),(w,0),(w,h),(0,h))
        inner=tuple(((a-u,b-z),(a-u,b-z+q),(a-u+p,b-z+q),(a-u+p,b-z)) for a,b in panes)
        opening=record["opening"]
        result["assembly_"+opening.lower()]=(opening,origin,along,normal,outer,inner,d)
    return result


def _courtyard_products(model,e,root,place,representation,storey,body):
    parts,voids=_courtyard_specs(model)
    glazing=model.get("glazing",[])
    glazed_mark=glazing[0]["opening"] if glazing else None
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
            props=[prop]
            if model.get("interior_screen") and tag=="partition_p01":
                props.append(e("IfcPropertySingleValue",Name="LoadBearing",NominalValue=e("IfcBoolean",False)))
            pset=root("IfcPropertySet",name="Pset_WallCommon",identity=f"{tag}:Pset_WallCommon",HasProperties=props)
            root("IfcRelDefinesByProperties",name=f"{tag} wall properties",RelatedObjects=[product],
                 RelatingPropertyDefinition=pset)
    from courtyard_roof_ifc import ROOF_TAG, wing_specs, write_roof
    if roof_wings:=wing_specs(model):
        products[ROOF_TAG]=write_roof(roof_wings,e,root,place,storey,body)
    frames=_courtyard_frame_specs(model)
    # Preserve the original entity order (and STEP bytes) for unframed revisions.
    if not frames:
        root("IfcRelContainedInSpatialStructure",name="Ground-floor elements",
             RelatedElements=list(products.values()),RelatingStructure=storey)
    openings={}
    for tag,(host,anchor,size) in voids.items():
        relative=tuple(a-b for a,b in zip(anchor,parts[host][2]))
        framed=any(spec[0]==tag for spec in frames.values())
        kind=("Window void with separate timber grid and glazing sheets" if tag==glazed_mark else
              ("Window void (frame only, no glazing)" if framed else "Window void (no glazing or frame)")) if tag.startswith("W") else "Unfilled screen passage" if tag=="D01" else "Door void"
        if tag=="portal_room_link":
            kind="Unfilled room-to-room passage"
        element=root("IfcOpeningElement",name=tag,Tag=tag,ObjectType=kind,PredefinedType="OPENING",
                     ObjectPlacement=place(products[host].ObjectPlacement,relative),Representation=representation(*size))
        root("IfcRelVoidsElement",name=tag+" void",RelatingBuildingElement=products[host],RelatedOpeningElement=element)
        openings[tag]=element
    for mark,(opening,origin,along,normal,outer,inner,depth) in frames.items():
        def point(coords):
            return e("IfcCartesianPoint",Coordinates=tuple(map(float,coords)))
        def direction(values):
            return e("IfcDirection",DirectionRatios=tuple(map(float,values)))
        def wire(points):
            return e("IfcPolyline",Points=[point(p) for p in (*points,points[0])])
        local=tuple(a-b for a,b in zip(origin,voids[opening][1]))
        axes=e("IfcAxis2Placement3D",Location=point(local),Axis=direction(normal),RefDirection=direction(along))
        placement=e("IfcLocalPlacement",PlacementRelTo=openings[opening].ObjectPlacement,RelativePlacement=axes)
        profile=e("IfcArbitraryProfileDefWithVoids",ProfileType="AREA",
                  OuterCurve=wire(outer),InnerCurves=[wire(loop) for loop in inner])
        solid=e("IfcExtrudedAreaSolid",SweptArea=profile,
                Position=e("IfcAxis2Placement3D",Location=point((0,0,0))),
                ExtrudedDirection=direction((0,0,1)),Depth=float(depth))
        shape=e("IfcShapeRepresentation",ContextOfItems=body,RepresentationIdentifier="Body",
                RepresentationType="SweptSolid",Items=[solid])
        label=_GLAZED_FRAME_LABEL if opening==glazed_mark else _FRAME_LABEL
        frame=root("IfcBuildingElementProxy",name=mark,Tag=mark,PredefinedType="USERDEFINED",
                   ObjectType=label,Description=label,ObjectPlacement=placement,
                   Representation=e("IfcProductDefinitionShape",Representations=[shape]))
        products[mark]=frame
        root("IfcRelFillsElement",name=f"{mark} partly fills {opening}",
             RelatingOpeningElement=openings[opening],RelatedBuildingElement=frame)
    if glazing:
        from courtyard_glazing import pane_specs,scope_id
        scope=scope_id(glazed_mark)
        glazing_assembly=root("IfcElementAssembly",name=scope,Tag=scope,PredefinedType="USERDEFINED",
                              AssemblyPlace="NOTDEFINED",ObjectType=_GLAZING_LABEL,Description=_GLAZING_LABEL,
                              ObjectPlacement=place(openings[glazed_mark].ObjectPlacement))
        panes=[]
        opening_anchor=voids[glazed_mark][1]
        for pane,(anchor,size) in pane_specs(model).items():
            relative=tuple(a-b for a,b in zip(anchor,opening_anchor))
            panes.append(root("IfcPlate",name=pane,Tag=pane,PredefinedType="SHEET",
                              ObjectPlacement=place(glazing_assembly.ObjectPlacement,relative),
                              Representation=representation(*size)))
        root("IfcRelAggregates",name=scope+" contains six plates",RelatingObject=glazing_assembly,RelatedObjects=panes)
        root("IfcRelFillsElement",name=f"{scope} partly fills {glazed_mark}",
             RelatingOpeningElement=openings[glazed_mark],RelatedBuildingElement=glazing_assembly)
        material=e("IfcMaterial",Name=_GLAZING_MATERIAL)
        root("IfcRelAssociatesMaterial",name=scope+" material",RelatedObjects=panes,RelatingMaterial=material)
        products[scope]=glazing_assembly
    if frames:
        root("IfcRelContainedInSpatialStructure",name="Ground-floor elements",
             RelatedElements=list(products.values()),RelatingStructure=storey)


def _check_courtyard_readback(model,f,*,verified_spaces=()):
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
    frames=_courtyard_frame_specs(model)
    from courtyard_glazing import pane_specs,scope_id
    glazing=model.get("glazing",[])
    glazed_mark=glazing[0]["opening"] if glazing else None
    scope=scope_id(glazed_mark) if glazed_mark else None
    glass=pane_specs(model)
    scope_tags={scope} if scope else set()
    from courtyard_roof_ifc import ROOF_TAG, wing_specs, verify_roof
    wings=wing_specs(model)
    roof_tag={ROOF_TAG} if wings else set()
    actual=[*f.by_type("IfcWall"),*f.by_type("IfcSlab"),*f.by_type("IfcOpeningElement"),
            *f.by_type("IfcBuildingElementProxy"),*f.by_type("IfcPlate"),*f.by_type("IfcElementAssembly"),*f.by_type("IfcRoof")]
    tags={item.Tag:item for item in actual}
    if model.get("room_link"):
        passage=tags.get("portal_room_link")
        if passage is None or passage.ObjectType!="Unfilled room-to-room passage" or passage.HasFillings:
            raise InputError("IFC courtyard readback lost the unfilled room-to-room passage.")
    wanted=set(parts)|set(voids)|set(frames)|set(glass)|scope_tags|set(wings)|roof_tag
    if len(actual)!=len(wanted) or len(tags)!=len(actual) or set(tags)!=wanted:
        raise InputError("IFC courtyard readback has the wrong native product count or layer scope.")
    allowed_ids={item.id() for item in actual}|{item.id() for item in
                                               [*f.by_type("IfcSite"),*f.by_type("IfcBuilding"),*f.by_type("IfcBuildingStorey")]}
    allowed_ids.update(item.id() for item in verified_spaces)
    if {item.id() for item in f.by_type("IfcProduct")}!=allowed_ids:
        raise InputError("IFC courtyard readback contains unsupported products.")
    fills=f.by_type("IfcRelFillsElement")
    expected_fills={(spec[0],mark) for mark,spec in frames.items()}
    if scope:
        expected_fills.add((glazed_mark,scope))
    if len(fills)!=len(expected_fills) or {(r.RelatingOpeningElement.Tag,r.RelatedBuildingElement.Tag) for r in fills}!=expected_fills:
        raise InputError("IFC courtyard readback changed the exact partial fill relationships.")
    if scope:
        assembly=tags[scope]
        if (assembly.is_a()!="IfcElementAssembly" or assembly.PredefinedType!="USERDEFINED"
                or assembly.ObjectType!=_GLAZING_LABEL or assembly.Description!=_GLAZING_LABEL
                or assembly.Representation is not None
                or assembly.ObjectPlacement.PlacementRelTo.id()!=tags[glazed_mark].ObjectPlacement.id()):
            raise InputError("IFC courtyard readback changed the scoped glazing assembly.")
        groups=assembly.IsDecomposedBy
        links=f.by_type("IfcRelAssociatesMaterial")
        if (len(groups)!=1 or len(groups[0].RelatedObjects)!=6
                or {p.Tag for p in groups[0].RelatedObjects}!=set(glass)
                or len(links)!=1 or links[0].RelatingMaterial.Name!=_GLAZING_MATERIAL
                or len(links[0].RelatedObjects)!=6 or {p.Tag for p in links[0].RelatedObjects}!=set(glass)):
            raise InputError("IFC courtyard readback lost an individual material-tagged glazing panel.")
    relationships=f.by_type("IfcRelVoidsElement")
    if len(relationships)!=len(voids) or any(
        rel.RelatedOpeningElement.Tag not in voids
        or voids[rel.RelatedOpeningElement.Tag][0]!=rel.RelatingBuildingElement.Tag
        for rel in relationships
    ) or len({rel.RelatedOpeningElement.Tag for rel in relationships})!=len(voids):
        raise InputError("IFC courtyard readback changed a native portal host.")
    if screen:=model.get("interior_screen"):
        from ifcopenshell.util.element import get_psets
        screen_tag="partition_p01"
        props=get_psets(tags[screen_tag]).get("Pset_WallCommon",{})
        if props.get("IsExternal") is not False or props.get("LoadBearing") is not False:
            raise InputError("IFC courtyard readback lost the interior non-load-bearing screen classification.")
        if (door:=screen.get("passage")) and (tags[door["id"]].ObjectType!="Unfilled screen passage"
                                              or tags[door["id"]].HasFillings):
            raise InputError("IFC courtyard readback changed the unfilled screen opening.")
    containment=f.by_type("IfcRelContainedInSpatialStructure")
    if len(containment)!=1 or not containment[0].RelatingStructure.is_a("IfcBuildingStorey"):
        raise InputError("IFC courtyard readback lost its single storey containment.")
    elems=containment[0].RelatedElements
    built=set(parts)|set(frames)|scope_tags|roof_tag
    if len(elems)!=len(built) or {item.id() for item in elems}!={tags[tag].id() for tag in built}:
        raise InputError("IFC courtyard readback changed the contained building elements.")
    specs={**parts,**{key:("IfcOpeningElement","OPENING",anchor,size)
                    for key,(_,anchor,size) in voids.items()},
           **{key:("IfcPlate","SHEET",anchor,size) for key,(anchor,size) in glass.items()}}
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
                or (kind=="IfcPlate" and item.ObjectPlacement.PlacementRelTo.id()!=tags[scope].ObjectPlacement.id())
                or (predefined=="USERDEFINED" and item.ObjectType!="Covered walkway canopy panel")
                or body.RepresentationType!="SweptSolid" or extrusion.is_a()!="IfcExtrudedAreaSolid"
                or profile.is_a()!="IfcRectangleProfileDef"
                or not same(matrix[:3,3],anchor) or not same(raw_size,size)
                or not same(matrix[:3,:3].flatten(),(1,0,0,0,1,0,0,0,1))
                or not same(offset,(size[0]/2,size[1]/2))
                or not same(extrusion.Position.Location.Coordinates,(0,0,0))
                or not same(extrusion.ExtrudedDirection.DirectionRatios,(0,0,1))):
            raise InputError(f"IFC courtyard readback changed the world placement or extrusion for {tag}.")

    def equal(values,expected):
        return len(values)==len(expected) and all(math.isclose(a,b,rel_tol=0,abs_tol=1e-6)
                                                   for a,b in zip(values,expected))
    def same_wire(curve,points):
        expected=(*points,points[0])
        return curve.is_a()=="IfcPolyline" and len(curve.Points)==len(expected) and all(
            equal(p.Coordinates,q) for p,q in zip(curve.Points,expected))
    if wings:
        verify_roof(tags,wings,containment[0].RelatingStructure,equal,same_wire)
    for mark,(opening,origin,along,normal,outer,inner,depth) in frames.items():
        frame=tags[mark]
        body,=frame.Representation.Representations
        solid,=body.Items
        profile=solid.SweptArea
        transform=get_local_placement(frame.ObjectPlacement)
        label=_GLAZED_FRAME_LABEL if opening==glazed_mark else _FRAME_LABEL
        if (frame.is_a()!="IfcBuildingElementProxy" or frame.PredefinedType!="USERDEFINED"
                or frame.ObjectType!=label or frame.Description!=label
                or frame.ObjectPlacement.PlacementRelTo.id()!=tags[opening].ObjectPlacement.id()
                or body.RepresentationType!="SweptSolid" or solid.is_a()!="IfcExtrudedAreaSolid"
                or profile.is_a()!="IfcArbitraryProfileDefWithVoids"
                or len(profile.InnerCurves)!=6 or len(inner)!=6
                or not equal(transform[:3,3],origin) or not equal(transform[:3,0],along)
                or not equal(transform[:3,1],(0,0,1)) or not equal(transform[:3,2],normal)
                or not equal(solid.Position.Location.Coordinates,(0,0,0))
                or not equal(solid.ExtrudedDirection.DirectionRatios,(0,0,1))
                or not math.isclose(solid.Depth,depth,rel_tol=0,abs_tol=1e-6)
                or not same_wire(profile.OuterCurve,outer)
                or not all(same_wire(curve,loop) for curve,loop in zip(profile.InnerCurves,inner))):
            raise InputError(f"IFC courtyard readback lost the six open frame panes for {mark}.")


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


def _scene(project_id,courtyard):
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

    return f,e,root,place,representation,storey,body
