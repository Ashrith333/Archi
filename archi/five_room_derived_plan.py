"""Derived DXF linework from one sealed saved five-room STEP; no writes."""
from io import BytesIO,StringIO
import re
import cadquery as cq
import ezdxf
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from intake import InputError
from section_view import cut_section

Z=1000

def select_saved_parts(raw,wanted):
    if not isinstance(raw,bytes) or not 0<len(raw)<=4*1024*1024 or len(wanted)!=21:
        raise InputError("The selected sealed STEP is outside the supported five-room section envelope.")
    try:
        reader=STEPControl_Reader()
        if reader.ReadStream("archived-five-room.step",BytesIO(raw))!=IFSelect_RetDone or reader.TransferRoots()!=1:
            raise InputError("The selected sealed STEP cannot open as the expected native assembly.")
        objs=cq.Shape.cast(reader.OneShape()).Solids()
        keyed={bounds(s):s for s in objs}
        if len(keyed)!=21 or len(objs)!=21 or any(not s.isValid() or s.Volume()<=0 for s in objs):
            raise InputError("The selected STEP does not contain exactly 21 valid distinct native solids.")
        named={}
        for layer,reference in wanted.items():
            solid=keyed.get(bounds(reference))
            if solid is None:
                raise InputError("The sealed STEP does not match the selected revision's named solids.")
            intersection=BRepAlgoAPI_Common(solid.wrapped,reference.wrapped)
            if not intersection.IsDone():
                raise InputError("The kernel could not verify the selected sealed STEP material.")
            volume=cq.Shape.cast(intersection.Shape()).Volume()
            if abs(volume-solid.Volume())>.01 or abs(volume-reference.Volume())>.01:
                raise InputError("The sealed STEP material differs from the selected revision.")
            named[layer]=solid
        return named
    except (RuntimeError,ValueError,KeyError,TypeError) as exc:
        if isinstance(exc,InputError): raise
        raise InputError("Could not verify the selected sealed five-room STEP.") from exc

HOST_DXF='ARCHI_CUT_WALK_WALL_NORTH'
DIVIDER_DXF='ARCHI_CUT_ROOM_DIVIDER_NORTH_SPLIT'
HOST='walk_wall_north'
DIVIDER='room_divider_north_split'

def export_plan(shapes,native_revision):
    cut=cut_section(shapes,axis="z",coordinate_mm=Z,revision=native_revision)
    if any(r["role"]!="outer" for r in cut["paths"]):
        raise InputError("Nested section contours are outside this five-room DXF handoff.")
    d=ezdxf.new("R2018");d.units=4;d.header["$MEASUREMENT"]=1
    d.header["$PROJECTNAME"]=f"Archi Five Room R{native_revision} Z{Z}mm"
    space=d.modelspace()
    named={}
    for r in cut["paths"]:
        semantic=r["layer"]
        if not re.fullmatch("[a-z0-9_]{1,60}",semantic):
            raise InputError("The native layer ID is outside this measured plan profile.")
        name="ARCHI_CUT_"+semantic.upper()
        if name in named and named[name]!=semantic:
            raise InputError("Two native layers collide in CAD naming.")
        if name not in named:
            d.layers.new(name,dxfattribs={"color":4 if semantic==DIVIDER else 5 if semantic==HOST else 7})
            named[name]=semantic
        points=r["points_mm"]
        if not r["closed"] or len(points)<4 or points[0]!=points[-1]:
            raise InputError("The cutter did not return actual closed contour geometry.")
        space.add_lwpolyline(points[:-1],close=True,dxfattribs={"layer":name})
    output=StringIO();d.write(output)
    return output.getvalue().encode("ascii"),cut

def bounds(s):
    b=s.BoundingBox()
    return tuple(round(v,6) for v in (b.xmin,b.ymin,b.zmin,b.xmax,b.ymax,b.zmax))
