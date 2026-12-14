"""IFC4 export only for the measured two-level locked shell; no inferred semantics."""
import re
from uuid import NAMESPACE_URL,uuid5

from intake import InputError
from measured_two_level_geometry import validate

try:
    import ifcopenshell as ifc
    import ifcopenshell.guid
    from ifcopenshell.util.placement import get_local_placement
    from ifcopenshell.util.unit import calculate_unit_scale
    from ifcopenshell.validate import json_logger,validate as ifc_validate
except ImportError:
    ifc=None

def available():
    return ifc is not None

def _specs(document):
    L,D,T,levels=validate(document)
    for row in levels:
        S,H=row["slab_mm"],row["wall_height_mm"]
        yield row["id"],row["ffl_mm"],{
            "slab":("IfcSlab","FLOOR",(0,0,-S),(L,D,S)),
            "south":("IfcWall","STANDARD",(0,0,0),(L,T,H)),
            "north":("IfcWall","STANDARD",(0,D-T,0),(L,T,H)),
            "west":("IfcWall","STANDARD",(0,T,0),(T,D-2*T,H)),
            "east":("IfcWall","STANDARD",(L-T,T,0),(T,D-2*T,H)),
        }

def export_ifc(document, *, project_id):
    if not available():
        raise InputError("Measured two-level IFC4 export requires IfcOpenShell.")
    if not isinstance(project_id,str) or not re.fullmatch(r"[0-9a-f]{32}",project_id):
        raise InputError("A persisted two-level project identity is required.")
    try: specs=list(_specs(document))
    except ValueError as exc: raise InputError(str(exc)) from None
    f=ifc.file(schema="IFC4")
    f.header.file_description.description=("Archi registered measured two-level shell; IFC export only",)
    f.header.file_name.originating_system="Archi"
    namespace=uuid5(NAMESPACE_URL,"archi-measured-two-level-ifc4:"+project_id)
    e=f.create_entity
    def root(kind, key, label=None, **fields):
        return e(kind, GlobalId=ifc.guid.compress(uuid5(namespace,kind+":"+key).hex),
                 Name=label or key, **fields)
    def point(p):return e("IfcCartesianPoint",Coordinates=tuple(map(float,p)))
    def axis(p=(0,0,0)):return e("IfcAxis2Placement3D",Location=point(p))
    def place(p,parent=None):return e("IfcLocalPlacement",PlacementRelTo=parent,RelativePlacement=axis(p))
    world=(0,0,0)
    context=e("IfcGeometricRepresentationContext",ContextType="Model",
              CoordinateSpaceDimension=3,Precision=1e-5,WorldCoordinateSystem=axis())
    body=e("IfcGeometricRepresentationSubContext",ContextIdentifier="Body",ContextType="Model",
           ParentContext=context,TargetView="MODEL_VIEW")
    units=e("IfcUnitAssignment",Units=[
       e("IfcSIUnit",UnitType=k,Prefix="MILLI",Name=n)
       for k,n in (("LENGTHUNIT","METRE"),("AREAUNIT","SQUARE_METRE"),("VOLUMEUNIT","CUBIC_METRE"))])
    project=root("IfcProject","project","Archi measured shell",RepresentationContexts=[context],UnitsInContext=units)
    site=root("IfcSite","site",CompositionType="ELEMENT",ObjectPlacement=place(world))
    building=root("IfcBuilding","building",CompositionType="ELEMENT",ObjectPlacement=place(world,site.ObjectPlacement))
    stores=[]
    for level,z,parts in specs:
        storey=root("IfcBuildingStorey",level,CompositionType="ELEMENT",Elevation=float(z),
                    ObjectPlacement=place((0,0,z),building.ObjectPlacement))
        stores.append(storey)
        elements=[]
        for name,(kind,preset,origin,(l,w,h)) in parts.items():
            tag=level+":"+name
            profile=e("IfcRectangleProfileDef",ProfileType="AREA",XDim=float(l),YDim=float(w),
                      Position=e("IfcAxis2Placement2D",Location=point((l/2,w/2))))
            solid=e("IfcExtrudedAreaSolid",SweptArea=profile,Position=axis(),
                    ExtrudedDirection=e("IfcDirection",DirectionRatios=(0.,0.,1.)),Depth=float(h))
            representation=e("IfcShapeRepresentation",ContextOfItems=body,RepresentationIdentifier="Body",
                             RepresentationType="SweptSolid",Items=[solid])
            elements.append(root(kind,tag,PredefinedType=preset,Tag=tag,
                            ObjectPlacement=place(origin,storey.ObjectPlacement),
                            Representation=e("IfcProductDefinitionShape",Representations=[representation])))
        root("IfcRelContainedInSpatialStructure",level+":contains",RelatedElements=elements,RelatingStructure=storey)
    for parent,children,key in ((project,[site],"project-site"),(site,[building],"site-building"),
                                (building,stores,"building-storeys")):
        root("IfcRelAggregates",key,RelatingObject=parent,RelatedObjects=children)
    data=f.to_string().encode("ascii")
    verify_ifc(data,document)
    return data

