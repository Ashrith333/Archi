"""Native geometry for the experimental measured orthogonal L-shell schema."""
from io import BytesIO
import cadquery as cq
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs

class Refusal(ValueError): pass

def pairs(p): return zip(p,p[1:]+p[:1])

def area2(p): return sum(a*d-b*c for (a,b),(c,d) in pairs(p))

def loop(raw, closed):
    if closed is not True or not isinstance(raw,(list,tuple)) or len(raw)!=6:
        raise Refusal("Select an explicitly closed contour with exactly six distinct vertices.")
    if any(not isinstance(v,(list,tuple)) or len(v)!=2 or
           any(type(x) is not int or abs(x)>1_000_000_000 for x in v) for v in raw):
        raise Refusal("Expected exact bounded whole-mm XY coordinates.")
    p=list(map(tuple,raw))
    if len(set(p))!=6: raise Refusal("Repeated vertex.")
    edge=[(c-a,d-b) for (a,b),(c,d) in pairs(p)]
    if any(bool(x)==bool(y) for x,y in edge): raise Refusal("Non-axis-aligned or zero edge.")
    segments=list(pairs(p))
    for i,(a,b) in enumerate(segments):
        for j in range(i+2,len(p)-(i==0)):
            c,d=segments[j]
            if all(max(min(a[k],b[k]),min(c[k],d[k]))<=min(max(a[k],b[k]),max(c[k],d[k])) for k in (0,1)):
                raise Refusal("Non-adjacent edges cross, touch, or overlap.")
    turns=[a*d-b*c for (a,b),(c,d) in pairs(edge)]
    if 0 in turns or sorted([sum(x<0 for x in turns),sum(x>0 for x in turns)])!=[1,5]:
        raise Refusal("Expected exactly one reflex corner and no collinear backtracking.")
    if area2(p)<0: p.reverse()
    start=p.index(min(p))
    return p[start:]+p[:start]

def offset(p,t):
    lines=[(0,x+(-t if b>y else t)) if x==a else (1,y+(t if a>x else -t))
           for (x,y),(a,b) in pairs(p)]
    q=[(v,u) if k==0 else (u,v) for (k,v),(_,u) in zip(lines[-1:]+lines[:-1],lines)]
    if any((b[0]-a[0])*(d[0]-c[0])+(b[1]-a[1])*(d[1]-c[1])<=0
           for (a,b),(c,d) in zip(pairs(p),pairs(q))):
        raise Refusal("Inward offset would collapse or reverse an edge.")
    return loop(q,True)

def inside_strict(p,v):
    x,y=v
    inside=False
    for (a,b),(c,d) in pairs(p):
        if min(a,c)<=x<=max(a,c) and min(b,d)<=y<=max(b,d): return False
        if a==c and (b>y)!=(d>y) and a>x: inside=not inside
    return inside

def shell(outer,inner,*,outer_closed,inner_closed,thickness,height,slab):
    for name,v,n in (("thickness",thickness,10_000),("height",height,30_000),("slab",slab,10_000)):
        if type(v) is not int or not 1<=v<=n: raise Refusal("Supply explicit whole-mm "+name)
    p,q=loop(outer,outer_closed),loop(inner,inner_closed)
    origin=tuple(min(v[k] for v in p) for k in range(2))
    if any(max(v[k] for v in p)-origin[k]>100_000 for k in range(2)): raise Refusal("Over 100 m.")
    if offset(p,thickness)!=q or not all(inside_strict(p,v) for v in q):
        raise Refusal("Inner contour is not the exact uniform inset, fully nested.")
    def wire(p,z): return cq.Wire.makePolygon([cq.Vector(x-origin[0],y-origin[1],z) for x,y in p],close=True)
    def prism(p,hole,z,depth):
        sh=cq.Solid.extrudeLinear(wire(p,z),[wire(hole,z)] if hole else [],cq.Vector(0,0,depth))
        if not BRepCheck_Analyzer(sh.wrapped,True).IsValid(): raise Refusal("Invalid kernel solid.")
        return sh
    return {"shell_band":prism(p,q,0,height),"slab":prism(p,[], -slab,slab)},origin

def save_step(shapes):
    out=BytesIO()
    writer=STEPControl_Writer()
    for solid in shapes.values():
        if writer.Transfer(solid.wrapped,STEPControl_AsIs)!=IFSelect_RetDone:
            raise Refusal("STEP could not transfer a measured shell solid.")
    if writer.WriteStream(out)!=IFSelect_RetDone:
        raise Refusal("STEP could not write the measured shell.")
    data=out.getvalue()
    if not (data.startswith(b"ISO-10303-21;") and data.strip().endswith(b"END-ISO-10303-21;")):
        raise Refusal("Measured shell STEP output was incomplete.")
    return data
