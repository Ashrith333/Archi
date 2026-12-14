"""Pure transformation of an ALREADY verified locked post-shift head.

The caller must verify V14 host ancestry and stored manifest, not trust a supplied
record. No networking, disk access, user code, token handling or CAD output.
"""
import hashlib
import json
import re
from copy import deepcopy
from decimal import Decimal

from intake import InputError
from v4_host_shift import inspect, TYPE as SHIFT

PAIR="v4_door_pair"
START=r"(?:please +)?(?:move|shift) +"
DOOR=r"(?:(?:doorway|door|opening) +)?(D[0-9]{1,4}) +"
DIST=r"(?:by +)?([0-9]{1,5}(?:\.[0-9]{1,3})?) *(mm|cm|m) +(east|west|north|south)"
FLAGS=re.ASCII|re.I
BOTH=re.compile(START+DOOR+DIST+r" +and +(?:(?:move|shift) +)?"+DOOR+DIST+r"\.?",FLAGS)
DIRECTION={"east":("x",1),"west":("x",-1),"north":("y",1),"south":("y",-1)}


def require(ok, why):
    if not ok:
        raise InputError(why)


def packed(value):
    return json.dumps(value,sort_keys=True,allow_nan=False,separators=(",",":")).encode()


def digest(value):
    return hashlib.sha256(packed(value)).hexdigest()


def _mm(raw,unit,direction):
    value=Decimal(raw)*{"mm":1,"cm":10,"m":1000}[unit.lower()]
    require(0<value<=5000 and int(value)==value,"Use a positive whole millimetre distance up to 5 m.")
    axis,sign=DIRECTION[direction.lower()]
    return axis,int(value)*sign


def parse(text):
    """Strict full-match. No partially consumed instruction can be approved."""
    require(type(text) is str and len(text)<=200 and text.isascii() and text.isprintable(),
            "Use one short instruction on a single line.")
    line=text.strip()
    if m:=BOTH.fullmatch(line):
        x,a,u,r,y,b,v,s=m.groups()
        require(x.upper()!=y.upper(),"Name two distinct interior doorways.")
        return [(x.upper(),*_mm(a,u,r)),(y.upper(),*_mm(b,v,s))]
    raise InputError("Specify two attached doorway marks, distances and directions in one sentence.")


def requested(text):
    """Route only explicit paired moves; never consume the single-door grammar."""
    return bool(re.match(START+DOOR,text.strip(),FLAGS) and re.search(r"\band\b",text,FLAGS))


def _parts(model):
    try:
        return inspect(model)
    except (ValueError,TypeError,KeyError,IndexError,OverflowError) as exc:
        raise InputError("Doorways must clear the junction and leave full jambs and lintels.") from exc


def _base(head):
    require(type(head["revision"]) is int and head["policy"]=={"exterior_locked":True}
            and head["policy"]["exterior_locked"] is True
            and head["source"]["kind"]=="dxf" and head["source"]["dxf"]["profile"]=="ARCHI ENVELOPE V4",
            "Requires a locked Envelope V4 project.")
    prev=head["operation"]
    require(prev.get("origin")=="chat","Use the verified partition shift.")
    require(prev["type"]==SHIFT and head["revision"]==5,
            "Review both doorways immediately after the saved revision 5 partition shift.")
    return _parts(head["model"])


def ordered_request(op):
    """Typed checksum for accidental reorder, not historic approval evidence."""
    return digest(["archi-door-ordered-v1",op["type"],op["base_sha256"],
                   op["base_revision"],op.get("ordinal"),op["steps"]])


def _project(head,requests):
    main,branch=_base(head)
    result=deepcopy(head["model"])
    parts={p["doorway"]["id"]:p for p in result["partitions"]}
    require(len(requests)==2 and set(t[0] for t in requests)==set(parts),
            "Name both attached interior doorways. The exterior stays fixed.")
    steps=[]
    layers={}
    for mark,axis,delta in requests:
        p=parts[mark]
        require(type(delta) is int and 0<abs(delta)<=5000 and axis==p["axis"],
                f"{mark} must move along its own partition in whole millimetres.")
        door=p["doorway"]
        start=door["center"]
        stop=start+delta
        if p["id"]==main["id"]:
            # Even if both endpoints clear the branch, no sweeping over its contact band.
            lo=min(start,stop)-door["width"]/2
            hi=max(start,stop)+door["width"]/2
            mid,half=branch["centerline"],branch["thickness"]/2
            require(hi<mid-half or lo>mid+half,"The move would cross the attached partition.")
        steps.append(dict(partition_id=p["id"],opening=mark,axis=axis,delta_mm=delta,
                          from_mm=start,to_mm=stop))
        door["center"]=stop
        exchange=int(min(abs(delta),door["width"])*p["thickness"]*door["height"])
        layers["partition_"+p["id"].lower()]=dict(added_mm3=exchange,removed_mm3=exchange)
    _parts(result)
    op=dict(type=PAIR,origin="chat",schema=1,base_revision=head["revision"],
            base_sha256=digest(head),steps=steps)
    op["request_sha256"]=ordered_request(op)
    return dict(operation=op,model=result,layers=layers)


def propose(verified_head,text):
    return _project(verified_head,parse(text))


def replay(verified_parent,stored):
    """Archive guard: compare entire typed successor, not just operation name.
    Assumes immutable source and registry, and export_all's 7-solid check shape.
    No NEW archive can be used as a parent until checked against its own parent.
    """
    try:
        op=stored["operation"]
        require(op["type"]==PAIR and type(op["steps"]) is list and len(op["steps"])==2,
                "Expected both attached doorway moves.")
        req=[(s["opening"],s["axis"],s["delta_mm"]) for s in op["steps"]]
        candidate=_project(verified_parent,req)
        checks=stored["checks"]
        volume=checks["volume_mm3"]
        require(type(volume) is float and abs(volume-verified_parent["checks"]["volume_mm3"])<0.01,
                "A doorway translation must preserve wall volume.")
        expected=dict(verified_parent,revision=verified_parent["revision"]+1,model=candidate["model"],
                      operation=candidate["operation"],checks=dict(solids=7,volume_mm3=volume))
        require(packed(stored)==packed(expected),"The saved edit does not replay exactly.")
        return expected
    except (KeyError,IndexError,TypeError,ValueError,OverflowError,AttributeError,RecursionError) as exc:
        raise InputError("Invalid saved doorway pair.") from exc


def check_delta(proposal,delta):
    """Check all seven measured layers, not just total volume conservation."""
    import math
    steps=proposal["operation"]["steps"]
    names=["partition_"+s["partition_id"].lower() for s in steps]
    expected=proposal["layers"]
    shell={"south","north","west","east","slab"}
    require(len(set(names))==2 and set(names)==expected.keys()
            and len({s["opening"] for s in steps})==2 and len(delta["layers"])==7,
            "Invalid doorway comparison.")
    rows={r["layer"]:dict(r,method=delta["method"]) for r in delta["layers"]}
    require(rows.keys()==shell|set(names),"Expected exactly seven distinct CAD layers.")
    for name,row in rows.items():
        edited=name in expected
        values=expected[name] if edited else dict(added_mm3=0,removed_mm3=0)
        tol=row["tolerance_mm3"]
        require(0<tol<=0.01 and row["status"]==("modified" if edited else "unchanged")
                and abs(row["net_mm3"])<=tol
                and all(math.isclose(row[k],v,rel_tol=0,abs_tol=tol) for k,v in values.items()),
                "CAD changes disagree with the reviewed doorway positions or protected exterior.")
    return [rows[name] for name in names]
