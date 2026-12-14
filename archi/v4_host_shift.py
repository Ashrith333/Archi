"""Detached arithmetic on an already validated current V4 model.

Geometry only. The caller owns revision, policy, source, replay and authorization.
"""
from copy import deepcopy
import re

TYPE = "v4_spanning_shift"

def check(ok, reason="Unsupported V4 projection"):
    if not ok: raise ValueError(reason)

def keys(row, fields):
    check(type(row) is dict and row.keys()==set(fields.split()))

def mark(s,fmt):
    check(type(s) is str and re.fullmatch(fmt,s))

def mm(row, fields):
    for k in fields.split():
        x=row[k]
        check(type(x) in (int,float) and 0<=x<=100000 and int(x)==x
              and (x>0 or k=="base"), "Expected whole mm")

def band(p,field="center"):
    half=p["width" if field=="center" else "thickness"]/2
    return p[field]-half,p[field]+half

def clear(a,b):
    return a[1]<b[0] or b[1]<a[0]

def inspect(m):
    keys(m,"length depth height thickness slab openings partitions")
    mm(m,"length depth height thickness slab")
    L,D,H,t=m["length"],m["depth"],m["height"],m["thickness"]
    check(2*t<min(L,D))
    parts=m["partitions"]
    check(type(parts) is list and len(parts)==2)
    roles={}
    ids=set()
    for p in parts:
        check(type(p) is dict and p.get("topology") in ("branch","spanning"))
        role=p["topology"]
        keys(p,"id topology axis start end centerline thickness height doorway"+(" host" if role=="branch" else ""))
        mm(p,"start end centerline thickness height")
        mark(p["id"],r"P[0-9]{1,4}")
        check(p["axis"] in ("x","y") and role not in roles and p["id"] not in ids)
        ids.add(p["id"])
        roles[role]=p
        door=p["doorway"]
        keys(door,"id center width height")
        mm(door,"center width height")
        mark(door["id"],r"D[0-9]{1,4}")
        check(door["id"] not in ids)
        ids.add(door["id"])
        a,b=band(door)
        check(p["start"]<a<b<p["end"] and door["height"]<p["height"]<=H,"Lost jamb or lintel")
    main,p=roles["spanning"],roles["branch"]
    check(p["host"]==main["id"] and p["axis"]!=main["axis"] and p["height"]<=main["height"])
    we,sn=("west","east"),("south","north")
    across,along,ends,sides=(L,D,we,sn) if main["axis"]=="x" else (D,L,sn,we)
    a,b=band(main,"centerline")
    check((main["start"],main["end"])==(t,across-t) and t<a<b<along-t)
    span=p["start"],p["end"]
    check(span in ((t,a),(b,along-t)),"Incorrect butt contacts")
    side=sides[0] if span==(t,a) else sides[1]
    obstacles=[band(main["doorway"])]
    check(type(m["openings"]) is list and len(m["openings"])<=60)
    for o in m["openings"]:
        keys(o,"id wall center width height base")
        mm(o,"center width height base")
        mark(o["id"],r"[DW][0-9]{1,4}")
        check(o["id"] not in ids and o["wall"] in we+sn)
        ids.add(o["id"])
        x,y=band(o)
        check(t<x<y<(L if o["wall"] in sn else D)-t and o["base"]+o["height"]<H)
        if o["wall"] in ends:check(clear((a,b),(x,y)))
        if o["wall"]==side:obstacles.append((x,y))
    lo,hi=band(p,"centerline")
    check(t<lo<hi<across-t and all(clear((lo,hi),x) for x in obstacles),"Contact obstruction")
    return main,p


def propose(model, request):
    """Translate the spanning host transversely; preserve both longitudinal stations."""
    keys(request, "partition_id opening shift_axis delta_mm")
    host, branch = inspect(model)
    mark(request["partition_id"], r"P[0-9]{1,4}")
    mark(request["opening"], r"D[0-9]{1,4}")
    mark(request["shift_axis"], "[xy]")
    check(request["partition_id"] == host["id"] and request["opening"] == host["doorway"]["id"]
          and request["shift_axis"] == branch["axis"], "Select the exact spanning arm, door and transverse world axis.")
    delta = request["delta_mm"]
    check(type(delta) is int and 0 < abs(delta) < 100000, "Expected nonzero signed integer millimetres.")

    before = band(host, "centerline")
    endpoint = "start" if branch["start"] == before[1] else "end"
    result = deepcopy(model)
    parts = {p["id"]:p for p in result["partitions"]}
    moved, adjusted = parts[host["id"]], parts[branch["id"]]
    moved["centerline"] += delta
    adjusted[endpoint] += delta
    inspect(result)
    after = band(moved, "centerline")
    swept = min(before[0], after[0]), max(before[1], after[1])
    contacts = ("west","east") if host["axis"] == "x" else ("south","north")
    for aperture in model["openings"]:
        if aperture["wall"] in contacts:
            check(clear(swept,band(aperture)), "Spanning shift crosses an exterior aperture.")

    op = dict(type=TYPE, partition_id=host["id"], opening=host["doorway"]["id"],
              shift_axis=branch["axis"], delta_mm=delta, from_mm=host["centerline"],
              to_mm=moved["centerline"], branch_id=branch["id"],
              branch_opening=branch["doorway"]["id"], branch_endpoint=endpoint,
              branch_from_mm=branch[endpoint], branch_to_mm=adjusted[endpoint])
    # No overlap with either door throughout: host jamb exclusion at the branch
    # and fixed branch station clear of both old and new branch contact faces.
    d = host["doorway"]
    net = (host["end"]-host["start"])*host["height"] - d["width"]*d["height"]
    width = min(abs(delta),host["thickness"])
    exchange = int(net*width)
    strip = branch["thickness"]*branch["height"]
    growth = int(strip*(delta if endpoint=="end" else -delta))
    added, removed = max(growth,0), max(-growth,0)
    # At the T, old branch material may become new host material (or vice
    # versa). Union counts must not charge that material twice.
    transferred = int(strip*width)
    layers = {
        "partition_"+host["id"].lower(): dict(added_mm3=exchange,removed_mm3=exchange),
        "partition_"+branch["id"].lower(): dict(added_mm3=added,removed_mm3=removed),
    }
    assembly = dict(added_mm3=exchange+added-transferred,removed_mm3=exchange+removed-transferred,
                    reassigned_mm3=transferred,net_mm3=growth)
    return dict(model=result,operation=op,layers=layers,assembly=assembly)

