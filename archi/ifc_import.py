"""Optional, strict IFC4 intake of the supported Archi envelope."""
from __future__ import annotations
from collections import Counter
from itertools import product
import math
import re

from model import InputError

try:
    import ifcopenshell
    import numpy as np
except (ImportError, OSError):
    ifcopenshell = None
    np = None


class ImportRefused(InputError):
    pass


EPS = 1e-5  # millimetres, numerical tolerance only
DIR_EPS = 1e-9
MAX_FILE_BYTES = 8 * 1024**2
MAX_ENTITY_COUNT = 50_000
OPENING_MARK = re.compile(r"[DW][0-9]{1,4}", re.I)
PARTITION_MARK = re.compile(r"P[0-9]{1,4}", re.I)
PARTITION_DOOR_MARK = re.compile(r"D[0-9]{1,4}", re.I)
IDENTITY = np.eye(4) if np is not None else None
LENGTH_SI = {None: 1000.0, "MILLI": 1.0, "CENTI": 10.0}
LENGTH_CONVERSION = {"foot": 304.8, "feet": 304.8, "inch": 25.4, "inches": 25.4}


def ifc_intake_available():
    return ifcopenshell is not None and np is not None


def need(valid, message):
    if not valid:
        raise ImportRefused(message)


def one(values, message):
    values = list(values)
    need(len(values) == 1, message)
    return values[0]


def close(a, b):
    return bool(np.allclose(a, b, atol=EPS, rtol=0))


def vals(parts, dimensions):
    a = np.array(parts, dtype=float)
    need(a.shape == (dimensions,) and np.all(np.isfinite(a)), "A placement has the wrong dimension or non-finite coordinates.")
    return a


def direction(entity, dims, default):
    if entity is None:
        return np.array(default, dtype=float)
    a = vals(entity.DirectionRatios, dims)
    norm = float(np.linalg.norm(a))
    need(norm > DIR_EPS, "A placement direction has zero length.")
    return a / norm


def xyz(axis):
    need(axis is not None and axis.is_a("IfcAxis2Placement3D"), "Require a 3D local axis placement.")
    z = direction(axis.Axis, 3, (0,0,1))
    reference = direction(axis.RefDirection, 3, (1,0,0))
    # IFC's BuildAxes projects the reference into the other axis plane.
    x = reference - float(reference@z)*z
    norm = float(np.linalg.norm(x))
    need(norm > DIR_EPS, "Placement axis and reference direction are collinear.")
    x /= norm
    y = np.cross(z,x)
    m = IDENTITY.copy(); m[:3,:3] = np.column_stack((x,y,z))
    m[:3,3] = vals(axis.Location.Coordinates, 3)
    return m


def xy(axis):
    if axis is None:
        return IDENTITY.copy()
    need(axis.is_a("IfcAxis2Placement2D"), "Require rectangle position to be a 2D axis placement.")
    x=direction(axis.RefDirection, 2, (1,0))
    m=IDENTITY.copy(); m[:2,0]=x; m[:2,1]=(-x[1],x[0])
    m[:2,3]=vals(axis.Location.Coordinates,2)
    return m


def position(node):
    chain=[]; seen=set()
    while node is not None:
        need(node.is_a("IfcLocalPlacement"), "Only IfcLocalPlacement is supported.")
        need(node.id() not in seen and len(chain)<24, "Invalid, cyclic, or overly deep IFC placement chain.")
        seen.add(node.id()); chain.append(xyz(node.RelativePlacement)); node=node.PlacementRelTo
    total=IDENTITY.copy()
    for local in reversed(chain):
        total = total @ local
    return total


def cardinal(column):
    column=np.array(column,dtype=float)
    k=int(np.argmax(np.abs(column)))
    basis=np.zeros(3); basis[k]=math.copysign(1,column[k])
    need(np.allclose(column,basis,atol=DIR_EPS,rtol=0), "Final IFC solid axes must be world-cardinal; rotated or skewed geometry will not be approximated.")
    return k


