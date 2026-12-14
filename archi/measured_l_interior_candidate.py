"""Pure native candidate for one freestanding manual partition in a measured L."""
import math

import cadquery as cq
from OCP.BRepCheck import BRepCheck_Analyzer

from measured_l_geometry import Refusal, inside_strict, loop, pairs, shell

PART_FIELDS={"axis","start_mm","end_mm","centerline_mm","thickness_mm","height_mm"}
LAYER="interior_partition_p01"


def build(measurements,part):
    if (not isinstance(part,dict) or set(part)!=PART_FIELDS or part["axis"] not in ("x","y")
            or any(type(part[key]) is not int or not 0<part[key]<=100000
                   for key in PART_FIELDS-{"axis"})):
        raise Refusal("Supply one axis and exact positive whole-mm partition dimensions.")
    a,b,c,t,h=(part[k] for k in ("start_mm","end_mm","centerline_mm","thickness_mm","height_mm"))
    if b<=a or not 40<=t<=600 or not 1000<=h<=measurements["height"]:
        raise Refusal("Use increasing stations, 40–600 mm thickness, and a height from 1,000 mm up to wall height.")
    known={k:v for k,v in measurements.items() if k!="units"}
    base, (ox,oy)=shell(**known)
    inner=[(x-ox,y-oy) for x,y in loop(known["inner"],known["inner_closed"])]
    lower,upper=c-t/2,c+t/2
    x,y,X,Y=(a,lower,b,upper) if part["axis"]=="x" else (lower,a,upper,b)
    corners=[(x,y),(x,Y),(X,y),(X,Y)]
    if not all(inside_strict(inner,v) for v in corners):
        raise Refusal("The full partition footprint must fit strictly inside this measured L, clear of its notch and walls.")
    # An explicit edge/rectangle check guards boundary contact as well as
    # crossing, independently of a corner-only in-polygon test.
    for (i,j),(I,J) in pairs(inner):
        if max(min(i,I),x)<=min(max(i,I),X) and max(min(j,J),y)<=min(max(j,J),Y):
            raise Refusal("A freestanding partition cannot touch or cross the inner boundary.")
    shape=cq.Solid.makeBox(X-x,Y-y,h,cq.Vector(x,y,0))
    volume=(b-a)*t*h
    if (len(shape.Solids())!=1 or not BRepCheck_Analyzer(shape.wrapped,True).IsValid()
            or not math.isclose(shape.Volume(),volume,rel_tol=0,abs_tol=.01)):
        raise Refusal("The kernel could not verify the exact partition solid.")
    if any(abs(shape.intersect(existing).Volume())>.01 for existing in base.values()):
        raise Refusal("The partition would overlap existing solid material.")
    return {**base,LAYER:shape},{"bounds_mm":[x,y,0,X,Y,h],"layer":LAYER,"added_mm3":volume,
                              "removed_mm3":0,"origin_mm":[ox,oy]}