def verify_ifc(data,document):
    """Reopen and verify exact storey/product structure and all rectangle recipes."""
    def must(condition):
        if not condition: raise InputError("Measured two-level IFC4 output could not be verified.")
    try:
        f=ifc.file.from_string(data.decode("ascii"))
        must(f.schema=="IFC4" and abs(calculate_unit_scale(f)-.001)<1e-12)
        schema=json_logger()
        ifc_validate(f,schema)
        must(not schema.statements)
        ids=[p.GlobalId for p in f.by_type("IfcRoot")]
        must(len(ids)==len(set(ids)))
        project,=f.by_type("IfcProject")
        site,=f.by_type("IfcSite")
        building,=f.by_type("IfcBuilding")
        stores={s.Name:s for s in f.by_type("IfcBuildingStorey")}
        must(len(f.by_type("IfcBuildingStorey"))==2 and stores.keys()=={"L00","L01"})
        must(building.ObjectPlacement.PlacementRelTo==site.ObjectPlacement)
        aggregations={r.RelatingObject.id():set(x.id() for x in r.RelatedObjects) for r in f.by_type("IfcRelAggregates")}
        must(len(f.by_type("IfcRelAggregates"))==3 and aggregations=={
             project.id():{site.id()},site.id():{building.id()},building.id():{s.id() for s in stores.values()}})
        relations=f.by_type("IfcRelContainedInSpatialStructure")
        must(len(relations)==2 and {x.RelatingStructure.id() for x in relations}=={s.id() for s in stores.values()})
        products=[site,building,*stores.values()]
        for level,z,parts in _specs(document):
            storey=stores[level]
            must(storey.Elevation==z and storey.ObjectPlacement.PlacementRelTo==building.ObjectPlacement
                 and tuple(get_local_placement(storey.ObjectPlacement)[:3,3])==(0,0,z))
            relation,=(r for r in relations if r.RelatingStructure==storey)
            by_tag={o.Tag:o for o in relation.RelatedElements}
            must(len(relation.RelatedElements)==5 and by_tag.keys()=={level+":"+k for k in parts})
            for k,(kind,preset,origin,dims) in parts.items():
                o=by_tag[level+":"+k]
                products.append(o)
                loc=o.ObjectPlacement
                transform=get_local_placement(loc)
                must(o.is_a()==kind and o.PredefinedType==preset and loc.PlacementRelTo==storey.ObjectPlacement
                     and tuple(transform[:3,3])==(origin[0],origin[1],origin[2]+z)
                     and tuple(transform[:3,:3].flatten())==(1,0,0,0,1,0,0,0,1))
                geom,=o.Representation.Representations
                solid,=geom.Items
                profile=solid.SweptArea
                l,w,h=dims
                must(geom.RepresentationType=="SweptSolid" and geom.RepresentationIdentifier=="Body"
                     and solid.is_a()=="IfcExtrudedAreaSolid" and profile.is_a()=="IfcRectangleProfileDef"
                     and (profile.XDim,profile.YDim,solid.Depth)==dims
                     and tuple(solid.ExtrudedDirection.DirectionRatios)==(0,0,1)
                     and solid.Position.Location.Coordinates==(0,0,0)
                     and solid.Position.Axis is None and solid.Position.RefDirection is None
                     and profile.Position.Location.Coordinates==(l/2,w/2) and profile.Position.RefDirection is None)
        must({p.id() for p in f.by_type("IfcProduct")}=={p.id() for p in products})
    except InputError:
        raise
    except Exception as exc:
        raise InputError("Measured two-level IFC4 output could not be reopened or verified.") from exc
    return f