def units_of(project):
    need(project.UnitsInContext is not None, "IFC project must declare length units.")
    unit=one((u for u in project.UnitsInContext.Units if getattr(u,"UnitType",None)=="LENGTHUNIT"),
             "IFC project must declare exactly one length unit.")
    def si(item):
        need(item.is_a()=="IfcSIUnit" and item.UnitType=="LENGTHUNIT" and item.Name=="METRE" and item.Prefix in LENGTH_SI,
             "Use millimetre, centimetre or metre SI units.")
        return LENGTH_SI[item.Prefix]
    if unit.is_a()=="IfcSIUnit":
        factor=si(unit)
        return factor,{1.0:"mm",10.0:"cm",1000.0:"m"}[factor]
    if unit.is_a()=="IfcConversionBasedUnit":
        name=unit.Name.lower()
        need(name in LENGTH_CONVERSION,"Only zero-offset IFC inch or foot units are supported.")
        dimensions=unit.Dimensions
        need(dimensions is not None and tuple(dimensions)==(1,0,0,0,0,0,0),
             "Conversion-based unit exponents must denote length.")
        conv=unit.ConversionFactor
        need(conv is not None and conv.ValueComponent is not None,
             "An inch/foot unit requires an explicit conversion factor.")
        factor=float(conv.ValueComponent.wrappedValue)*si(conv.UnitComponent)
        need(math.isfinite(factor) and close(factor,LENGTH_CONVERSION[name]),
             "IFC inch/foot unit name and conversion factor disagree.")
        return LENGTH_CONVERSION[name],name
    raise ImportRefused("Unsupported IFC length unit.")


def context_check(rep):
    ctx=rep.ContextOfItems
    if ctx.is_a("IfcGeometricRepresentationSubContext"):
        ctx=ctx.ParentContext
    need(ctx.is_a()=="IfcGeometricRepresentationContext" and ctx.CoordinateSpaceDimension==3,
         "A Body requires a 3D geometric context.")
    need(np.allclose(xyz(ctx.WorldCoordinateSystem),IDENTITY,atol=DIR_EPS,rtol=0),
         "Non-identity engineering context is unsupported; use explicit local product/storey placements.")


def rectangular_body(obj, factor):
    need(obj.ObjectPlacement is not None, f"{obj.is_a()} requires an explicit local placement.")
    need(obj.Representation is not None and obj.Representation.is_a("IfcProductDefinitionShape"),
         f"{obj.is_a()} requires one explicit rectangular Body.")
    rep=one(obj.Representation.Representations, "Only one geometric Body representation is supported per product.")
    need(rep.is_a("IfcShapeRepresentation") and rep.RepresentationIdentifier=="Body" and rep.RepresentationType=="SweptSolid",
         "Only Body/SweptSolid geometry can be interpreted without conversion or guessing.")
    context_check(rep)
    solid=one(rep.Items, "Each Body must contain one rectangular extrusion.")
    need(solid.is_a()=="IfcExtrudedAreaSolid", "Boolean, mapped, mesh, tapered, clipped and other sweep geometries are unsupported.")
    profile=solid.SweptArea
    need(profile.is_a()=="IfcRectangleProfileDef" and profile.ProfileType=="AREA", "Unsupported IFC profile; use a solid rectangle without fillets.")
    # IfcSolidModel.Position is optional in IFC4 (nil means identity).
    sweep_pos=xyz(solid.Position) if solid.Position is not None else IDENTITY
    frame=position(obj.ObjectPlacement) @ sweep_pos
    profile_frame=frame @ xy(profile.Position)
    extrusion=frame[:3,:3] @ direction(solid.ExtrudedDirection,3,(0,0,1))
    dims=[float(profile.XDim),float(profile.YDim),float(solid.Depth)]
    need(all(math.isfinite(n) and EPS<n*factor<=1e6 for n in dims), "Extrusion length, width and depth must be positive and within the local envelope limit.")
    ux,uy=profile_frame[:3,0],profile_frame[:3,1]
    a,b,c=cardinal(ux),cardinal(uy),cardinal(extrusion)
    need({a,b,c}=={0,1,2} and c==2, "Only horizontal rectangular profiles extruded parallel to world Z are supported.")
    p0=profile_frame[:3,3]
    corners=np.stack([p0+dx*ux+dy*uy+dz*extrusion for dx,dy,dz in product((-dims[0]/2,dims[0]/2),(-dims[1]/2,dims[1]/2),(0,dims[2]))])*factor
    need(np.all(np.isfinite(corners)) and np.max(np.abs(corners))<1e11,
         "World coordinates exceed the IFC intake profile's safe precision range.")
    return np.concatenate((corners.min(axis=0),corners.max(axis=0)))


