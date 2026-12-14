"""Native exact U-patio geometry. No support for other orthogonal topologies."""
import cadquery as cq
from OCP.BRepCheck import BRepCheck_Analyzer
from measured_l_geometry import pairs,area2,inside_strict

class Refusal(ValueError): pass

def canonical(p):
    p=list(p)
    if area2(p)<0: p.reverse()
    start=p.index(min(p))
    return p[start:]+p[:start]

def ortho_loop(raw,closed):
    if closed is not True or not isinstance(raw,(list,tuple)) or len(raw)!=8:
        raise Refusal("Explicitly closed eight-vertex loops only.")
    if any(not isinstance(row,(list,tuple)) or len(row)!=2 or
            any(type(v) is not int or abs(v)>1_000_000_000 for v in row) for row in raw):
        raise Refusal("Every vertex must contain whole-mm X and Y.")
    p=list(map(tuple,raw))
    if len(set(p))!=8: raise Refusal("Touching or repeated vertices.")
    edges=[(c-a,d-b) for (a,b),(c,d) in pairs(p)]
    if any(bool(dx)==bool(dy) for dx,dy in edges): raise Refusal("Skew or zero edge.")
    segments=list(pairs(p))
    for i,(a,b) in enumerate(segments):
        for j in range(i+2,len(p)-(i==0)):
            c,d=segments[j]
            if all(max(min(a[k],b[k]),min(c[k],d[k]))<=min(max(a[k],b[k]),max(c[k],d[k])) for k in (0,1)):
                raise Refusal("Non-adjacent edges cross, touch, or overlap.")
    turns=[a*d-b*c for (a,b),(c,d) in pairs(edges)]
    if 0 in turns or sorted([sum(v<0 for v in turns),sum(v>0 for v in turns)])!=[2,6]:
        raise Refusal("Expected two reflex corners, no straight runs.")
    # Orient each candidate mouth to +Y for the single admissible topology:
    # one exterior bounding rectangle minus a strictly inset rectangular notch.
    for rotate in (lambda x,y:(x,y),lambda x,y:(-y,x),lambda x,y:(-x,-y),lambda x,y:(y,-x)):
        trial=canonical([rotate(*v) for v in p])
        xs=sorted({x for x,y in trial})
        ys=sorted({y for x,y in trial})
        if len(xs)!=4 or len(ys)!=3: continue
        x,a,b,X=xs; y,c,Y=ys
        if trial==[(x,y),(X,y),(X,Y),(b,Y),(b,c),(a,c),(a,Y),(x,Y)]:
            return canonical(p)
    raise Refusal("Only one open rectangular notch within a bounding rectangle is supported.")

def inward(p,t):
    lines=[(0,x+(-t if b>y else t)) if x==a else (1,y+(t if a>x else -t))
        for (x,y),(a,b) in pairs(p)]
    q=[(v,u) if k==0 else (u,v) for (k,v),(_,u) in zip(lines[-1:]+lines[:-1],lines)]
    if any((b[0]-a[0])*(d[0]-c[0])+(b[1]-a[1])*(d[1]-c[1])<=0 for (a,b),(c,d) in zip(pairs(p),pairs(q))):
        raise Refusal("Inward offset collapses or reverses a leg or the back run.")
    return ortho_loop(q,True)

def shell(outer,inner,*,outer_closed,inner_closed,thickness,height,slab):
    for name,v,max_ in (("thickness",thickness,10_000),("height",height,30_000),("slab",slab,10_000)):
        if type(v) is not int or not 1<=v<=max_:
            raise Refusal(f"Enter explicit positive whole-mm {name}.")
    p,q=ortho_loop(outer,outer_closed),ortho_loop(inner,inner_closed)
    origin=tuple(min(v[k] for v in p) for k in (0,1))
    if any(max(v[k] for v in p)-origin[k]>100_000 for k in (0,1)):
        raise Refusal("Footprint larger than 100 m on a model axis.")
    if inward(p,thickness)!=q or not all(inside_strict(p,v) for v in q):
        raise Refusal("Second loop is not the exact strictly nested uniform inset.")
    def wire(p,z): return cq.Wire.makePolygon([cq.Vector(x-origin[0],y-origin[1],z) for x,y in p],close=True)
    def extrude(p,hole,z,d):
        s=cq.Solid.extrudeLinear(wire(p,z),[wire(hole,z)] if hole else [],cq.Vector(0,0,d))
        if not BRepCheck_Analyzer(s.wrapped,True).IsValid() or s.Volume()<=0:
            raise Refusal("Invalid native solid.")
        return s
    return {"wall_band":extrude(p,q,0,height),"slab":extrude(p,[], -slab,slab)},origin
