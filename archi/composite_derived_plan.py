"""A bounded measured six-room editable cut from its sealed 22-part STEP."""
from io import BytesIO, StringIO
import re

import cadquery as cq
import ezdxf
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader

from five_room_derived_plan import bounds
from intake import InputError
from section_view import cut_section
from six_room_preview import match

Z=1000
DIVIDERS={"room_divider_north_split","room_divider_west_split"}
HOSTS={"walk_wall_north","walk_wall_west"}

def select_native_parts(raw,expected):
    if (type(raw) is not bytes or not 0<len(raw)<=4*1024*1024 or
        type(expected) is not dict or len(expected)!=22 or not (DIVIDERS|HOSTS) <= expected.keys()):
        raise InputError("Select the sealed native six-room STEP at its saved revision.")
    try:
        reader=STEPControl_Reader()
        if reader.ReadStream("sealed-measured-six-room.step",BytesIO(raw))!=IFSelect_RetDone or reader.TransferRoots()!=1:
            raise InputError("The sealed six-room STEP cannot open as one native assembly.")
        solids=cq.Shape.cast(reader.OneShape()).Solids()
        by_bounds={bounds(s):s for s in solids}
        if len(solids)!=22 or len(by_bounds)!=22:
            raise InputError("Expected 22 distinct solids in this measured plan.")
        actual={}
        for label,want in expected.items():
            solid=by_bounds.get(bounds(want))
            if solid is None or not solid.isValid() or solid.Volume()<=0 or not match(solid,want):
                raise InputError("The sealed STEP material differs from the named six-room revision.")
            actual[label]=solid
        return actual
    except (RuntimeError,ValueError,KeyError,TypeError) as exc:
        if isinstance(exc,InputError):raise
        raise InputError("The six-room STEP could not be verified.") from exc

def export(raw,expected,native_revision):
    if type(native_revision) is not int or native_revision<2:
        raise InputError("Select the sealed native six-room STEP at its saved revision.")
    actual=select_native_parts(raw,expected)
    try:
        cut=cut_section(actual,axis="z",coordinate_mm=Z,revision=native_revision)
        ids={r["layer"] for r in cut["paths"]}
        if not (DIVIDERS|HOSTS)<=ids or any(r["role"]!="outer" for r in cut["paths"]):
            raise InputError("This measured section cannot be represented as closed editable outlines.")
        d=ezdxf.new("R2018",units=4)
        d.header["$PROJECTNAME"]=f"Archi Six Room R{native_revision} Z{Z}mm"
        d.header["$MEASUREMENT"]=1
        space=d.modelspace()
        for row in cut["paths"]:
            semantic=row["layer"]
            if not re.fullmatch("[a-z0-9_]{1,60}",semantic):
                raise InputError("An unsupported layer name was found in the measured cut.")
            label="ARCHI_CUT_"+semantic.upper()
            if label not in d.layers:
                d.layers.new(label,dxfattribs={"color":4 if semantic in DIVIDERS else 5 if semantic in HOSTS else 7})
            points=row["points_mm"]
            if not row["closed"] or len(points)<4 or points[0]!=points[-1]:
                raise InputError("The measured cut includes an unsupported open path.")
            space.add_lwpolyline(points[:-1],close=True,dxfattribs={"layer":label})
        out=StringIO()
        d.write(out)
        return out.getvalue().encode("ascii")
    except (RuntimeError,ValueError,KeyError,TypeError) as exc:
        if isinstance(exc,InputError):raise
        raise InputError("The six-room STEP and exact plan could not be verified.") from exc