def local_bounds(world, origin):
    return np.array([value-origin[i%3] for i,value in enumerate(world)])



def tagged_mark(item,pattern,label):
    tag=item.Tag.strip() if isinstance(item.Tag,str) else ""
    name=item.Name.strip() if isinstance(item.Name,str) else ""
    other=PARTITION_MARK if pattern is PARTITION_MARK else OPENING_MARK
    need(pattern.fullmatch(tag) and (not other.fullmatch(name) or name.upper()==tag.upper()),
         f"{label} requires an explicit, unambiguous source Tag.")
    return tag.upper()


def opening_mark(item):
    return one({v.strip().upper() for v in (item.Name,item.Tag)
                if v and OPENING_MARK.fullmatch(v.strip())},
               "Opening names/tags must provide one unambiguous mark of the form D01 or W01.")


def partition_semantics(wall,f):
    """Require declared occurrence properties; do not guess architectural role."""
    need(wall.is_a()=="IfcWall" and wall.PredefinedType=="PARTITIONING",
         "Each interior partition must be an explicitly PARTITIONING IfcWall.")
    known={"IsExternal","LoadBearing"}
    def properties(sets,required):
        found={}
        for pset in sets:
            if not pset.is_a("IfcPropertySet") or pset.Name!="Pset_WallCommon":
                continue
            for prop in pset.HasProperties:
                if prop.Name not in known:
                    continue
                need(prop.Name not in found and prop.is_a()=="IfcPropertySingleValue"
                     and prop.Unit is None and prop.NominalValue is not None
                     and prop.NominalValue.is_a()=="IfcBoolean" and prop.NominalValue.wrappedValue is False,
                     "Partition must explicitly be nonexternal and non-load-bearing in Pset_WallCommon.")
                found[prop.Name]=True
        if required:
            need(set(found)==known,
                 "Partition must explicitly declare IsExternal=false and LoadBearing=false in Pset_WallCommon.")
    direct=[rel.RelatingPropertyDefinition for rel in f.by_type("IfcRelDefinesByProperties")
            if any(obj.id()==wall.id() for obj in rel.RelatedObjects)]
    need(all(hasattr(pset,"is_a") and pset.is_a("IfcPropertySetDefinition") for pset in direct),
         "Partition properties must be direct typed definitions, not grouped property aliases.")
    common=[pset for pset in direct if pset.is_a("IfcPropertySet") and pset.Name=="Pset_WallCommon"]
    need(len(common)==1,"Partition requires one directly assigned Pset_WallCommon.")
    properties(common,True)
    types=[rel.RelatingType for rel in f.by_type("IfcRelDefinesByType")
           if any(obj.id()==wall.id() for obj in rel.RelatedObjects)]
    need(len(types)<=1 and all(item.is_a()=="IfcWallType" and item.PredefinedType=="PARTITIONING" for item in types),
         "A declared partition type must be one unambiguous PARTITIONING IfcWallType.")
    properties([pset for item in types for pset in (item.HasPropertySets or ())],False)
    need(not any(wall.id() in (rel.RelatingElement.id(),rel.RelatedElement.id())
                 for rel in f.by_type("IfcRelConnectsElements")),
         "Joined or connected IFC interior partitions are outside this freestanding profile.")


