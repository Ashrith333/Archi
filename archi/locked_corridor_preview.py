"""Single-order three-room native preview. No registered topology or writer."""
from hashlib import sha256
from io import BytesIO
from itertools import combinations
from locked_layout_preview import capability as shell_capability, normal
from layout_v3_certificate import fields, need, sizes
from layout_alternatives import InvalidBrief
from corridor_study import preview as analyze

VERSION="corridor-single-order-v1"
MARKS=("D9002","D9003","D9004")
THICK=150
OPEN_W,OPEN_H=1000,2200
PATH_W,PATH_H=900,2100
JAMB=200
CUT=1000

def capability(head):
    base=shell_capability(head)
    if not base:return None
    m=normal(head["model"]);t=m["thickness"]
    doors=[o for o in m["openings"] if o["id"].startswith("D")]
    if (len(doors)!=1 or doors[0]["id"] not in base["entries"] or doors[0]["id"] in MARKS
        or doors[0]["wall"]!="south" or doors[0]["height"]<PATH_H or doors[0]["width"]<PATH_W
        or m["height"]<=OPEN_H):
        return None
    entry=doors[0]
    lane=2*(entry["center"]-t)
    width=m["length"]-2*t-lane-THICK
    total=m["depth"]-2*t-2*THICK
    if lane<PATH_W or width<PATH_W or total<3*(OPEN_W+2*JAMB):return None
    return dict(entry=entry["id"],corridor=lane,span=width,total=total,
                fingerprint=sha256((VERSION+":"+base["fingerprint"]).encode()).hexdigest())

def prepare(head,prior,body):
    fields(body,"revision fingerprint entry bays")
    cap=capability(head)
    need(cap and type(body["revision"]) is int and body["revision"]==2
         and body["fingerprint"]==cap["fingerprint"] and body["entry"]==cap["entry"],
         "Reopen the newly locked south-entry rectangular brief.")
    need(prior["revision"]==1 and prior["id"]==head["id"] and prior["operation"]["type"]=="import"
         and prior["source"]==head["source"] and prior["model"]==head["model"],
         "The saved shell no longer matches its original source.")
    rows=body["bays"]
    need(type(rows) is list and len(rows)==3,"Provide three measured bays in entry order.")
    rooms=[];doors=[]
    for i,row in enumerate(rows):
        fields(row,"id run station");sizes(row,"run station")
        rooms.append(dict(id=row["id"],width=cap["span"],run=row["run"]))
        doors.append(dict(id=MARKS[i],station=row["station"],width=OPEN_W,height=OPEN_H))
    need(doors[0]["station"]<doors[1]["station"]<doors[2]["station"],
         "Door stations must increase from the inside face of the entrance wall.")
    result=analyze(dict(unit="mm",revision=2,exterior_locked=True,model=normal(head["model"]),
        entry=cap["entry"],locked_solids=[],rooms=rooms,doors=doors,
        corridor=dict(side="left",width=cap["corridor"],spine=THICK,split=THICK,jamb=JAMB),
        access=dict(width=PATH_W,height=PATH_H)))
    order=[r["id"] for r in rooms]
    for row in result["refused"]:
        if row["order"]==order:raise InvalidBrief(row["reason"]+". No alternative was substituted.")
    selected,=[c for c in result["candidates"] if c["entry_order"]==order]
    return selected

