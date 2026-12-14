"""Native exact partition candidate on the measured U patio."""
import math
import cadquery as cq
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from measured_l_geometry import inside_strict,pairs
from measured_u_patio_geometry import Refusal,ortho_loop,shell

LAYER="u_interior_partition_p01"
FIELDS={"axis","start_mm","end_mm","centerline_mm","thickness_mm","height_mm"}

def strict_rect_inside(bounds2,poly2):
    """All coords doubled; inclusive boundary exclusion catches notch bridging."""
    x,y,X,Y=bounds2
    if not x<X or not y<Y:
        return False
    corners=((x,y),(x,Y),(X,y),(X,Y))
    if not all(inside_strict(poly2,v) for v in corners):
        return False
    # A connected closed rectangle with no boundary intersection and one
    # interior point is fully inside a simple polygon. Boundary contact rejects.
    return not any(max(min(a,c),x)<=min(max(a,c),X) and max(min(b,d),y)<=min(max(b,d),Y)
        for (a,b),(c,d) in pairs(poly2))

def native_overlap(a,b):
    op=BRepAlgoAPI_Common(a.wrapped,b.wrapped)
    if not op.IsDone(): raise Refusal("Could not verify native occupied material.")
    return cq.Shape.cast(op.Shape()).Volume()

def build(measurements,part):
    if (not isinstance(measurements,dict) or set(measurements)!={"units","outer","inner","outer_closed",
         "inner_closed","thickness","height","slab"} or measurements["units"]!="mm"):
        raise Refusal("Require the measured U parent recipe in explicit millimetres.")
    if (not isinstance(part,dict) or set(part)!=FIELDS or part["axis"] not in ("x","y")
        or any(type(part[k]) is not int or not 0<part[k]<=100_000 for k in FIELDS-{"axis"})):
        raise Refusal("Supply one axis and positive exact integer-mm stations, centerline, thickness and height.")
    a,b,c,t,h=(part[k] for k in ("start_mm","end_mm","centerline_mm","thickness_mm","height_mm"))
    if b<=a or not 40<=t<=600 or type(measurements["height"]) is not int or not 1000<=h<=measurements["height"]:
        raise Refusal("Use increasing stations, 40–600 mm thickness, and height from 1000 mm through wall height.")
    parent, (ox,oy)=shell(**{k:v for k,v in measurements.items() if k!="units"})
    inner=[(2*(x-ox),2*(y-oy)) for x,y in ortho_loop(measurements["inner"],measurements["inner_closed"])]
    lo,hi=2*c-t,2*c+t
    twice=(2*a,lo,2*b,hi) if part["axis"]=="x" else (lo,2*a,hi,2*b)
    if not strict_rect_inside(twice,inner):
        raise Refusal("The full freestanding footprint must stay strictly within the inner U, clear of walls and the outdoor notch.")
    x,y,X,Y=(v/2 for v in twice)
    wall=cq.Solid.makeBox(X-x,Y-y,h,cq.Vector(x,y,0))
    expected=(b-a)*t*h
    if (not BRepCheck_Analyzer(wall.wrapped,True).IsValid() or len(wall.Solids())!=1
        or not math.isclose(wall.Volume(),expected,abs_tol=.01,rel_tol=0)
        or any(abs(native_overlap(wall,s))>.01 for s in parent.values())):
        raise Refusal("Could not verify a separate exact partition without overlapping material.")
    return {**parent,LAYER:wall}, {"layer":LAYER,"footprint_twice_mm":list(twice),
        "bounds_mm":[x,y,0,X,Y,h],"added_mm3":expected,"removed_mm3":0}
