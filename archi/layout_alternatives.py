"""Stateless exact rectangle packing with required shared edges, no CAD writes."""
from itertools import combinations, product
import re

MAX_NODES = 12000
MAX_MM = 100_000
# Conversion to integer millimetres is exact; no rounding or floating point.
UNITS = {"mm": (1,1), "cm": (10,1), "m": (1000,1), "ft": (1524,5), "in": (127,5)}

class InvalidBrief(ValueError):
    """Ambiguous, malformed, or outside the bounded solver profile."""

def _require(ok, message):
    if not ok:
        raise InvalidBrief(message)

def _fields(obj, keys):
    _require(type(obj) is dict and set(obj)==set(keys.split()), "Expected exactly: "+keys)

def _parse(spec):
    _fields(spec, "unit interior rooms adjacency keepouts")
    unit=spec["unit"]
    _require(type(unit) is str and unit in UNITS, "Specify one unit: mm, cm, m, ft or in.")
    def length(s, zero=False):
        _require((type(s) is int and 0<=s<=MAX_MM) or
                 (type(s) is str and re.fullmatch(r"(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,6})?",s)),
                 "Use nonnegative integers or plain decimal strings, not floats or mixed units.")
        whole,_,frac=str(s).partition(".")
        p,q=UNITS[unit]
        value,rest=divmod(int(whole+frac)*p, q*10**len(frac))
        _require(not rest and (0 if zero else 1)<=value<=MAX_MM,
                 "Lengths must convert exactly to whole mm in range (max 100 m).")
        return value
    def size(row):
        return length(row["width"]),length(row["height"])
    _fields(spec["interior"],"width height")
    W,H=size(spec["interior"])
    for key,lo,hi in (("rooms",2,6),("keepouts",0,3),("adjacency",0,15)):
        _require(type(spec[key]) is list and lo<=len(spec[key])<=hi,f"Need {lo} to {hi} {key}.")
    ids=set()
    def identifier(row):
        name=row["id"]
        _require(type(name) is str and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,31}",name)
                 and name.lower() not in ids, "Use unique, short ASCII identifiers.")
        ids.add(name.lower())
        return name
    rooms={}
    for r in spec["rooms"]:
        _fields(r,"id width height rotation")
        k=identifier(r)
        _require(r["rotation"] in ("fixed","allow_90"),"Specify fixed or allow_90 rotation per room.")
        wh=size(r)
        rooms[k]=(wh,wh[::-1]) if r["rotation"]=="allow_90" and wh[0]!=wh[1] else (wh,)
    obstacles={}
    for r in spec["keepouts"]:
        _fields(r,"id x y width height")
        x,y=length(r["x"],True),length(r["y"],True)
        w,h=size(r)
        _require(x+w<=W and y+h<=H,"Locked region must lie inside the protected rectangle.")
        obstacles[identifier(r)]=(x,y,w,h)
    for a,b in combinations(obstacles.values(),2):
        _require(min(_overlap(a,b))<=0,"Overlapping keepouts are unsupported; provide disjoint rectangles.")
    contacts={}
    for req in spec["adjacency"]:
        _fields(req,"a b min_shared")
        a,b=req["a"],req["b"]
        _require(type(a) is str and type(b) is str and a!=b and a in rooms and b in rooms,
                 "Adjacency must name two different rooms.")
        key=tuple(sorted((a,b)))
        _require(key not in contacts,"Duplicate adjacency.")
        contacts[key]=length(req["min_shared"])
    return W,H,rooms,obstacles,contacts

def _overlap(a,b):
    return tuple(min(a[k]+a[k+2],b[k]+b[k+2])-max(a[k],b[k]) for k in (0,1))

def _verify(boxes, rooms, obstacles, contacts, W,H):
    # Direct geometry checks independent of the difference-constraint solver.
    if set(boxes)!=set(rooms)|set(obstacles):
        raise RuntimeError("Layout identity mismatch.")
    for k,(x,y,w,h) in boxes.items():
        if not (0<=x<=W-w and 0<=y<=H-h and
                ((w,h) in rooms[k] if k in rooms else boxes[k]==obstacles[k])):
            raise RuntimeError("Exterior, room size, or locked region changed.")
    edges=[]
    for a,b in combinations(sorted(boxes),2):
        u,v=_overlap(boxes[a],boxes[b])
        shared=max(u,v) if min(u,v)==0 else 0
        if min(u,v)>0 or shared<contacts.get((a,b),0):
            raise RuntimeError("Invalid overlap or missing shared edge.")
        if shared and a in rooms and b in rooms:
            edges.append(dict(a=a,b=b,shared_mm=shared))
    return edges

def _bounds(intervals):
    # Matrix M[i][j] is the strongest known lower bound on pos[j]-pos[i].
    # Position 0 is an immutable reference at coordinate zero.
    return [[0 if i==j else lo-hi for j,(lo,_) in enumerate(intervals)]
            for i,(_,hi) in enumerate(intervals)]

def _add(M,i,j,w):
    if M[i][j]>=w:
        return M
    if M[j][i]+w>0:
        return None
    # All paths newly made stronger use the new edge once. A positive cycle
    # was excluded above. The existing matrix remains unchanged for siblings.
    return [[max(old,row[i]+w+M[j][b]) for b,old in enumerate(row)] for row in M]