def partition_graph(wall,item,wall_box,opening_box,t,length,depth,height):
    mark=tagged_mark(wall,PARTITION_MARK,"Partition")
    door=tagged_mark(item,PARTITION_DOOR_MARK,"Partition doorway")
    x0,y0,z0,x1,y1,z1=wall_box
    need(t+EPS<x0<x1<length-t-EPS and t+EPS<y0<y1<depth-t-EPS
         and close(z0,0) and EPS<z1<=height+EPS,
         "The partition must be freestanding, floor-based, clear of all exterior walls, and not above them.")
    cut_low,cut_high=opening_box[:3],opening_box[3:]
    need(close(cut_low[2],0) and EPS<cut_high[2]<z1-EPS,
         "The partition doorway must start at finished floor and leave a solid lintel.")
    start,stop=wall_box[:3],wall_box[3:]
    axes=[]
    for axis in (0,1):
        across=1-axis
        if (close(cut_low[across],start[across]) and close(cut_high[across],stop[across])
                and start[axis]+EPS<cut_low[axis]<cut_high[axis]<stop[axis]-EPS
                and cut_high[axis]-cut_low[axis]>EPS):
            axes.append(axis)
    axis=one(axes,"The partition doorway must prove one edit axis: exact full thickness and solid jambs on both sides.")
    across=1-axis
    return dict(id=mark,axis="xy"[axis],start=float(start[axis]),end=float(stop[axis]),
                centerline=float((start[across]+stop[across])/2),
                thickness=float(stop[across]-start[across]),height=float(height if close(z1,height) else z1),
                doorway=dict(id=door,center=float((cut_low[axis]+cut_high[axis])/2),
                             width=float(cut_high[axis]-cut_low[axis]),height=float(cut_high[2])))


