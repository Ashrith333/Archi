"""Analytic-only, stateless candidate for the Archi V3 spanning graph."""
from copy import deepcopy
import re
from layout_alternatives import plan, InvalidBrief

class Refused(InvalidBrief):
    pass

def need(ok,why):
    if not ok:
        raise Refused(why)

def fields(obj,keys):
    need(type(obj) is dict and set(obj)==set(keys.split()),"Expected only: "+keys)

def sizes(record,keys):
    for k in keys.split():
        v=record[k]
        need(type(v) is int and (0 if k=="base" else 1)<=v<=100000,"Require exact whole mm: "+k)

def validate_shell(shell,entry_id):
    fields(shell,"length depth thickness height slab openings")
    sizes(shell,"length depth thickness height slab")
    L,D,t,H=(shell[k] for k in ("length","depth","thickness","height"))
    need(2*t<min(L,D),"Exterior wall consumes the clear interior.")
    openings=shell["openings"]
    need(type(openings) is list and 1<=len(openings)<=60,"Supply the exact exterior apertures.")
    seen=set()
    bands=[]
    entry=None
    for aperture in openings:
        fields(aperture,"id wall center width height base")
        sizes(aperture,"center width height base")
        key=aperture["id"]
        need(type(key) is str and re.fullmatch("[DW][0-9]{1,4}",key)
             and key not in seen and key!="D9001","Duplicate, reserved or unsupported opening mark.")
        seen.add(key)
        side=aperture["wall"]
        need(side in ("north","east","west","south"),"Unknown wall.")
        length=L if side in ("north","south") else D
        lo=aperture["center"]-aperture["width"]/2
        hi=aperture["center"]+aperture["width"]/2
        z=aperture["base"]; top=z+aperture["height"]
        need(t<lo<hi<length-t and 0<=z<top<H,"Existing aperture touches a corner or wall top.")
        for wall,a,b,c,d in bands:
            need(wall!=side or hi<a or lo>b or top<c or z>d,"Existing apertures touch or overlap.")
        bands.append((side,lo,hi,z,top))
        if key==entry_id:
            need(key.startswith("D") and z==0,"Select a threshold-free exterior door.")
            entry=aperture
    need(entry is not None,"Choose one existing exterior door by mark.")
    return entry,bands

def preview(request):
    """Calculate candidate 2-zone V3 graphs; never accept caller-supplied placements."""
    fields(request,"unit revision exterior_locked model rooms keepouts divider entry access")
    need(request["unit"]=="mm" and request["exterior_locked"] is True and
         type(request["revision"]) is int and request["revision"]>=1,"Locked mm source revision required.")
    need(request["keepouts"]==[],"No locked obstructions supported by this spanning profile.")
    shell=request["model"]
    entry,bands=validate_shell(shell,request["entry"])
    d=request["divider"];access=request["access"]
    fields(d,"thickness door_width door_height")
    fields(access,"width height")
    sizes(d,"thickness door_width door_height");sizes(access,"width height")
    L,D,t,H=(shell[k] for k in ("length","depth","thickness","height"))
    horizontal=entry["wall"] in ("south","north")
    axis="x" if horizontal else "y"
    cross=0 if horizontal else 1
    along=1-cross
    dims=(L-2*t,D-2*t)
    span=dims[cross]
    path_width=access["width"]
    need(path_width<=min(entry["width"],d["door_width"]) and
         access["height"]<=min(entry["height"],d["door_height"]) and d["door_height"]<H,
         "Both apertures must admit the requested clear prism and retain a lintel.")
    center=entry["center"]
    a=center-d["door_width"]/2;b=center+d["door_width"]/2
    need(t<a<b<t+span,"Partition door must leave both jambs.")
    rooms=request["rooms"]
    need(type(rooms) is list and len(rooms)==2,"Only two full-span clear rectangular rooms.")
    for room in rooms:
        fields(room,"id width height rotation")
        sizes(room,"width height")
        need(type(room["id"]) is str and room["id"].lower()!="reservedwall" and
             room["rotation"]=="fixed","Fixed room orientation and nonreserved IDs required.")
        clear=room["width"],room["height"]
        need(clear[cross]==span and clear[along]>=path_width,"Need full-span rooms with a clear landing.")
    thick=d["thickness"]
    need(sum(r[("width","height")[along]] for r in rooms)+thick==dims[along],
         "Clear depths plus explicit wall thickness must exactly fill the unchanged shell.")
    # Dedicated solver slot, not a room and never a locked keepout. No resizing.
    wall=dict(id="ReservedWall",rotation="fixed",width=span if horizontal else thick,
              height=thick if horizontal else span)
    spec=dict(unit="mm",interior=dict(width=dims[0],height=dims[1]),rooms=rooms+[wall],keepouts=[],
              adjacency=[dict(a=r["id"],b=wall["id"],min_shared=span) for r in rooms])
    layouts=plan(spec,limit=6)
    need(layouts["status"]=="feasible" and layouts["stop"]=="exhausted",
         "Could not certify the complete spanning alternatives.")
    candidates=[];refused=[]
    for option in layouts["alternatives"]:
        boxes=option["rooms_mm"]
        row=boxes[wall["id"]]
        lo=t+row[along];hi=lo+thick
        ordering=sorted((r["id"] for r in rooms),key=lambda k:boxes[k][along],
                        reverse=entry["wall"] in ("north","east"))
        hosts=("west","east") if horizontal else ("south","north")
        if any(side in hosts and lo<=right and left<=hi for side,left,right,_,_ in bands):
            refused.append(dict(entry_order=ordering,reason="divider intersects projected exterior aperture"))
            continue
        part=dict(id="P9001",axis=axis,start=t,end=t+span,centerline=(lo+hi)/2,
                  thickness=thick,height=H,topology="spanning",
                  doorway=dict(id="D9001",center=center,width=d["door_width"],height=d["door_height"]))
        world={key:[x+t,y+t,w,h] for key,(x,y,w,h) in boxes.items() if key!=wall["id"]}
        # The only potential obstacles in this empty shell are the exterior and
        # one full-height span. Both apertures contain this entire cross-section.
        p=center-path_width/2;q=center+path_width/2
        near,far=((0,t+dims[along]) if entry["wall"] in ("south","west")
                  else (t,t*2+dims[along]))
        prism=[p,near,0,q,far,access["height"]] if horizontal else [near,p,0,far,q,access["height"]]
        candidates.append(dict(entry_order=ordering,room_rects_xywh_mm=world,
            reserved_wall_xywh_mm=[row[0]+t,row[1]+t,*row[2:]],
            clear_prism_xyzXYZ_mm=prism,candidate_model={**deepcopy(shell),"partitions":[part]}))
    need(candidates,"All divider positions collide with fixed exterior aperture bands.")
    return dict(scope="analytic_spanning_v3_only",revision=request["revision"],preview_only=True,
                native_verified=False,committed=False,candidates=candidates,refused=refused)
