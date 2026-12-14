"""Exact native STEP geometry for two registered, measured rectangular shell levels."""
from itertools import combinations
import io

import cadquery as cq
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer

MEASURED = {"profile":"measured_two_level_shell_v1", "units":"mm",
            "length_mm":11940, "depth_mm":8270, "wall_mm":187,
            "levels":[{"id":"L00","ffl_mm":0,"slab_mm":183,"wall_height_mm":2917},
                      {"id":"L01","ffl_mm":3121,"slab_mm":204,"wall_height_mm":2773}]}

def require_int(n,lo,hi):
    if type(n) is not int or not lo<=n<=hi:
        raise ValueError("Expected a measured integer millimetre value in profile bounds.")
    return n

def validate(m):
    if (not isinstance(m,dict) or set(m)!={"profile","units","length_mm","depth_mm","wall_mm","levels"}
        or m["profile"]!="measured_two_level_shell_v1" or m["units"]!="mm"):
        raise ValueError("Only explicitly tagged, already registered two-level manual shell evidence.")
    L,D,T=(require_int(m[k],a,b) for k,a,b in (("length_mm",1800,30000),("depth_mm",1800,30000),("wall_mm",80,500)))
    if min(L,D)-2*T < 1200: raise ValueError("No clear measured inside envelope.")
    rows=m["levels"]
    if not isinstance(rows,list) or len(rows)!=2: raise ValueError("Exactly two registered levels.")
    for row,mark in zip(rows,("L00","L01")):
        if not isinstance(row,dict) or set(row)!={"id","ffl_mm","slab_mm","wall_height_mm"} or row["id"]!=mark:
            raise ValueError("Malformed level or duplicate/unordered mark.")
        require_int(row["ffl_mm"],0,6000)
        require_int(row["slab_mm"],80,600)
        require_int(row["wall_height_mm"],2100,4000)
    a,b=rows
    if a["ffl_mm"]!=0 or b["ffl_mm"]-b["slab_mm"]!=a["wall_height_mm"]:
        raise ValueError("Ground FFL must be zero; upper slab underside must touch the lower measured wall top without overlap or gap.")
    return L,D,T,rows

def solids(m):
    L,D,T,rows=validate(m)
    parts={}
    for row in rows:
        tag,z,S,H = (row[k] for k in ("id","ffl_mm","slab_mm","wall_height_mm"))
        for name,(x,y,b,w,d,h) in {
            "slab":(0,0,z-S,L,D,S),
            "south":(0,0,z,L,T,H),"north":(0,D-T,z,L,T,H),
            "west":(0,T,z,T,D-2*T,H),"east":(L-T,T,z,T,D-2*T,H)
        }.items():
            parts[f"{tag}:{name}"] = cq.Solid.makeBox(w,d,h,cq.Vector(x,y,b))
    return parts

def step(parts):
    writer=STEPControl_Writer()
    for s in parts.values():
        if writer.Transfer(s.wrapped, STEPControl_AsIs)!=IFSelect_RetDone: raise RuntimeError("No STEP transfer")
    stream=io.BytesIO()
    if writer.WriteStream(stream)!=IFSelect_RetDone: raise RuntimeError("No STEP export")
    return stream.getvalue()

def readback(data):
    reader=STEPControl_Reader()
    if reader.ReadStream("measured-levels.step",io.BytesIO(data))!=IFSelect_RetDone: raise RuntimeError("No STEP readback")
    reader.SetSystemLengthUnit(1.)
    if reader.TransferRoots()!=10:
        raise RuntimeError("Native STEP did not restore the ten expected roots.")
    ex=TopExp_Explorer(reader.OneShape(),TopAbs_SOLID)
    result=[]
    while ex.More():
        result.append(cq.Shape.cast(ex.Current()))
        ex.Next()
    if len(result)!=10 or not all(BRepCheck_Analyzer(s.wrapped,True).IsValid() and s.Volume()>0 for s in result):
        raise RuntimeError("Native STEP readback did not produce ten valid solids.")
    return result

def verify(m):
    data=step(solids(m))
    shapes=readback(data)
    if len(shapes)!=10: raise AssertionError("Unexpected solid set.")
    if any(a.intersect(b).Volume()>=1e-5 for a,b in combinations(shapes,2)):
        raise AssertionError("Unexpected overlap.")
    occupied={}
    for s in shapes:
        b=s.BoundingBox()
        role="slab" if b.xlen>11000 and b.ylen>8000 else "wall"
        k=(role,round(b.zmin,6),round(b.zmax,6))
        occupied[k]=occupied.get(k,0)+s.Volume()
    # Explicit independent expected elevations and occupancy for the authored fixture, not generated shape bbox comparisons.
    expected={("slab",-183,0):18070115400,("wall",0,2917):21640242888,
              ("slab",2917,3121):20143735200,("wall",3121,5894):20571955272}
    if occupied.keys()!=expected.keys() or any(abs(v-expected[k])>=.01 for k,v in occupied.items()):
        raise AssertionError(occupied)
    return len(data),occupied

if __name__=="__main__":
    import copy
    for k,bad in (
        ("missing units",{"units":""}),("unknown importer input",{"stair":"inferred"}),
        ("same FFL",{"levels":[MEASURED["levels"][0],{**MEASURED["levels"][1],"ffl_mm":0}]}),
        ("slab overlap",{"levels":[MEASURED["levels"][0],{**MEASURED["levels"][1],"ffl_mm":3120}]}),
        ("floating upper slab",{"levels":[MEASURED["levels"][0],{**MEASURED["levels"][1],"ffl_mm":3122}]})
    ):
        try: validate({**MEASURED,**bad})
        except ValueError: pass
        else: raise AssertionError(k)
    print(verify(MEASURED))

