"""Editable plan linework derived from a validated measured-L R2 or R3."""
from io import StringIO
import ezdxf

from measured_l_geometry import loop
from measured_l_interior_candidate import LAYER

SCHEMAS={2:"measured_l_v2_partition",3:"measured_l_v2_partition_move"}
LAYERS=("ARCHI_L_OUTER","ARCHI_L_INNER","ARCHI_PARTITION_P01")

def export_derived_plan(record):
    rev=record.get("revision")
    if (type(rev) is not int or rev not in SCHEMAS or record.get("schema")!=SCHEMAS[rev]
        or record.get("exterior_locked") is not True):
        raise ValueError("Derived partition plans require a validated, locked measured-L revision 2 or 3.")
    m=record["measurements"]
    outer=loop(m["outer"],m["outer_closed"])
    inner=loop(m["inner"],m["inner_closed"])
    x0,y0=(min(v[k] for v in outer) for k in (0,1))
    if m["units"]!="mm" or [x0,y0]!=record["source_origin_mm"]:
        raise ValueError("The saved measured-L origin or units do not match.")
    part=record["partition"]
    axis=part["axis"]
    a,b,c,t,h=(part[k] for k in ("start_mm","end_mm","centerline_mm","thickness_mm","height_mm"))
    if axis not in ("x","y") or any(type(v) is not int for v in (a,b,c,t,h)):
        raise ValueError("Unknown or inexact partition recipe.")
    # All arithmetic here is exact at integer or half-millimetre precision.
    lo,hi=(2*c-t)/2,(2*c+t)/2
    x,y,X,Y=(a,lo,b,hi) if axis=="x" else (lo,a,hi,b)
    if (record["change"].get("layer")!=LAYER or record["change"].get("bounds_mm")!=[x,y,0,X,Y,h]
        or not x<X or not y<Y):
        raise ValueError("Partition footprint does not match the verified revision.")
    document=ezdxf.new("R2018")
    document.units=4
    document.header["$MEASUREMENT"]=1
    shapes=([(x-x0,y-y0) for x,y in outer],[(x-x0,y-y0) for x,y in inner],
            [(x,y),(X,y),(X,Y),(x,Y)])
    for (name,p,color) in zip(LAYERS,shapes,(5,4,32)):
        document.layers.new(name,dxfattribs={"color":color})
        document.modelspace().add_lwpolyline(p,close=True,dxfattribs={"layer":name})
    text=StringIO();document.write(text)
    return text.getvalue().encode("ascii")
