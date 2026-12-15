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


CENTER="v4_door_center"
RECENTER="v4_door_recenter"
OFFSET="v4_door_offset"
NEXT=(RECENTER,OFFSET)
TYPED=(PAIR,CENTER,*NEXT)
MAX_FOLLOWUP=15
LIMIT="Reviewed doorway follow-ups stop at revision 15, including context revisions. Nothing was saved."
_POLITE=r"(?:(?:can|could|would) you )?(?:please )?"
_HOST=r"(?:the )?(?:(?:partition|divider) (P[0-9]{1,4})|(east-west|north-south|spanning|branch|shorter|longer) (?:partition|divider))"
_DOOR=r"(?:the )?(?:doorway|door)"
_CENTER_PATTERNS=tuple(re.compile(_POLITE+expr+r"[.?]?",FLAGS) for expr in (
    r"cent(?:er|re) "+_DOOR+r" (?:on|in) "+_HOST,
    r"(?:put|place|move) "+_DOOR+r" (?:in|at|to) the (?:middle|cent(?:er|re)) of "+_HOST,
    r"(?:put|place|move) (?:"+_DOOR+r" )?(D[0-9]{1,4}) (?:in|at|to) the (?:middle|cent(?:er|re)) of its (?:wall|partition|divider)",
    r"cent(?:er|re) (?:"+_DOOR+r" )?(D[0-9]{1,4})",
))


_HOST_OFFSET=re.compile(
    _POLITE+r"(?:move|shift) "+_DOOR+r" (?:on|in) "+_HOST+
    rf" +(?:by +)?([0-9]{{1,5}}(?:\.[0-9]{{1,3}})?) *(mm|cm|m) +"
    r"(?:to the +)?(east|west|north|south)[.?]?",FLAGS)


def host_offset_request(text):
    """Recognize one described host and an exact displacement, never a partial command."""
    if type(text) is str and len(text)<=200 and text.isascii() and text.isprintable():
        if match:=_HOST_OFFSET.fullmatch(text.strip()):
            mark,description,value,unit,direction=match.groups()
            return (mark or description).lower(),value,unit,direction
    return None


def center_request(text):
    """One complete command. Never infer from selection or previous clause order."""
    if type(text) is str and len(text)<=200 and text.isascii() and text.isprintable():
        for rule in _CENTER_PATTERNS:
            if m:=rule.fullmatch(text.strip()):
                return next(value.lower() for value in m.groups() if value)
    # Reserve explicit centering language so extra clauses can never fall
    # through to a different editing grammar. Do not consume "centerline".
    if (type(text) is str and re.match(_POLITE+r"(?:cent(?:er|re)|put|move|place|shift)\b",text.strip(),FLAGS)
            and re.search(r"\b(?:cent(?:er|re)|middle)\b",text,FLAGS)
            and re.search(r"\b(?:D[0-9]+|door(?:way)?s?|it)\b",text,FLAGS)):
        raise InputError("Name just one interior doorway, for example Center D65.")
    return None


def center(head,target):
    """Only after project_library has replayed the locked R6 pair in full."""
    op=head["operation"]
    require(type(head["revision"]) is int and head["revision"]==6
            and head["policy"].get("exterior_locked") is True
            and head["source"]["kind"]=="dxf" and head["source"]["dxf"]["profile"]=="ARCHI ENVELOPE V4"
            and op["type"]==PAIR and op["request_sha256"]==ordered_request(op),
            "Center one interior doorway after the saved pair in revision 6.")
    return _single(head,target,CENTER)


def anchored(head,read_verified):
    """Route only. A true result requires strict ancestry review, never authorizes.
    read_verified must open through project_library with source provenance.
    """
    if head["revision"]<7 or head["source"]["kind"]!="dxf" or not any(
            p.get("topology")=="branch" for p in head["model"].get("partitions",[])):
        return False
    anchor=read_verified(7)
    if anchor["operation"]["type"]!=CENTER:
        return False
    require(anchor["id"]==head["id"] and anchor["revision"]==7
            and anchor["current_revision"]==head["revision"]
            and anchor["policy"].get("exterior_locked") is True
            and anchor["source"]["kind"]=="dxf" and anchor["source"]["dxf"]["profile"]=="ARCHI ENVELOPE V4",
            "Cannot verify this project's saved midpoint. Reload before editing.")
    return True


def check_tail_tag(revision,tag):
    require(tag in ((CENTER,) if revision==7 else (*NEXT,"design_context_update")),
            "Follow-ups require the locked midpoint and only reviewed door or brief edits.")


def continue_request(prior,line):
    from intent import parse_chat_move
    if target:=center_request(line):
        return followup(prior,target)
    require(type(line) is str and line.isascii() and line.isprintable(),"Use a single-line doorway move.")
    if described:=host_offset_request(line):
        target,value,unit,direction=described
        axis,delta=_mm(value,unit,direction)
        part=_selected_part(_parts(prior["model"]),target)
        require(part["axis"]==axis,"Move the doorway along the named divider, not across it.")
        return followup(prior,part["doorway"]["id"].lower(),delta)
    mark,delta,part=parse_chat_move(line,prior["model"],prior["operation"])
    require(part is not None and delta.is_integer(),"Name one interior doorway and move it by whole millimetres.")
    return followup(prior,mark.lower(),int(delta))


