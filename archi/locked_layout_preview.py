"""Opt-in two-room view. No writer, approval, generated files, or custom CAD input."""
from hashlib import sha256
from io import BytesIO
import json
from layout_v3_certificate import preview,validate_shell,need,fields,sizes
from layout_alternatives import InvalidBrief

def normal(model):
    if type(model) is float and model.is_integer():return int(model)
    if type(model) is list:return [normal(x) for x in model]
    if type(model) is dict:return {k:normal(v) for k,v in model.items()}
    return model

def capability(head):
    if (head.get("revision")!=2 or head.get("current_revision",2)!=2 or head.get("lineage_read_only")
        or head.get("operation",{}).get("type")!="rules_update"
        or head.get("operation",{}).get("exterior_locked") is not True
        or head.get("policy",{}).get("exterior_locked") is not True
        or head.get("source",{}).get("kind")!="brief"
        or head["source"].get("method")!="deterministic-written-brief-v1"):
        return None
    model=normal(head["model"])
    if "schema" in model:return None
    try:
        entries=[o["id"] for o in model["openings"] if o["base"]==0 and o["id"].startswith("D") and o["height"]>1000]
        if not entries:return None
        validate_shell(model,entries[0])
    except (InvalidBrief,KeyError,TypeError,AttributeError):
        return None
    binding=[head["id"],2,head["source"],model]
    digest=sha256(json.dumps(binding,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return {"entries":entries,"fingerprint":digest}

def prepare(head,prior,body):
    fields(body,"revision fingerprint entry first second first_depth second_depth thickness door_width door_height path_width path_height")
    cap=capability(head)
    need(cap and type(body["revision"]) is int and body["revision"]==2
         and body["fingerprint"]==cap["fingerprint"],"Reload the latest locked rectangular brief before comparing.")
    need(prior["id"]==head["id"] and prior["revision"]==1 and prior["operation"]["type"]=="import"
         and prior["model"]==head["model"] and prior["source"]==head["source"],
         "The first locked revision must preserve the original brief and model.")
    sizes(body,"first_depth second_depth thickness door_width door_height path_width path_height")
    need(body["entry"] in cap["entries"],"Select a saved threshold-free entry.")
    need(body["door_height"]>1000,"The opening must cross the 1,000 mm plan cut.")
    m=normal(head["model"])
    entry=next(o for o in m["openings"] if o["id"]==body["entry"])
    horizontal=entry["wall"] in ("north","south")
    span=m["length" if horizontal else "depth"]-2*m["thickness"]
    rooms=[]
    for k in ("first","second"):
        depth=body[k+"_depth"]
        rooms.append(dict(id=body[k],rotation="fixed",width=span if horizontal else depth,
                          height=depth if horizontal else span))
    return preview(dict(unit="mm",revision=2,model=m,exterior_locked=True,keepouts=[],rooms=rooms,
        entry=entry["id"],access=dict(width=body["path_width"],height=body["path_height"]),
        divider=dict(thickness=body["thickness"],door_width=body["door_width"],door_height=body["door_height"])))

def native(head,raw,body,study):
    import cadquery as cq
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from model import validate,solids,box
    from section_view import cut_section
    def common(a,b):
        op=BRepAlgoAPI_Common(a.wrapped,b.wrapped)
        need(op.IsDone(),"Native material check failed.")
        return sum(v.Volume() for v in cq.Shape.cast(op.Shape()).Solids())
    def bounds(s):
        b=s.BoundingBox()
        return tuple(round(getattr(b,a),5) for a in ("xmin","ymin","zmin","xmax","ymax","zmax"))
    need(type(raw) is bytes and 0<len(raw)<=4*1024**2,"Unsupported saved shell asset.")
    reader=STEPControl_Reader()
    need(reader.ReadStream("locked-brief.step",BytesIO(raw))==IFSelect_RetDone and reader.TransferRoots()==1,
         "The stored shell could not be reopened.")
    bodies=cq.Shape.cast(reader.OneShape()).Solids()
    saved={bounds(s):s for s in bodies}
    need(len(saved)==len(bodies)==5 and all(s.isValid() and s.Volume()>0 for s in bodies),
         "Expected exactly five valid shell solids.")
    validate(head["model"])
    initial=solids(head["model"])
    def match(original,other):
        v=common(original,other)
        need(abs(v-original.Volume())<.01 and abs(v-other.Volume())<.01,"Exterior material mismatch.")
    for name,shape in initial.items():
        need(bounds(shape) in saved,"The saved shell does not match the selected revision.")
        match(saved[bounds(shape)],shape)
    choices=[]
    for option in study["candidates"]:
        model=option["candidate_model"]
        need({k:v for k,v in model.items() if k!="partitions"}==head["model"],"Exterior changed.")
        validate(model)
        actual=solids(model)
        need(set(actual)==set(initial)|{"partition_p9001"},"Expected just one new divider.")
        divider=actual["partition_p9001"]
        for name,s in initial.items():
            match(s,actual[name])
            need(common(s,divider)<.01,"Divider overlaps the original shell.")
        x,y,z,X,Y,Z=option["clear_prism_xyzXYZ_mm"]
        prism=box(x,y,z,X-x,Y-y,Z-z)
        need(all(common(s,prism)<.01 for s in actual.values()),"Entry route is not clear.")
        cut=cut_section(actual,axis="z",coordinate_mm=1000,revision=head["revision"])
        part,=model["partitions"];door=part["doorway"]
        axis=0 if part["axis"]=="x" else 1
        spans=[]
        for row in cut["paths"]:
            need(row["closed"] and row["role"]=="outer","Unsupported native contour.")
            if row["layer"]=="partition_p9001":
                xy=row["points_mm"]
                spans.append([min(p[axis] for p in xy),max(p[axis] for p in xy)])
        need(sorted(spans)==[[part["start"],door["center"]-door["width"]/2],
                              [door["center"]+door["width"]/2,part["end"]]],"Could not verify the exact doorway.")
        choices.append({**{k:v for k,v in option.items() if k!="candidate_model"},
                        "divider":part,"outlines":[r["points_mm"] for r in cut["paths"]]})
    return dict(id=head["id"],revision=head["revision"],fingerprint=body["fingerprint"],entry=body["entry"],
        kind="locked-two-room-preview",committed=False,cut_z_mm=1000,native_verified=True,
        options=choices,refused=study["refused"])

def review(root,pid,body):
    # Existing app writer lock is held by the caller across all reads/geometry checks.
    from project_library import read_project_revision,read_project_asset
    from intake import InputError
    try:
        head=read_project_revision(root,pid,include_provenance=True)
        prior=read_project_revision(root,pid,1,include_provenance=True)
        study=prepare(head,prior,body)
        result=native(head,read_project_asset(root,pid,2,"model.step"),body,study)
        need(read_project_revision(root,pid,include_provenance=True)==head,"Source changed. Reopen the project.")
        return result
    except InvalidBrief as exc:
        raise InputError(str(exc)) from exc
    except (RuntimeError,ValueError,KeyError,TypeError,OverflowError) as exc:
        raise InputError("Cannot verify this locked two-room preview.") from exc