def native(head,raw,candidate):
    import cadquery as cq
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from model import validate,solids,box
    from section_view import cut_section
    def common(a,b):
        op=BRepAlgoAPI_Common(a.wrapped,b.wrapped)
        need(op.IsDone(),"Could not check the native material.")
        return sum(s.Volume() for s in cq.Shape.cast(op.Shape()).Solids())
    def equal(a,b):
        need(abs(a-b)<.01,"Native corridor geometry does not match these measurements.")
    def key(s):
        b=s.BoundingBox()
        return tuple(round(getattr(b,k),5) for k in ("xmin","ymin","zmin","xmax","ymax","zmax"))
    def prism(bounds):
        x,y,z,X,Y,Z=bounds
        return box(x,y,z,X-x,Y-y,Z-z)
    m=head["model"];validate(m)
    def wall(r):
        x,y,X,Y=r
        return box(x,y,0,X-x,Y-y,m["height"])
    need(type(raw) is bytes and 0<len(raw)<=4*1024**2,"Unsupported stored shell.")
    reader=STEPControl_Reader()
    need(reader.ReadStream("shell.step",BytesIO(raw))==IFSelect_RetDone and reader.TransferRoots()==1,
         "Cannot reopen the stored STEP.")
    original=cq.Shape.cast(reader.OneShape()).Solids()
    indexed={key(s):s for s in original}
    need(len(indexed)==len(original)==5,"Exactly five stored source bodies required.")
    # Use the verified saved solids themselves, not substitute shell geometry.
    bodies={}
    for name,wanted in solids(m).items():
        actual=indexed.get(key(wanted))
        need(actual is not None and actual.isValid(),"Stored shell differs from its source.")
        v=common(actual,wanted)
        equal(v,actual.Volume());equal(v,wanted.Volume())
        bodies[name]=actual
    spine=wall(candidate["spine"])
    expected=spine.Volume()
    for row in candidate["openings"]:
        x,y,z,X,Y,Z=row["void"]
        spine=spine.cut(box(x-1,y,-1,X-x+2,Y-y,Z+1))
        expected-=(X-x)*(Y-y)*Z
    equal(spine.Volume(),expected)
    bodies["spine"]=spine
    for index,rect in enumerate(candidate["dividers"]):
        solid=wall(rect)
        equal(solid.Volume(),(rect[2]-rect[0])*THICK*m["height"])
        bodies["split"+str(index)]=solid
    need(len(bodies)==8 and all(s.isValid() and len(s.Solids())==1 and s.Volume()>0
                                for s in bodies.values()),"Invalid corridor bodies.")
    for a,b in combinations(bodies.values(),2):equal(common(a,b),0)
    def empty(p):
        equal(sum(common(p,s) for s in bodies.values()),0)
    trunk=prism(candidate["trunk"]);empty(trunk)
    for row in candidate["openings"]:
        branch=prism(candidate["branches"][row["room"]]);void=prism(row["void"])
        empty(branch);empty(void)
        equal(common(branch,trunk),PATH_W*PATH_W*PATH_H)
        equal(common(branch,void),THICK*PATH_W*PATH_H)
        equal(common(branch,wall(candidate["rooms"][row["room"]])),PATH_W*PATH_W*PATH_H)
    cut=cut_section(bodies,axis="z",coordinate_mm=CUT,revision=head["revision"])
    def measured(layer):
        rectangles=[]
        for r in cut["paths"]:
            need(r["closed"] and r["role"]=="outer","Unsupported cut.")
            if r["layer"]!=layer:continue
            xs,ys=zip(*r["points_mm"])
            a,b,c,d=min(xs),min(ys),max(xs),max(ys)
            need(set(zip(xs,ys))=={(a,b),(a,d),(c,b),(c,d)},"Unexpected divider contour.")
            rectangles.append([a,b,c,d])
        return sorted(rectangles)
    x,y,X,Y=candidate["spine"];runs=[]
    for row in candidate["openings"]:
        runs.append([x,y,X,row["void"][1]])
        y=row["void"][4]
    need(measured("spine")==runs+[[x,y,X,Y]],"Measured spine openings differ.")
    for index,r in enumerate(candidate["dividers"]):
        need(measured("split"+str(index))==[r],"Measured separator differs.")
    return [p["points_mm"] for p in cut["paths"]]

def review(root,pid,body):
    # Caller holds the project lock across verification.
    from project_library import read_project_revision,read_project_asset
    from intake import InputError
    try:
        head=read_project_revision(root,pid,include_provenance=True)
        prior=read_project_revision(root,pid,1,include_provenance=True)
        candidate=prepare(head,prior,body)
        outlines=native(head,read_project_asset(root,pid,2,"model.step"),candidate)
        need(read_project_revision(root,pid,include_provenance=True)==head,"Source changed; reopen the project.")
        return {"kind":VERSION,"id":pid,"revision":2,"fingerprint":body["fingerprint"],
                "native_verified":True,"committed":False,"cut_z_mm":CUT,"outlines":outlines,
                **{k:candidate[k] for k in ("rooms","entry_order","openings","trunk","branches")}}
    except InvalidBrief as exc:
        raise InputError(str(exc)) from exc
    except (RuntimeError,ValueError,TypeError,KeyError,OverflowError) as exc:
        raise InputError("Could not verify a three-bay preview for this source.") from exc
