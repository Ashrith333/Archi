"""Read only: comparison of two pinned saved five-room North snapshots."""
from math import isfinite

from courtyard_lineage import LineageError
from intake import InputError
from north_split_adapter import GRAPH,DIVIDER,json_bytes
from north_divider_move import ROOMS, DOORS, HOST

OUTSIDE=("outside_north","outside_south","outside_west","outside_east")


def need(ok):
    if not ok:
        raise InputError("The two saved North snapshots do not contain matching, verifiable recorded geometry.")


def rows(model,key):
    source=model[key]
    result={row["id"]:row for row in source}
    need(len(source)==len(result))
    return result


def numeric(data,count):
    return (type(data) is list and len(data)==count and
            all(type(v) in (int,float) and isfinite(v) and abs(v)<=1e7 for v in data))


def rect(row):
    r=row["rect_mm"]
    need(numeric(r,4) and r[0]<r[2] and r[1]<r[3])
    return r


def room(row):
    x,y,X,Y=rect(row)
    area=(X-x)*(Y-y)
    need(row["area_mm2"]==area and type(row["name"]) is str and bool(row["name"]))
    return {"clear_width_mm":X-x,"area_mm2":area}


def doorway(row,mark):
    station=row["station_mm"]
    need(numeric(station,2) and station[0]<station[1] and row["host"]==HOST and row["axis"]=="x"
         and row["nodes"]==[mark,"walk_north"])
    return station


def exterior(model):
    walls,portals=rows(model,"walls"),rows(model,"portals")
    outside={key for key in walls if key.startswith("outside_")}
    need(outside==set(OUTSIDE) and "portal_entry" in portals)
    entry=portals["portal_entry"]
    need(entry["host"] in outside and "outdoors" in entry["nodes"])
    for key in OUTSIDE:
        rect(walls[key])
    need(bool(model["panels"]) and bool(model["source_input"]["dimensions_mm"]))
    return [model["source_input"]["dimensions_mm"],model["source_input"]["entry_side"],
            [walls[key] for key in OUTSIDE],entry,model["panels"]]


def equivalent(a,b):
    return json_bytes(a)==json_bytes(b)


def compare(reader,pid,earlier,later):
    if not reader._split or earlier<reader._split:
        raise InputError("Compare from the first saved five-room North split, not a prior four-room revision.")
    try:
        a,b=(reader._at(n) for n in (earlier,later))
        need(all(r.schema==GRAPH and r.stage in ("split","divider-edit","door-edit")
                 and r.doc["id"]==pid and r.doc["revision"]==n and r.doc["policy"]=={"exterior_locked":True}
                 for r,n in ((a,earlier),(b,later))))
        old,new=(r.doc["model"] for r in (a,b))
        need(old["base"]==new["base"] and old["units"]==new["units"]=="mm")
        ar,br=(rows(m,"rooms") for m in (old,new))
        ap,bp=(rows(m,"portals") for m in (old,new))
        need(len(ar)==len(br)==5 and ar.keys()==br.keys() and ap.keys()==bp.keys())
        left,right=(rect(rows(m,"walls")[DIVIDER]) for m in (old,new))
        ax=(left[0]+left[2])/2; bx=(right[0]+right[2])/2
        need(left[1]==right[1] and left[3]==right[3] and left[2]-left[0]==right[2]-right[0])
        rooms=[]; portals=[]
        for room_id,door_id in zip(ROOMS,DOORS):
            old_room,new_room=ar[room_id],br[room_id]
            need(old_room["name"]==new_room["name"])
            before,after=room(old_room),room(new_room)
            rooms.append({"id":room_id,"name":old_room["name"],"before":before,"after":after})
            pa,pb=ap[door_id],bp[door_id]
            p,q=doorway(pa,room_id),doorway(pb,room_id)
            need(pa["height_mm"]==pb["height_mm"] and pa["base_mm"]==pb["base_mm"] and
                 p[1]-p[0]==q[1]-q[0])
            portals.append({"id":door_id,"room_id":room_id,"room_name":old_room["name"],
                            "before_station_mm":p,"after_station_mm":q,"delta_mm":q[0]-p[0]})
        for model in (old,new):
            rect(model["court"])
            need(model["court"]["open_to_sky"] is True and model["court"]["has_floor_slab"] is False)
        # Reopen only existing sealed assets, no CAD regeneration or writes.
        for n in (earlier,later):
            reader.asset(n,"plan-z1000.svg")
        return {"from_revision":earlier,"to_revision":later,"rooms":rooms,"doors":portals,
                "divider":{"id":DIVIDER,"from_center_mm":ax,"to_center_mm":bx,"delta_mm":bx-ax},
                "recorded":{"exterior_matches":equivalent(exterior(old),exterior(new)),
                            "court_matches":equivalent(old["court"],new["court"])},
                "links":[{"revision":n,"open_url":f"/?project={pid}&revision={n}",
                          "plan_url":f"/api/projects/{pid}/export/split-plan?revision={n}"}
                         for n in (earlier,later)]}
    except (LineageError,KeyError,TypeError,AttributeError,ValueError) as exc:
        if isinstance(exc,InputError):
            raise
        raise InputError("The two saved North snapshots cannot be verified.") from None
