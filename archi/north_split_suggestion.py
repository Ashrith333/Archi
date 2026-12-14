"""Pure, unsaved equal-clear-area suggestion for the existing locked North split."""
from math import floor,ceil
from north_split_adapter import Refused,HOST,whole
from north_split_review import eligible,prepare,native_review

FIELDS={"objective","room_names","divider_thickness_mm","clear_door_width_mm","clear_door_head_mm"}

def integer_center(low,high):
    lo,hi=ceil(low),floor(high)
    if lo>hi:raise Refused("No whole-mm doorway station fits this measured host side.")
    # Maximum spare clearance to the two constraints; west-biased tie break only.
    return (lo+hi)//2

def suggest(doc,request):
    if type(request) is not dict or request.keys()!=FIELDS or request["objective"]!="equal_clear_area":
        raise Refused("Explicitly request equal clear area and include both names, thickness, door width and head.")
    names=request["room_names"]
    if type(names) is not list or len(names)!=2 or not all(type(n) is str for n in names):
        raise Refused("Name both proposed rooms explicitly.")
    thickness,width,head=(request[k] for k in ("divider_thickness_mm","clear_door_width_mm","clear_door_head_mm"))
    if not whole(thickness,40,600) or not whole(width,600,2000) or not whole(head,1800):
        raise Refused("Use explicit bounded, positive whole millimetres for the new divider and both openings.")
    trusted=eligible(doc)
    if not trusted:raise Refused("Choose an eligible current locked centered four-room project.")
    base,fingerprint=trusted
    g=base["model"]; d=g["input"]["dimensions_mm"]
    if head>=d["canopy_underside"]:
        raise Refused("Door head must remain below the measured existing canopy underside.")
    x,y,X,Y=next(r["rect_mm"] for r in g["rooms"] if r["id"]=="room_north")
    p,_,P,_=next(w["rect_mm"] for w in g["circulation"]["bands"] if w["id"]=="walk_north")
    hx,_,HX,_=next(w["rect_mm"] for w in g["walls"] if w["id"]==HOST)
    midpoint=(x+X)/2
    for center in sorted({floor(midpoint),ceil(midpoint)},key=lambda a:(abs(a-midpoint),a)):
        a,b=center-thickness/2,center+thickness/2
        if not p+d["wall"]<a<b<P-d["wall"] or min(a-x,X-b,Y-y)<1200:
            continue
        bounds=[];rows=[]
        for name,(l,r) in zip(names,((x,a),(b,X))):
            lo=max(l,p,hx)+d["wall"]+width/2
            hi=min(r,P,HX)-d["wall"]-width/2
            if ceil(lo)>floor(hi):break
            station=integer_center(lo,hi)
            bounds.append([ceil(lo),floor(hi)])
            rows.append({"name":name,"door":{"center_mm":station,"clear_width_mm":width,
                                             "height_mm":head,"sill_mm":0}})
        if len(rows)!=2:continue
        draft={"revision":doc["revision"],"fingerprint":fingerprint,
               "divider":{"center_mm":center,"thickness_mm":thickness},"rooms":rows}
        verified,packet=prepare(doc,draft)
        report,shapes=native_review(verified,packet)
        rooms=report["graph"]["rooms"][-2:]
        diff=abs(rooms[0]["area_mm2"]-rooms[1]["area_mm2"])
        if diff>Y-y:raise Refused("The exact result failed the equal-area whole-mm rounding bound.")
        return {"draft":draft,"committed":False,"nominal_midpoint_mm":midpoint,
                "absolute_area_difference_mm2":diff,"door_center_bounds_mm":bounds,"review":report},shapes
    raise Refused("No equal-area suggestion fits both declared door openings and measured jamb/walk clearances.")


def proposal(root,pid,body,lock):
    """No signer, geometry persistence or edit authority is exposed here."""
    from intake import InputError
    from north_split_save import locked_head
    if type(body) is not dict or body.keys()!={"revision","fingerprint","request"}:
        raise InputError("Supply the exact current revision and equal-split inputs.")
    def check():
        head,checksum=locked_head(root,pid)
        state=eligible(head)
        if (not state or type(body["revision"]) is not int or body["revision"]!=head["revision"]
            or body["fingerprint"]!=state[1]):
            raise InputError("Select the latest eligible locked four-room North split.")
        return head,checksum
    with lock:
        head,checksum=check()
    try: result,_=suggest(head,body["request"])
    except Refused as exc: raise InputError(str(exc)) from None
    with lock:
        _,check_hash=check()
        if check_hash!=checksum:
            raise InputError("The split source changed. Reopen the latest project.")
    return {"kind":"north_split_equal_suggestion","committed":False,"project_id":pid,
            "draft":result["draft"],"rooms":result["review"]["graph"]["rooms"][-2:],
            "area_difference_mm2":result["absolute_area_difference_mm2"]}