def followup(head, target, delta=None):
    """Caller must have verified every row from import through current R7+."""
    n=head["revision"]
    require(type(n) is int and 7<=n<MAX_FOLLOWUP,LIMIT)
    check_tail_tag(n,head["operation"]["type"])
    require(head["policy"]==dict(exterior_locked=True) and head["policy"]["exterior_locked"] is True
            and head["source"]["kind"]=="dxf" and head["source"]["dxf"]["profile"]=="ARCHI ENVELOPE V4",
            "Continue only from the verified locked doorway history.")
    if delta is not None:
        require(type(delta) is int and 0<abs(delta)<=5000 and re.fullmatch(r"d[0-9]{1,4}",target),
                "Name one interior doorway and use a whole millimetre distance up to 5 m.")
    return _single(head,target,RECENTER if delta is None else OFFSET,delta)


def _selected_part(parts,target):
    main,branch=parts
    def matches(p):
        length=p["end"]-p["start"]
        other=branch if p is main else main
        if target=="shorter":return length<other["end"]-other["start"]
        if target=="longer":return length>other["end"]-other["start"]
        return target in (p["id"].lower(),p["doorway"]["id"].lower(),p["topology"],
                          "east-west" if p["axis"]=="x" else "north-south")
    choices=[p for p in parts if matches(p)]
    require(len(choices)==1,"Name one interior door or partition, for example Center D65.")
    return choices[0]


def _single(head,target,kind,delta=None):
    main,branch=parts=_parts(head["model"])
    p=_selected_part(parts,target)
    door=p["doorway"]
    start=door["center"]
    stop=(p["start"]+p["end"])/2 if delta is None else float(start+delta)
    require(stop.is_integer(),"The midpoint falls between whole millimetres. No rounding was applied.")
    require(stop!=start,"This doorway is already centered.")
    require(abs(stop-start)<=5000,"The midpoint is more than 5 m away.")
    if p is main:
        lo=min(start,stop)-door["width"]/2
        hi=max(start,stop)+door["width"]/2
        mid,half=branch["centerline"],branch["thickness"]/2
        require(hi<mid-half or lo>mid+half,"The movement would cross the attached partition.")
    result=deepcopy(head["model"])
    next(q for q in result["partitions"] if q["id"]==p["id"])["doorway"]["center"]=stop
    _parts(result)
    step=dict(partition_id=p["id"],opening=door["id"],axis=p["axis"],from_mm=start,
              to_mm=stop,delta_mm=int(stop-start))
    op=dict(type=kind,origin="chat",schema=1,base_revision=head["revision"],base_sha256=digest(head),steps=[step])
    op["request_sha256"]=ordered_request(op)
    exchange=int(min(abs(stop-start),door["width"])*p["thickness"]*door["height"])
    layers={"partition_"+p["id"].lower():dict(added_mm3=exchange,removed_mm3=exchange)}
    return dict(operation=op,model=result,layers=layers)


def replay(verified_parent,stored):
    """Archive guard: compare entire typed successor, not just operation name.
    Assumes immutable source and registry, and export_all's 7-solid check shape.
    No NEW archive can be used as a parent until checked against its own parent.
    """
    try:
        op=stored["operation"]
        if op["type"] in NEXT:
            require(type(op["steps"]) is list and len(op["steps"])==1,"Expected one doorway.")
            step=op["steps"][0]
            candidate=followup(verified_parent,step["opening"].lower(),
                               step["delta_mm"] if op["type"]==OFFSET else None)
        elif op["type"]==CENTER:
            require(type(op["steps"]) is list and len(op["steps"])==1,"Expected one centered doorway.")
            candidate=center(verified_parent,op["steps"][0]["opening"].lower())
        else:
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
        raise InputError("Invalid saved doorway edit.") from exc


def check_delta(proposal,delta):
    """Check all seven measured layers, not just total volume conservation."""
    import math
    steps=proposal["operation"]["steps"]
    names=["partition_"+s["partition_id"].lower() for s in steps]
    expected=proposal["layers"]
    shell={"south","north","west","east","slab"}
    count=1 if proposal["operation"]["type"] in (CENTER,*NEXT) else 2
    require(len(steps)==len(set(names))==count and set(names)==expected.keys()
            and len({s["opening"] for s in steps})==count and len(delta["layers"])==7,
            "Invalid doorway comparison.")
    rows={r["layer"]:dict(r,method=delta["method"]) for r in delta["layers"]}
    if count==1:
        parts=_parts(proposal["model"])
        shell.update("partition_"+p["id"].lower() for p in parts)
    require(len(rows)==7 and rows.keys()==shell|set(names),"Expected exactly seven distinct CAD layers.")
    for name,row in rows.items():
        edited=name in expected
        values=expected[name] if edited else dict(added_mm3=0,removed_mm3=0)
        tol=row["tolerance_mm3"]
        require(0<tol<=0.01 and row["status"]==("modified" if edited else "unchanged")
                and abs(row["net_mm3"])<=tol
                and all(math.isclose(row[k],v,rel_tol=0,abs_tol=tol) for k,v in values.items()),
                "CAD changes disagree with the reviewed doorway positions or protected exterior.")
    return [rows[name] for name in names]

def replay_context(prior,row):
    """Exact geometry-preserving context write. Display names are not revisions."""
    from design_context import context_for
    context=context_for(row)
    require(context!=context_for(prior),"Context update has no changes.")
    volume=row["checks"]["volume_mm3"]
    require(type(volume) is float and abs(volume-prior["checks"]["volume_mm3"])<0.01,
            "A context edit cannot change model volume.")
    expected=dict(prior,revision=prior["revision"]+1,design_context=context,
                  operation={"type":"design_context_update"},checks=dict(solids=7,volume_mm3=volume))
    require(packed(expected)==packed(row),"Context changed project geometry or ownership.")
    return expected
