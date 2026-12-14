"""Verify ONLY the lab's synthetic sample_drawing PDF (not arbitrary projects).
Use FreeCAD Python and --receipt-root FOLDER --out NEW_EXTERNAL_FOLDER.
See capture_synthetic_opening_csv.py for data collection. No application imports.
"""
import argparse
import csv
from decimal import Decimal
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import tempfile

HEADER=("profile","project_ref","revision","source_kind","mark","host_wall",
        "station_datum","center_mm","jamb_min_mm","jamb_max_mm","width_mm",
        "base_above_ffl_mm","head_above_ffl_mm","height_mm")
# Directly specified by the two synthetic sheets, independent of app state.
SHELL={"south":(0,0,0,6400,180,2900),"north":(0,4220,0,6400,4400,2900),
       "west":(0,180,0,180,4220,2900),"east":(6220,180,0,6400,4220,2900),
       "slab":(0,0,-160,6400,4400,0)}
STAGES=(("R1-before",1),("R2",2),("R1-after",1))
TOL=0.01 # cubic millimetres
def require(ok,message):
    if not ok:raise ValueError(message)

def csv_rows(raw,pid,n):
    require(n in (1,2) and re.fullmatch("[a-f0-9]{32}",pid),"Unknown fixture revision or project")
    require(0<len(raw)<8192 and raw.count(b"\r\n")==3 and raw.endswith(b"\r\n"),"Expected one header and two complete rows")
    table=list(csv.reader(io.StringIO(raw.decode("utf-8"),newline=""),strict=True))
    require(len(table)==3 and tuple(table[0])==HEADER,"Wrong units, header, or number of rows")
    expected={"D01":("south","west_to_east",(1750 if n==1 else 2050),850,0,2050),
              "W01":("east","south_to_north",2200,1250,910,1050)}
    results={}
    for row in table[1:]:
        require(len(row)==len(HEADER),"Ambiguous row")
        require(row[:4]==["archi_exterior_openings_v1","project_"+pid,str(n),"pdf"],"Wrong revision or source profile")
        mark=row[4]
        require(mark in expected and mark not in results,"Unexpected, duplicate or ambiguous mark")
        wall,axis,c,w,b,h=expected[mark]
        require(row[5:7]==[wall,axis],"Wrong host or station datum")
        require(all(re.fullmatch(r"(0|[1-9][0-9]{0,6})(?:\.[0-9]{1,12})?",s) for s in row[7:]),"Non-canonical mm fields")
        vals=tuple(Decimal(v) for v in row[7:])
        require(vals==(c,c-w//2,c+w//2,w,b,b+h,h),"Wrong dimensions, substituted revision or unrecognized door model")
        results[mark]=tuple(map(int,vals))
    require(set(results)==set(expected),"Missing control opening")
    return results

def bound(s):
    b=s.BoundBox
    return tuple(round(v,5) for v in (b.XMin,b.YMin,b.ZMin,b.XMax,b.YMax,b.ZMax))

def box(bounds):
    x,y,z,X,Y,Z=bounds
    return Part.makeBox(X-x,Y-y,Z-z,FreeCAD.Vector(x,y,z))

def close(a,b):
    require(math.isfinite(a) and abs(a-b)<TOL,"Material mismatch: %r vs %r mm3"%(a,b))

def same(a,b):
    require(bound(a)==bound(b),"Envelope bounds differ")
    common=a.common(b).Volume
    close(a.Volume,common);close(b.Volume,common)

def void_at(host,wall,mark,fields):
    # Measure lost material from actual STEP first, before matching CSV.
    intact=box(SHELL[wall])
    void=intact.cut(host)
    require(void.isValid() and len(void.Solids)==1,"Missing or ambiguous full-depth opening: "+mark)
    limits=bound(void)
    same(void,box(limits))
    x,y,z,X,Y,Z=limits
    if mark=="D01":
        require((y,Y)==(0,180),"Door is not a through cut in south wall")
        lo,hi=x,X
        def strip(a,b,h,H):return box((a,0,h,b,180,H))
    else:
        require((x,X)==(6220,6400),"Window is not a through cut in east wall")
        lo,hi=y,Y
        def strip(a,b,h,H):return box((6220,a,h,6400,b,H))
    measured=((lo+hi)/2,lo,hi,hi-lo,z,Z,Z-z)
    require(measured==fields,"STEP host void disagrees with CSV: "+mark)
    close(host.common(box(limits)).Volume,0)
    same(host,intact.cut(box(limits)))
    bands=[strip(lo-5,lo,z,Z),strip(hi,hi+5,z,Z),strip(lo,hi,Z,Z+5)]
    if z>0:bands.append(strip(lo,hi,z-5,z))
    for band in bands:close(host.common(band).Volume,band.Volume)
    return {"host":wall,"bounds_mm":limits,"measured_mm":dict(zip(HEADER[7:],measured)),
            "jamb_head_sill_band_mm":5,"sill_probe":z>0}

def solids(s):
    if s.ShapeType=="Solid":
        require(s.isValid() and s.Volume>0,"Invalid solid")
        yield s
    else:
        require(s.ShapeType in ("Compound","CompSolid"),"Non-solid STEP leaf")
        children=s.childShapes()
        require(bool(children),"Empty assembly")
        for child in children:yield from solids(child)

def read_step(raw,stage,scratch,rows):
    require(raw.startswith(b"ISO-10303-21;") and b"END-ISO-10303-21;" in raw,"Not a complete STEP")
    units=re.findall(rb"\bLENGTH_UNIT\s*\(\s*\)[^;]*;",raw.upper())
    require(units and all(re.search(rb"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)",u) for u in units),"Not explicit mm STEP units")
    # File comes from the same in-memory bytes whose digest was checked.
    f=Path(scratch)/(stage+".step");f.write_bytes(raw)
    shape=Part.read(str(f))
    require(shape.isValid(),"Invalid STEP")
    parts=list(solids(shape))
    by_box={bound(s):s for s in parts}
    require(len(parts)==len(by_box)==5 and set(by_box)==set(SHELL.values()),"Not the five-solid plain PDF fixture")
    mapped={k:by_box[v] for k,v in SHELL.items()}
    for k in ("slab","north","west"):same(mapped[k],box(SHELL[k]))
    proof={mark:void_at(mapped[wall],wall,mark,rows[mark]) for mark,wall in (("D01","south"),("W01","east"))}
    return mapped,proof

def read_once(root,name,limit):
    path=root/name
    require(not path.is_symlink() and path.is_file() and 0<path.stat().st_size<=limit,"Missing or oversized regular input: "+name)
    return path.read_bytes()

def unique(pairs):
    require(len(dict(pairs))==len(pairs),"Duplicate manifest key")
    return dict(pairs)

def inputs(root):
    manifest=json.loads(read_once(root,"results.json",1024*1024),object_pairs_hook=unique)
    require(manifest.get("passed") is True and type(manifest.get("bytes")) is dict,"Incomplete collection")
    pid=manifest["id"]
    require(type(pid) is str and re.fullmatch("[a-f0-9]{32}",pid),"Invalid project id")
    data={};rows={};hashes={}
    for stage,n in STAGES:
        for ext,size in [("csv",8192),("step",32*1024*1024)]:
            name=stage+"."+ext
            data[name]=read_once(root,name,size)
            hashes[name]=hashlib.sha256(data[name]).hexdigest()
            require(manifest["bytes"].get(name)==hashes[name],"Receipt mismatch: "+name)
        rows[stage]=csv_rows(data[stage+".csv"],pid,n)
    for ext in (".csv",".step"):
        require(data["R1-before"+ext]==data["R1-after"+ext]!=data["R2"+ext],"R1 changed or R2 substituted "+ext)
    return pid,data,rows,hashes

def verify(root,out):
    global FreeCAD, Part
    pid,data,rows,hashes=inputs(root)
    require(not out.exists() and not out.is_symlink() and root not in out.parents,"Choose fresh output outside input")
    for d in out.parents:
        require(not ((d/".git").is_file() or (d/".git/HEAD").is_file() or (d/"archi/app.py").exists()),"Output inside checkout")
    out.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        for key in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","XDG_CACHE_HOME","XDG_STATE_HOME","XDG_CONFIG_HOME",
                    "XDG_DATA_HOME","TMPDIR","TEMP","TMP","FREECAD_USER_HOME"):
            os.environ[key]=scratch
        tempfile.tempdir=scratch
        import FreeCAD,Part
        checked={};proof={}
        for stage,n in STAGES:
            checked[stage],proof[stage]=read_step(data[stage+".step"],stage,scratch,rows[stage])
        one,two,old=(checked[name] for name,_ in STAGES)
        for k in SHELL:
            same(one[k],old[k])
            if k!="south":same(one[k],two[k])
        a,b=one["south"],two["south"]
        added=b.cut(a);removed=a.cut(b)
        for s,bounds in ((added,(1325,0,0,1625,180,2050)),(removed,(2175,0,0,2475,180,2050))):
            require(s.isValid() and len(s.Solids)==1,"Unexpected changed material")
            same(s,box(bounds));close(s.Volume,110700000)
        report={"result":"PASS","reader":"FreeCAD "+".".join(FreeCAD.Version()[:3]),"fixture":"sample_drawing PDF",
                "id":pid,"bytes":hashes,"R1_byte_identical":True,"units":"mm","D01_east_mm":300,
                "added_mm3":round(added.Volume,4),"removed_mm3":round(removed.Volume,4),
                "valid_solids_each":5,"volume_tolerance_mm3":TOL,"openings":proof}
        with (out/"readback.json").open("x") as stream:json.dump(report,stream,indent=2,allow_nan=False)
        print("PASS synthetic PDF: R1 bytes preserved, D01 +300 mm east, W01 fixed, 5 solids, STEP and CSV agree")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--receipt-root",required=True,type=Path);p.add_argument("--out",required=True,type=Path)
    a=p.parse_args()
    if a.out.is_symlink():p.error("Output must not be a link")
    verify(a.receipt_root.resolve(strict=True),a.out.resolve())
