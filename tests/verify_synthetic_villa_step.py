"""Read FreeCAD STEP evidence for the synthetic P76/D77 villa fixture ONLY.

Requires a Python installation with FreeCAD and Part. No application, browser,
network, customer drawing or other CAD format is used. Inputs are the two
browser runs' results.json and R1.step through R4.step in villa-desktop and
villa-touch. Output must be a new directory in an existing external scratch
folder, never in a repository, the checkout or the evidence source.
"""
import sys
sys.dont_write_bytecode = True
import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

def options():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--receipt-root",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args()
    root=args.receipt_root.resolve(strict=True)
    if not root.is_dir():p.error("--receipt-root is not a directory")
    for label in ("villa-desktop","villa-touch"):
        folder=root/label
        if folder.is_symlink() or not folder.is_dir():p.error("Missing regular input folder: "+label)
        for name in ("results.json","R1.step","R2.step","R3.step","R4.step"):
            src=folder/name
            if src.is_symlink() or not src.is_file():p.error("Missing regular evidence: "+str(src))
    if args.out.name in ("",".",".."):p.error("Choose a fresh named output directory")
    parent=args.out.parent.resolve(strict=True)
    dest=parent/args.out.name
    here=Path(__file__).resolve().parent
    project=next((d for d in (here,*here.parents) if (d/".git").is_file() or (d/".git"/"HEAD").is_file() or
                  ((d/"archi/app.py").exists() and (d/"tests").is_dir())),None)
    if dest.exists() or dest.is_symlink():p.error("--out must be fresh")
    if root in dest.parents or dest==root:p.error("Do not write to the evidence tree")
    if project and (dest==project or project in dest.parents):p.error("Do not write to the checkout")
    for d in dest.parents:
        if (d/".git").is_file() or (d/".git"/"HEAD").is_file() or ((d/"archi/app.py").exists() and (d/"tests").is_dir()):
            p.error("Choose a scratch folder outside a checkout")
    return root,dest

tolerance=0.01
shell={'south':(0,0,0,8400,185,3010),'north':(0,5715,0,8400,5900,3010),
       'west':(0,185,0,185,5715,3010),'east':(8215,185,0,8400,5715,3010),
       'slab':(0,0,-170,8400,5900,0)}
partition=(4637.5,914,0,4786.5,4087,2719)
def bound(s):
    b=s.BoundBox
    return tuple(round(x,5) for x in (b.XMin,b.YMin,b.ZMin,b.XMax,b.YMax,b.ZMax))
def box(bounds):
    x,y,z,X,Y,Z=bounds
    return Part.makeBox(X-x,Y-y,Z-z,FreeCAD.Vector(x,y,z))
def close(a,b):
    assert abs(a-b)<tolerance,(a,b)
def same(a,b):
    assert bound(a)==bound(b),(bound(a),bound(b))
    v=a.common(b).Volume
    close(a.Volume,v);close(b.Volume,v)
    return round(v,5)
def verify(base,device):
    folder=base/('villa-'+device)
    recorded=json.loads((folder/'results.json').read_text())
    assert recorded["passed"] and recorded["touch"]==(device=="touch")
    rows={};geom={}
    for n in range(1,5):
        f=folder/f'R{n}.step'
        h=hashlib.sha256(f.read_bytes()).hexdigest()
        assert h==recorded["bytes"][f.name]
        m=Part.read(str(f))
        assert m.isValid() and all(s.isValid() and s.Volume>0 for s in m.Solids)
        solids={bound(s):s for s in m.Solids}
        assert len(solids)==len(m.Solids)==(5 if n<3 else 6)
        assert set(solids)==set(shell.values())|({partition} if n>=3 else set())
        geom[n]=solids
        checks={k:same(geom[1][b],solids[b]) for k,b in shell.items()}
        row={"file":f.name,"sha256":h,"manifest_match":True,"valid_solids":len(solids),"unchanged_shell_vs_R1_common_mm3":checks}
        if n>=3:
            y=2134 if n==3 else 2309
            hole=(4637.5,y-423,0,4786.5,y+423,2117)
            expected=box(partition).cut(box(hole))
            p=solids[partition]
            same(p,expected)
            close(p.Volume,1018624345)
            close(p.common(box(hole)).Volume,0)
            row.update(partition_mm3=round(p.Volume,5),opening_box_mm=hole,center_y_mm=y)
        rows[n]=row
    a,b=geom[3][partition],geom[4][partition]
    strips={}
    for k,delta,y0,y1 in [('removed',a.cut(b),2557,2732),('added',b.cut(a),1711,1886)]:
        bounds=(4637.5,y0,0,4786.5,y1,2117)
        assert delta.isValid() and len(delta.Solids)==1
        volume=same(delta,box(bounds));close(delta.Volume,55200775)
        strips[k]={"mm3":volume,"bounds_mm":bound(delta),"valid_solids":1}
    close(a.Volume,b.Volume)
    data={"result":"PASS","reader":"FreeCAD "+'.'.join(FreeCAD.Version()[:3]),"source":folder.name,
          "cpu":sorted(os.sched_getaffinity(0)) if hasattr(os,"sched_getaffinity") else None,"tolerance_mm3":tolerance,"shell_bounds_mm":shell,
          "revisions":rows,"partition_bounds_mm":partition,"move_mm":[0,175,0],"strips":strips,"net_mm3":round(b.Volume-a.Volume,5)}
    return data

def main():
    global FreeCAD,Part
    if not __debug__:raise RuntimeError("Assertions required: do not use Python -O")
    base,out=options()
    out.mkdir(mode=0o700,parents=False,exist_ok=False)
    with TemporaryDirectory(dir=out,prefix=".freecad-") as scratch:
        # FreeCAD can initialize user preferences on import. Keep them private.
        for key in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","XDG_CACHE_HOME","XDG_STATE_HOME",
                    "XDG_CONFIG_HOME","XDG_DATA_HOME","TMPDIR","TEMP","TMP","FREECAD_USER_HOME"):
            os.environ[key]=scratch
        import tempfile
        tempfile.tempdir=scratch
        import FreeCAD,Part
        results={mode:verify(base,mode) for mode in ("desktop","touch")}
        for mode,data in results.items():
            with (out/(mode+".json")).open("x",encoding="utf-8") as f:
                json.dump(data,f,indent=2,allow_nan=False)
                f.write("\n")
            print(mode,data["result"],data["reader"],data["move_mm"],data["strips"],flush=True)

if __name__=="__main__":
    main()