def _ways(i,j,dims,s):
    for axis in (0,1):
        k=1-axis
        if s>min(dims[i][k],dims[j][k]):
            continue
        for a,b in ((i,j),(j,i)):
            span=dims[a][axis]
            edges=[(axis,a,b,span)]
            if s:
                edges.extend(((axis,b,a,-span),(k,b,a,s-dims[a][k]),(k,a,b,s-dims[b][k])))
            yield edges

def _branch(mats,remaining):
    # Remove already guaranteed constraints; branch first on fewest choices.
    best=None
    todo=[]
    for choices in remaining:
        possible=[]
        for edges in choices:
            if all(mats[k][i][j]>=w for k,i,j,w in edges):
                break
            if all(mats[k][j][i]+w<=0 for k,i,j,w in edges):
                possible.append(edges)
        else:
            if not possible:
                return
            if best is None or len(possible)<len(best):
                if best is not None:
                    todo.append(best)
                best=possible
            else:
                todo.append(possible)
    if best is None:
        yield None
        return
    for edges in best:
        next_mats=list(mats)
        for k,i,j,w in edges:
            next_mats[k]=_add(next_mats[k],i,j,w)
            if next_mats[k] is None:
                break
        else:
            yield next_mats,todo

def _diverse(pool,contacts,limit):
    # Favor differences in relative placement rather than simply translating
    # an identical constellation. This is not an architectural quality score.
    if len(pool)<=limit:
        return pool
    def signature(entry):
        rooms=entry["rooms_mm"]
        relations=[]
        required=[]
        for a,b in combinations(sorted(rooms),2):
            x,y,w,h=rooms[a]
            u,v,s,t=rooms[b]
            rel=(int(x+w<=u)-int(u+s<=x),int(y+h<=v)-int(v+t<=y))
            relations.append(rel)
            if (a,b) in contacts:
                required.append(rel)
        return required,relations,[r[2:] for r in rooms.values()],[v for r in rooms.values() for v in r[:2]]
    def distance(a,b):
        return tuple(sum(x!=y for x,y in zip(a[i],b[i])) for i in range(3))+(
            sum(abs(x-y) for x,y in zip(a[3],b[3])),)
    features=[signature(entry) for entry in pool]
    taken=[0]
    while len(taken)<limit:
        taken.append(max((i for i in range(len(pool)) if i not in taken),
                         key=lambda i:min(distance(features[i],features[j]) for j in taken)))
    return [pool[i] for i in taken]

def plan(spec,*,limit=3,node_budget=MAX_NODES):
    """Return up to limit distinct exact placements; never mutate the input."""
    _require(type(limit) is int and 2<=limit<=6,"Request 2 to 6 alternatives.")
    _require(type(node_budget) is int and 1<=node_budget<=MAX_NODES,"Invalid node budget.")
    W,H,rooms,obs,contacts=_parse(spec)
    names=sorted(rooms)+sorted(obs)
    indexes={k:i for i,k in enumerate(names,1)}
    area=sum(v[0][0]*v[0][1] for v in rooms.values())+sum(w*h for _,_,w,h in obs.values())
    seen=set()
    results=[]
    count=0
    sample_until=None
    def report(stop):
        return dict(status="feasible" if results else ("undetermined" if stop=="budget" else "no_fit"),
                    stop=stop,nodes=count,unit="mm",interior_mm=[W,H],
                    keepouts_mm={k:list(obs[k]) for k in sorted(obs)},alternatives=_diverse(results,contacts,limit))
    if area>W*H:
        return report("area")
    for rotation in product(*(rooms[k] for k in sorted(rooms))):
        if any(w>W or h>H for w,h in rotation):
            continue
        dims=[(0,0),*rotation,*(obs[k][2:] for k in sorted(obs))]
        matrices=[_bounds([(0,0)]+[(0,extent-r[axis]) for r in rotation]+
                          [(obs[k][axis],)*2 for k in sorted(obs)])
                  for axis,extent in enumerate((W,H))]
        constraints=[list(_ways(indexes[a],indexes[b],dims,contacts.get((a,b),0)))
                     for a,b in combinations(names,2) if a in rooms]
        stack=[(matrices,constraints)]
        while stack:
            if sample_until is not None and count>=sample_until:
                return report("limit")
            if count>=node_budget:
                return report("budget")
            mats,remaining=stack.pop()
            count+=1
            children=list(_branch(mats,remaining))
            if children!=[None]:
                stack.extend(reversed(children))
                continue
            # Both tight extrema are feasible, independently in X and Y.
            for sx,sy in ((0,0),(1,1),(1,0),(0,1)):
                boxes={}
                for k,i in indexes.items():
                    x=-mats[0][i][0] if sx else mats[0][0][i]
                    y=-mats[1][i][0] if sy else mats[1][0][i]
                    boxes[k]=(x,y,*dims[i])
                key=tuple(boxes.values())
                if key in seen:
                    continue
                seen.add(key)
                links=_verify(boxes,rooms,obs,contacts,W,H)
                results.append(dict(rooms_mm={k:list(boxes[k]) for k in sorted(rooms)},
                                    shared_edges=links,unused_area_mm2=W*H-area))
                if len(results)==limit:
                    sample_until=count+96
                if len(results)>=limit*8:
                    return report("limit")
    return report("limit" if len(results)>limit else "exhausted")
