"""Exact two-contour handoff for a validated saved locked measured-L revision."""
from io import StringIO
import ezdxf
from measured_l_geometry import loop

LAYERS=("ARCHI_L_OUTER","ARCHI_L_INNER")

def export_plan(record):
    if (record.get("schema")!="measured_orthogonal_l_shell_v1" or type(record.get("revision")) is not int
        or record["revision"]!=1
        or record.get("exterior_locked") is not True):
        raise ValueError("Plan DXF is only available for a saved locked L-shell revision 1.")
    m=record["measurements"]
    source_origin=record["source_origin_mm"]
    outer=loop(m["outer"],m["outer_closed"])
    inner=loop(m["inner"],m["inner_closed"])
    origin=[min(p[i] for p in outer) for i in (0,1)]
    if m["units"]!="mm" or origin!=source_origin:
        raise ValueError("Saved contour origin or units do not match the measured geometry.")
    document=ezdxf.new("R2018")
    document.units=4
    document.header["$MEASUREMENT"]=1
    space=document.modelspace()
    for name,p,color in zip(LAYERS,(outer,inner),(5,4)):
        document.layers.new(name,dxfattribs={"color":color})
        space.add_lwpolyline([(x-origin[0],y-origin[1]) for x,y in p],close=True,dxfattribs={"layer":name})
    out=StringIO()
    document.write(out)
    return out.getvalue().encode("ascii")
