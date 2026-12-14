"""Narrow local, read-only IFC4 review for the exact registered two-level shell."""
from intake import InputError
from ifc_import import (ifc_intake_available,need,one,position,close,units_of,
                        rectangular_body)
from measured_two_level_geometry import validate

MAX_BYTES=256*1024
MAX_ENTITIES=2500
PROFILE="measured_two_level_shell_v1"

def read_for_review(data):
    """Recover measured parameters from typed placements and solids, not labels."""
    need(ifc_intake_available(),"The optional IfcOpenShell package is required for IFC4 review.")
    need(isinstance(data,bytes) and 0<len(data)<=MAX_BYTES and b"\x00" not in data,
         "Provide bounded plain IFC4 STEP, not a package or binary.")
    try:
        import ifcopenshell
        from ifcopenshell.validate import json_logger,validate as verify_schema
        text=data.decode("utf-8-sig").strip()
        need(text.startswith("ISO-10303-21;") and text.endswith("END-ISO-10303-21;"),
             "Provide a complete IFC4 STEP text file.")
        f=ifcopenshell.file.from_string(text)
        need(f.schema=="IFC4" and sum(1 for _ in f)<=MAX_ENTITIES,
             "Only exact IFC4 within the measured shell entity budget is supported.")
        log=json_logger()
        verify_schema(f,log)
        need(not log.statements,"The IFC4 parser found invalid entity/attribute data.")
        return derive(f)
    except InputError:
        raise
    except (UnicodeError,AttributeError,TypeError,RuntimeError,ValueError,IndexError,OverflowError):
        raise InputError("Could not recover an exact two-level shell from this IFC4 file.") from None

def derive(f):
    def integer(value):
        raw=float(value)
        rounded=round(raw)
        need(abs(raw-rounded)<=1e-7,"Measured shell coordinates must be exact whole millimetres.")
        return rounded
    def bounds(product):
        return tuple(integer(n) for n in rectangular_body(product,1))
    project=one(f.by_type("IfcProject"),"The IFC requires exactly one project.")
    site=one(f.by_type("IfcSite"),"The IFC requires exactly one site.")
    building=one(f.by_type("IfcBuilding"),"The IFC requires exactly one building.")
    stores=f.by_type("IfcBuildingStorey")
    need(len(stores)==2,"The measured profile needs exactly two physical storeys.")
    need(units_of(project)==(1.,"mm"),"The measured profile requires declared SI millimetres.")
    aggs=f.by_type("IfcRelAggregates")
    got={r.RelatingObject.id():{x.id() for x in r.RelatedObjects} for r in aggs}
    expected={project.id():{site.id()},site.id():{building.id()},building.id():{s.id() for s in stores}}
    need(len(aggs)==3 and got==expected,"Require one correctly aggregated project, site, building and two storeys.")
    need(site.ObjectPlacement is not None and site.ObjectPlacement.PlacementRelTo is None
         and building.ObjectPlacement is not None and building.ObjectPlacement.PlacementRelTo==site.ObjectPlacement,
         "Require explicit site and building placement rooted at local origin.")
    ident=((1,0,0,0),(0,1,0,0),(0,0,1,0),(0,0,0,1))
    need(close(position(site.ObjectPlacement),ident) and close(position(building.ObjectPlacement),ident),
         "This review accepts only local origin and axis-aligned building placement.")
    rels=f.by_type("IfcRelContainedInSpatialStructure")
    owning={r.RelatingStructure.id():list(r.RelatedElements) for r in rels}
    need(len(rels)==2 and set(owning)=={s.id() for s in stores},
         "Each physical element must be contained in its actual storey.")
    need(not f.by_type("IfcRelVoidsElement") and not f.by_type("IfcRelFillsElement"),
         "Structural voids and fills are outside this measured review profile.")
    records=[]
    dims=[]
    accounted={site.id(),building.id(),*(s.id() for s in stores)}
    for storey in stores:
        need(storey.ObjectPlacement is not None and storey.ObjectPlacement.PlacementRelTo==building.ObjectPlacement
             and storey.Elevation is not None,
             "A storey needs an explicit building-relative placement and typed elevation.")
        z=integer(storey.Elevation)
        expected_at=((1,0,0,0),(0,1,0,0),(0,0,1,z),(0,0,0,1))
        need(close(position(storey.ObjectPlacement),expected_at),
             "Storey axis or world placement disagrees with its typed elevation.")
        items=owning[storey.id()]
        slabs=[p for p in items if p.is_a()=="IfcSlab" and p.PredefinedType=="FLOOR"]
        walls=[p for p in items if p.is_a()=="IfcWall" and p.PredefinedType=="STANDARD"]
        need(len(slabs)==1 and len(walls)==4 and len(items)==5,
             "Each storey needs one FLOOR slab and four STANDARD walls, no extra products.")
        need(all(p.id() not in accounted and p.ObjectPlacement is not None
                 and p.ObjectPlacement.PlacementRelTo==storey.ObjectPlacement for p in items),
             "Products must be unique and natively placed relative to their containing storey.")
        accounted.update(p.id() for p in items)
        x,y,b,L,D,top=bounds(slabs[0])
        need((x,y,top)==(0,0,z) and b<z,
             "The floor slab must end at its storey's FFL and use local southwest datum.")
        bb=[bounds(w) for w in walls]
        thickness=min(min(X-x,Y-y) for x,y,b,X,Y,h in bb)
        wall_top=one(set(r[5] for r in bb),"Walls in a storey need the same measured top.")
        wanted={(0,0,z,L,thickness,wall_top),(0,D-thickness,z,L,D,wall_top),
                (0,thickness,z,thickness,D-thickness,wall_top),
                (L-thickness,thickness,z,L,D-thickness,wall_top)}
        need(len(set(bb))==4 and set(bb)==wanted,
             "Exact wall footprints must form the closed cardinal envelope, without shifts, gaps or excess volume.")
        records.append((z,z-b,wall_top-z))
        dims.append((L,D,thickness))
    need(accounted=={p.id() for p in f.by_type("IfcProduct")},
         "Extra physical, furniture, space, roof, or circulation products are unsupported.")
    need(dims[0]==dims[1],"Both registered storeys must share one exact footprint and wall thickness.")
    length,depth,t=dims[0]
    m={"profile":PROFILE,"units":"mm","length_mm":length,"depth_mm":depth,"wall_mm":t,
       "levels":[{"id":level,"ffl_mm":ffl,"slab_mm":slab,"wall_height_mm":wall}
                 for level,(ffl,slab,wall) in zip(("L00","L01"),sorted(records))]}
    validate(m)
    return {"kind":"measured_two_level_ifc_review","committed":False,"profile":m,
            "source_scope":"IFC4 local measured two-level shell; geometry review only"}
