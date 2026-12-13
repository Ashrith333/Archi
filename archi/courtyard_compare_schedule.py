"""Read-only measured/derived schedules paired with a verified native revision diff."""
from __future__ import annotations

import math

from courtyard_interior import LAYER as SCREEN_LAYER, screen_rect
from courtyard_ring import validate_graph
from intake import InputError
from rules import policy_for


def _area(rect):
    a,b,A,B=rect
    return (A-a)*(B-b)


def _row(a,b):
    status=("added" if a is None else "removed" if b is None else
            "unchanged" if a==b else "modified")
    return {"before":a,"after":b,"status":status}


def _area_row(a,b):
    return {**_row(a,b),"delta_mm2":b["area_mm2"]-a["area_mm2"]}


def _rows(a,b):
    return [{"id":k,**_row(a.get(k),b.get(k))} for k in sorted(a.keys()|b.keys())]


def _rooms(model):
    screen=model.get("interior_screen")
    screen_area=_area(screen_rect(screen)) if screen else 0
    return {r["id"]:{"name":r["name"],"rect_mm":r["rect_mm"],"area_mm2":_area(r["rect_mm"]),
                    "screen_footprint_mm2": screen_area if screen and r["id"]==screen["room"] else 0}
            for r in model["rooms"]}


def _court(model):
    c=model["court"]
    rect=c["rect_mm"]
    a,b,A,B=rect
    return {"rect_mm":rect,"size_mm":[A-a,B-b],"center_mm":[(a+A)/2,(b+B)/2],
            "area_mm2":_area(rect),"open_to_sky":c["open_to_sky"]}


def _walk(model):
    walk=model["circulation"]
    bands={b["id"]:b["rect_mm"] for b in walk["bands"]}
    return {"bands":bands,"clear_width_mm":walk["clear_width_mm"],
            "area_mm2":math.fsum(_area(rect) for rect in bands.values()),"covered":walk["covered"]}


def _opening(hosts,*,kind,host,axis,station,width,height,sill,nodes):
    rect=hosts[host]
    perp=1 if axis=="x" else 0
    return {"kind":kind,"host":host,"axis":axis,"station_mm":station,
            "host_span_mm":[rect[perp],rect[perp+2]],"width_mm":width,"height_mm":height,
            "sill_mm":sill,"nodes":nodes}


def _openings(model):
    host_rects={r["id"]:r["rect_mm"] for r in model["walls"]}
    table={}
    for p in model["portals"]:
        ident=p["id"]
        lo,hi=p["station_mm"]
        kind=("exterior_entry" if ident=="portal_entry" else
              "room_to_room" if ident=="portal_room_link" else "room_to_walk")
        table[ident]=_opening(host_rects,kind=kind,host=p["host"],axis=p["axis"],
                              station=p["station_mm"],width=hi-lo,height=p["height_mm"],
                              sill=p["base_mm"],nodes=p["nodes"])
    framed={q["opening"] for q in model.get("window_assemblies",[])}
    glazed={q["opening"] for q in model.get("glazing",[])}
    for w in model.get("windows",[]):
        mark=w["id"]
        c,width=w["center_mm"],w["width_mm"]
        table[mark]={**_opening(host_rects,kind="window_aperture",host=w["host"],axis=w["axis"],
                                station=[c-width/2,c+width/2],width=width,height=w["height_mm"],
                                sill=w["sill_mm"],nodes=[]),
                     "framed":mark in framed,"glazed":mark in glazed}
    if (screen:=model.get("interior_screen")) and (d:=screen.get("passage")):
        host_rects[SCREEN_LAYER]=screen_rect(screen)
        c,w=d["station_mm"],d["width_mm"]
        table[d["id"]]=_opening(host_rects,kind="in_room_screen_passage",host=SCREEN_LAYER,axis=screen["axis"],
                               station=[c-w/2,c+w/2],width=w,height=d["height_mm"],sill=0,nodes=[])
    return table


def _adjacency(model):
    table={}
    for pair in model["circulation"]["connections"]:
        a,b=sorted(pair)
        table[f"{a}__{b}"]={"kind":"continuous_walk","nodes":[a,b]}
    for portal in model["portals"]:
        table[portal["id"]]={"kind":"direct_portal","nodes":sorted(portal["nodes"]),
                             "opening":portal["id"]}
    return table


def _policy(doc):
    rule=policy_for(doc)
    return {**rule,"layer_locks":rule.get("layer_locks",[])}


def _provenance(doc):
    source=doc["source"]
    authored=doc.get("authoring_provenance")
    return {
        "source_kind":source["kind"],
        "source_profile":authored["profile"] if authored else source.get("method"),
        "geometry_basis":"derived_from_saved_plan",
        "original_measured":(
            ["exterior footprint","court footprint and location","covered-walk outline","room footprints",
             "gross wall footprints","portal spans and host walls","imported window spans and host walls"] if authored else []
        ),
        "original_annotations":(
            ["finished floor datum","wall height","slab thickness","canopy height and thickness","door height",
             "room names","imported window heights and sills"] if authored else []
        ),
    }


def compare_schedule(first,second):
    if (first["id"]!=second["id"] or first["current_revision"]!=second["current_revision"]
            or first["source"]!=second["source"]):
        raise InputError("Decision schedule compares two committed revisions of the same project lineage only.")
    a,b=validate_graph(first["model"]),validate_graph(second["model"])
    rooms_a,rooms_b=_rooms(a),_rooms(b)
    if rooms_a.keys()!=rooms_b.keys():
        raise InputError("Decision schedule requires the same named room identities.")
    openings_a,openings_b=_openings(a),_openings(b)
    hosts={r["id"] for model in (a,b) for r in model["walls"]}
    if a.get("interior_screen") or b.get("interior_screen"):
        hosts.add(SCREEN_LAYER)
    walk_a,walk_b=_walk(a),_walk(b)
    return {
        "method":"canonical_courtyard_plan",
        "units":{"length":"mm","area":"mm2"},
        "rooms":[{"id":key,"name":rooms_b[key]["name"],**_area_row(rooms_a[key],rooms_b[key])}
                 for key in sorted(rooms_a)],
        "court":_area_row(_court(a),_court(b)),
        "walk":{**_area_row(walk_a,walk_b),
                "delta_clear_width_mm":walk_b["clear_width_mm"]-walk_a["clear_width_mm"]},
        "openings":_rows(openings_a,openings_b),
        "hosts":[{"id":key,
                  "before":sorted(k for k,v in openings_a.items() if v["host"]==key),
                  "after":sorted(k for k,v in openings_b.items() if v["host"]==key)}
                 for key in sorted(hosts)],
        "adjacency":_rows(_adjacency(a),_adjacency(b)),
        "locks":{"before":_policy(first),"after":_policy(second),"active_revision":first["current_revision"]},
        "provenance":{"before":_provenance(first),"after":_provenance(second)},
        "notes":[
            "Room area uses the saved inner-wall plan footprint. Freestanding screen footprint is separate and not deducted.",
            "Direct modeled links only. This is not a ventilation, capacity, egress, accessibility, code or survey assessment.",
            "Measured source descriptors concern the original import. Values shown here are derived from each current or archived saved plan.",
            "Lock columns describe their selected revisions. Only the latest saved revision governs a new edit.",
        ],
    }