def graph_from_ifc(f):
    need(f.schema=="IFC4", "Only IFC4 STEP is supported (not IFC2X3 or IFC4X3).")
    need("Archi IFC4 semantic courtyard" not in f.header.file_description.description,
         "Courtyard IFC is export only; Archi IFC import accepts the supported rectangular shell profile.")
    need(not any(f.by_type("IfcCoordinateOperation")), "IFC coordinate-reference/map transforms are unsupported.")
    ids=[obj.GlobalId for obj in f.by_type("IfcRoot")]
    need(all(isinstance(x,str) and re.fullmatch(r"[0-3][A-Za-z0-9_$]{21}",x) for x in ids)
         and len(ids)==len(set(ids)), "IFC GlobalIds are missing, malformed or duplicated.")
    project=one(f.by_type("IfcProject"),"Require one IFC project.")
    site=one(f.by_type("IfcSite"),"Require one IFC site.")
    building=one(f.by_type("IfcBuilding"),"Require one IFC building.")
    storey=one(f.by_type("IfcBuildingStorey"),"Require one IFC building storey.")
    factor,unit_name=units_of(project)
    expected_edges=Counter([(project.id(),site.id()),(site.id(),building.id()),(building.id(),storey.id())])
    edges=Counter((r.RelatingObject.id(),ch.id()) for r in f.by_type("IfcRelAggregates") for ch in r.RelatedObjects)
    need(edges==expected_edges,"IFC spatial structure must be one Project → Site → Building → Storey.")
    all_walls=list(f.by_type("IfcWall"))
    shell=[w for w in all_walls if w.PredefinedType in (None,"NOTDEFINED","STANDARD")]
    partitions=[w for w in all_walls if w.PredefinedType=="PARTITIONING"]
    need(len(shell)==4 and len(partitions)<=2 and len(shell)+len(partitions)==len(all_walls)
         and all(w.is_a() in ("IfcWall","IfcWallStandardCase") for w in shell),
         "Require exactly four supported IfcWall products and at most two explicit freestanding partitions.")
    for partition in partitions:
        partition_semantics(partition,f)
    slab=one(f.by_type("IfcSlab"),"Require exactly one IfcSlab.")
    need(slab.is_a()=="IfcSlab" and slab.PredefinedType in (None,"NOTDEFINED","FLOOR"), "Only a single floor slab is supported.")
    openings=list(f.by_type("IfcOpeningElement"))
    need(len(openings)<=60+len(partitions) and all(o.is_a()=="IfcOpeningElement" and o.PredefinedType in (None,"NOTDEFINED","OPENING") for o in openings),
         "Too many IFC openings or unsupported opening subtype (e.g. recess).")
    supported={o.id() for o in (site,building,storey,slab,*all_walls,*openings)}
    need({o.id() for o in f.by_type("IfcProduct")}==supported,
         "Unsupported IFC products present (such as interiors, stairs, roofs, MEP, door/window fills, or unmodelled spaces).")
    need(not f.by_type("IfcRelFillsElement"),"Filled IFC door/window products cannot be silently dropped.")
    need(not f.by_type("IfcRelNests"),"Nested IFC products cannot be silently flattened.")
    containment=Counter((r.RelatingStructure.id(),o.id()) for r in f.by_type("IfcRelContainedInSpatialStructure") for o in r.RelatedElements)
    need(containment==Counter((storey.id(),v.id()) for v in (*all_walls,slab)),
         "The sole storey must directly contain each wall and slab exactly once.")
    need(storey.ObjectPlacement is not None,"The sole storey requires an explicit local placement.")
    # Require official storey + slab top consistency, not just convenient min-Z geometry.
    site_world=position(site.ObjectPlacement) if site.ObjectPlacement is not None else IDENTITY
    building_world=position(building.ObjectPlacement) if building.ObjectPlacement is not None else site_world
    storey_world=position(storey.ObjectPlacement)
    slab_bbox=rectangular_body(slab,factor)
    ffl=float(slab_bbox[5])
    need(close(storey_world[2,3]*factor,ffl), "The slab top does not match the sole storey's finished floor.")
    if storey.Elevation is not None:
        expected=(storey_world[2,3]-building_world[2,3])*factor
        need(close(float(storey.Elevation)*factor,expected), "The storey's declared elevation conflicts with its placement.")
    origin=np.array([slab_bbox[0],slab_bbox[1],ffl])
    length,depth,thickness_z=slab_bbox[3:]-slab_bbox[:3]
    wall_boxes={wall.id():local_bounds(rectangular_body(wall,factor),origin) for wall in shell}
    south=one((bbox for bbox in wall_boxes.values() if close(bbox[0],0) and close(bbox[1],0) and close(bbox[3],length)),
              "Wall footprints are not the canonical single rectangular shell (south wall missing or ambiguous).")
    t,h=south[4],south[5]
    need(EPS<t and 2*t<min(length,depth) and EPS<h and EPS<thickness_z,
         "Invalid shell thickness, height or slab dimensions.")
    target={
        "south":[0,0,0,length,t,h],
        "north":[0,depth-t,0,length,depth,h],
        "west":[0,t,0,t,depth-t,h],
        "east":[length-t,t,0,length,depth-t,h],
    }
    host_by_source={}
    for oid,box in wall_boxes.items():
        side=one((k for k,test in target.items() if close(box,test)),
                 "Wall geometry has a gap, overlap, height, thickness, or corner partition outside the supported shell.")
        host_by_source[oid]=side
    need(len(set(host_by_source.values()))==4, "Walls overlap or a cardinal side is missing.")
    voids=list(f.by_type("IfcRelVoidsElement"))
    by_opening={r.RelatedOpeningElement.id():r.RelatingBuildingElement.id() for r in voids}
    permitted_hosts=set(host_by_source)|{p.id() for p in partitions}
    need(len(voids)==len(by_opening)==len(openings) and by_opening.keys()=={o.id() for o in openings}
         and set(by_opening.values())<=permitted_hosts,
         "Every opening requires exactly one typed wall-to-opening IfcRelVoidsElement.")
    partition_records=[]; partition_gids={}; partition_door_gids={}
    marks=set()
    for partition in partitions:
        door=one((item for item in openings if by_opening[item.id()]==partition.id()),
                 "Each freestanding partition must host exactly one rectangular doorway void.")
        record=partition_graph(partition,door,local_bounds(rectangular_body(partition,factor),origin),
                               local_bounds(rectangular_body(door,factor),origin),t,length,depth,h)
        mark,door_mark=record["id"],record["doorway"]["id"]
        need(mark not in partition_gids,"Each partition must have a distinct mark.")
        need(door_mark not in marks,"Duplicate IFC opening mark.")
        marks.add(door_mark)
        partition_gids[mark]=partition.GlobalId
        partition_door_gids[door_mark]=door.GlobalId
        partition_records.append(record)
    result_openings=[]; opening_gids={}
    shell_openings=[item for item in openings if by_opening[item.id()] in host_by_source]
    need(len(shell_openings)<=60,"Too many exterior IFC openings.")
    for item in shell_openings:
        mark=opening_mark(item)
        need(mark not in marks,"Duplicate IFC opening mark.")
        marks.add(mark); opening_gids[mark]=item.GlobalId
        side=host_by_source[by_opening[item.id()]]
        x0,y0,z0,x1,y1,z1=local_bounds(rectangular_body(item,factor),origin)
        if side in ("south","north"):
            lo,hi,total=x0,x1,length;in0,in1=y0,y1
            expected0,expected1=target[side][1],target[side][4]
        else:
            lo,hi,total=y0,y1,depth;in0,in1=x0,x1
            expected0,expected1=target[side][0],target[side][3]
        pad=max(2,min(10,t/10))
        need(expected0-pad-EPS<=in0<=expected0+EPS and expected1-EPS<=in1<=expected1+pad+EPS,
             f"{mark} body does not cut cleanly across the thickness of its declared wall.")
        need(t<lo-EPS and hi<total-t-EPS and hi-lo>EPS and z0>=-EPS and z1-z0>EPS and z1<h-EPS,
             f"{mark} extends into the floor, wall top, corner, or outside its host.")
        z0=0 if close(z0,0) else z0
        opening=dict(id=mark,wall=side,width=float(hi-lo),height=float(z1-z0),base=float(z0),center=float((lo+hi)/2))
        for prior in result_openings:
            if prior["wall"]!=side: continue
            prior_lo,prior_hi = prior["center"]-prior["width"]/2,prior["center"]+prior["width"]/2
            prior_z0,prior_z1 = prior["base"],prior["base"]+prior["height"]
            need(hi<prior_lo-EPS or prior_hi<lo-EPS or z1<prior_z0-EPS or prior_z1<z0-EPS,
                 "Overlapping or touching IFC voids are unsupported.")
        result_openings.append(opening)
    world=float(length),float(depth),float(t),float(h),float(thickness_z)
    model={**dict(zip(("length","depth","thickness","height","slab"),world)),
           "openings":sorted(result_openings,key=lambda p:p["id"])}
    provenance={
        "schema":f.schema,"source_length_unit":unit_name,"mm_per_source_unit":factor,
        "source_wcs_southwest_ffl_mm":[float(v) for v in origin],
        "wall_global_ids":{host_by_source[w.id()]:w.GlobalId for w in shell},
        "opening_global_ids":opening_gids
    }
    if partition_records:
        from partition import validate_partitions
        model["partitions"]=sorted(partition_records,key=lambda part:part["id"])
        # Validate the complete topology, not each wall in isolation. Pairwise
        # boundary contact and door IDs shared with the shell are never flattened.
        validate_partitions(model)
        provenance["partition_global_ids"]=partition_gids
        provenance["partition_opening_global_ids"]=partition_door_gids
    return {"model":model,"provenance":provenance}


def read_ifc(data):
    return _read_step(data,graph_from_ifc)


def _read_step(data, consume):
    need(ifc_intake_available(), "IFC import is unavailable because the optional IfcOpenShell backend is not available.")
    need(isinstance(data,bytes) and 0<len(data)<=MAX_FILE_BYTES and b"\x00" not in data,
         "Use plain IFC4 STEP, at most 8 MiB (no ZIP or binary).")
    try:
        value=data.decode("utf-8-sig")
    except UnicodeError:
        raise ImportRefused("Expected a Unicode/STEP-escaped IFC text file.") from None
    need(value.lstrip().startswith("ISO-10303-21;") and value.rstrip().endswith("END-ISO-10303-21;"),
         "Not a complete IFC STEP text file.")
    try:
        f=ifcopenshell.file.from_string(value)
        need(sum(1 for _ in f)<=MAX_ENTITY_COUNT,"Too many IFC entities.")
        return consume(f)
    except InputError:
        raise
    except (AttributeError, TypeError, RuntimeError, ValueError, IndexError, OverflowError):
        raise ImportRefused("Unable to read this IFC4 or a required entity or relationship is invalid.") from None
