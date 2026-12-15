"""Saved model opening exposure and fixed-slice geometric connectivity, not airflow."""
from collections import deque
from itertools import combinations
import re

from model import InputError, is_courtyard, validate
from partition import partition_footprint

Z_MM=1000
EPS=1e-5
SIDES=("north","east","south","west")
LIMITATIONS=(
    "Plan sides are model axes, not verified compass bearings.",
    "A wall aperture's gross area is not usable open area. Real opening, closing, seals, screens and obstructions are unverified.",
    "Connections concern only the modeled 1,000 mm horizontal slice. They do not establish room air exchange.",
    "No wind, temperature, airflow rate, ventilation adequacy, or building-code assessment.",
)
_REQUEST=re.compile(
    r"(?:please\s+)?(?:check|show|review)\s+(?:the\s+)?"
    r"(?:opening\s+exposure|opening\s+evidence|cross[- ]?flow\s+potential)\s*[.?!]?",re.I)


def recognizes(text):
    return isinstance(text,str) and len(text)<=100 and _REQUEST.fullmatch(text.strip()) is not None


_TARGET = r"(?:opening[ \t]+(?:exposure|evidence)|cross[- ]?flow[ \t]+potential)"
_REV = r"([1-9][0-9]{0,10})"
_COMPARE = re.compile(
    rf"compare[ \t]+(?:the[ \t]+)?{_TARGET}[ \t]+from[ \t]+revision[ \t]+{_REV}"
    rf"[ \t]+to[ \t]+revision[ \t]+{_REV}[?.!]?",re.I|re.ASCII)
_SINCE = re.compile(
    rf"what[ \t]+changed[ \t]+in[ \t]+(?:the[ \t]+)?{_TARGET}"
    rf"[ \t]+since[ \t]+revision[ \t]+{_REV}[?.!]?",re.I|re.ASCII)
_STEM = re.compile(
    rf"(?:compare[ \t]+(?:the[ \t]+)?|what[ \t]+changed[ \t]+in[ \t]+(?:the[ \t]+)?){_TARGET}\b",
    re.I|re.ASCII)


def comparison_request(instruction,latest):
    text=instruction.strip(" \t")
    if m:=_COMPARE.fullmatch(text):
        before,after=map(int,m.groups())
    elif m:=_SINCE.fullmatch(text):
        before,after=int(m[1]),latest
    elif _STEM.match(text):
        raise InputError("Use “Compare opening exposure from revision 2 to revision 5”.")
    else:
        return None
    if not 1<=before<after<=latest:
        raise InputError("Choose two distinct saved revisions in increasing order, no later than the latest revision.")
    return before,after


def _changes(older,newer,key):
    first,second=({key(row):row for row in rows} for rows in (older,newer))
    removed=[first[k] for k in sorted(first.keys()-second.keys())]
    added=[second[k] for k in sorted(second.keys()-first.keys())]
    changed=[{"from":first[k],"to":second[k]} for k in sorted(first.keys()&second.keys()) if first[k]!=second[k]]
    return {"added":added,"removed":removed,"changed":changed}


def compare(pid,latest,first,second):
    """Compare two independent archived endpoints, never inferred change in air exchange."""
    a,b=(report(pid,item["revision"],item["model"]) for item in (first,second))
    facade=_changes(a["facade_apertures"],b["facade_apertures"],lambda row:row["id"])
    assessed=a["slice_status"]==b["slice_status"]=="evaluated"
    pairs=(_changes(a["shared_slice_pairs"],b["shared_slice_pairs"],lambda row:tuple(row["openings"]))
           if assessed else None)
    courts=(_changes(a["open_court_exposures"],b["open_court_exposures"],
                     lambda row:(row["room_id"],row["walk_id"],row["via"])) if assessed else None)
    def marks(change,key):
        groups=[]
        for tag,rows in change.items():
            values=[key(row["to"] if tag=="changed" else row) for row in rows[:3]]
            if values:
                rest=f" +{len(rows)-3} more" if len(rows)>3 else ""
                groups.append(f"{tag}: "+", ".join(values)+rest)
        return "; ".join(groups)+("." if groups else "")

    def label(mark):
        return "Entrance" if mark=="portal_entry" else mark
    summary=f"Revision {a['revision']} to {b['revision']}. Modeled façade apertures: "
    summary+=marks(facade,lambda row:label(row["id"])) or "unchanged."
    if assessed:
        summary+=f" Unfilled pairs connected at {Z_MM:,} mm: "
        summary+=marks(pairs,lambda row:" ↔ ".join(map(label,row["openings"]))) or "unchanged."
        if any(courts.values()):
            summary+=" Separate modeled open-court exposures: "+marks(courts,lambda row:row["room_name"])
    else:
        summary+=f" Connection changes not assessed: the {Z_MM:,} mm slice was unevaluable at one or both endpoints."
    summary+=" Real operability and airflow are not verified."
    # Reuse the supported read-only opening-evidence chat rendering.
    return {"kind":"opening_evidence","id":pid,"revision":latest,"committed":False,"summary":summary,
            "comparison":{"from_revision":a["revision"],"to_revision":b["revision"],"slice_z_mm":Z_MM,
                          "from_slice_status":a["slice_status"],"to_slice_status":b["slice_status"],
                          "facade_apertures":facade,"shared_slice_pairs":pairs,"open_court_exposures":courts},
            "limitations":list(LIMITATIONS)}

def _under(bottom,top):
    return bottom+EPS<Z_MM<top-EPS


def _row(mark,side,station,width,bottom,height,assembly,room=None):
    state=("modeled_glazing" if assembly=="glazing" else "modeled_frame" if assembly else "unfilled_geometry")
    hit=(_under(bottom,bottom+height) and state=="unfilled_geometry")
    out={"id":mark,"model_side":side,"station_mm":station,"width_mm":width,
         "height_mm":height,"sill_mm":bottom,"gross_aperture_mm2":width*height,
         "model_fill":state,"real_operability":"unknown","unfilled_at_slice":hit}
    if room is not None:
        out["room_id"],out["room_name"]=room
    return out


def _exterior_rect(model):
    frames={frame["opening"] for frame in model.get("window_assemblies",[])}
    return [_row(o["id"],o["wall"],o["center"],o["width"],o["base"],o["height"],
                 "frame" if o["id"] in frames else None) for o in model["openings"]]


def _exterior_court(model):
    room={r["id"]:r["name"] for r in model["rooms"]}
    frames={row["opening"] for row in model.get("window_assemblies",[])}
    panes={row["opening"] for row in model.get("glazing",[])}
    entry=next(p for p in model["portals"] if p["id"]=="portal_entry")
    lo,hi=entry["station_mm"]
    side=entry["host"].removeprefix("outside_")
    rid="room_"+side
    rows=[_row(entry["id"],side,(lo+hi)/2,hi-lo,entry["base_mm"],entry["height_mm"],None,(rid,room[rid]))]
    for o in model.get("windows",[]):
        side=o["host"].removeprefix("outside_")
        rid="room_"+side
        fill="glazing" if o["id"] in panes else "frame" if o["id"] in frames else None
        rows.append(_row(o["id"],side,o["center_mm"],o["width_mm"],o["sill_mm"],
                         o["height_mm"],fill,(rid,room[rid])))
    return rows


def _obstacles(parts):
    """Solid rectangles at Z=1000. Threshold-boundary cases obstruct conservatively."""
    for part in parts:
        if part["height"]+EPS<Z_MM:
            continue
        a,b,A,B=partition_footprint(part)
        door=part.get("doorway")
        if not door or not _under(0,door["height"]):
            yield a,b,A,B
            continue
        lo,hi=door["center"]-door["width"]/2,door["center"]+door["width"]/2
        if part["axis"]=="x":
            yield a,b,lo,B
            yield hi,b,A,B
        else:
            yield a,b,A,lo
            yield a,hi,A,B


def _components(model,openings):
    """Positive-width cells and face adjacency; not point contact or a CFD mesh."""
    length,depth,wall=model["length"],model["depth"],model["thickness"]
    obstacles=tuple(_obstacles(model.get("partitions",[])))
    xs=sorted({wall,length-wall,*(q[i] for q in obstacles for i in (0,2))})
    ys=sorted({wall,depth-wall,*(q[i] for q in obstacles for i in (1,3))})
    size_x,size_y=len(xs)-1,len(ys)-1
    open_cells=set()
    for i,(a,A) in enumerate(zip(xs,xs[1:])):
        for j,(b,B) in enumerate(zip(ys,ys[1:])):
            if min(A-a,B-b)<=EPS:
                continue
            x,y=(a+A)/2,(b+B)/2
            if not any(c<x<C and d<y<D for c,d,C,D in obstacles):
                open_cells.add((i,j))
    groups={}
    for cell in sorted(open_cells):
        if cell in groups:
            continue
        label=len(groups)
        groups[cell]=label
        queue=deque([cell])
        while queue:
            i,j=queue.popleft()
            for to in ((i-1,j),(i+1,j),(i,j-1),(i,j+1)):
                if to in open_cells and to not in groups:
                    groups[to]=label
                    queue.append(to)
    connected={}
    for o in openings:
        side=o["model_side"]
        lo,hi=o["station_mm"]-o["width_mm"]/2,o["station_mm"]+o["width_mm"]/2
        touch=set()
        for (i,j),label in groups.items():
            if side in ("north","south"):
                on_edge=j==(size_y-1 if side=="north" else 0)
                start,end=xs[i:i+2]
            else:
                on_edge=i==(size_x-1 if side=="east" else 0)
                start,end=ys[j:j+2]
            if on_edge and min(hi,end)-max(lo,start)>EPS:
                touch.add(label)
        connected[o["id"]]=touch
    return connected


def _court_paths(model):
    adj={}
    courts=[]
    def edge(a,b,through):
        adj.setdefault(a,[]).append((b,through))
        adj.setdefault(b,[]).append((a,through))
    for a,b in model["circulation"]["connections"]:
        edge(a,b,None)
    for p in model["portals"]:
        a,b=p["nodes"]
        if p["id"]=="portal_entry" or not _under(p["base_mm"],p["base_mm"]+p["height_mm"]):
            continue  # Never walk the route through the common 'outdoors' node.
        edge(a,b,p["id"])
        if model["court"]["open_to_sky"] and a.startswith("room_") and b.startswith("walk_"):
            courts.append({"room_id":a,"walk_id":b,"via":p["id"]})
    return adj,courts


def _path(adj,start,end):
    prev={start:(None,None)}
    queue=deque([start])
    while queue and end not in prev:
        node=queue.popleft()
        for to,via in sorted(adj.get(node,[])):
            if to not in prev:
                prev[to]=(node,via)
                queue.append(to)
    if end not in prev:
        return None
    steps=[]
    while end is not None:
        origin,via=prev[end]
        steps.append({"node":end,"via":via})
        end=origin
    return steps[::-1]


def report(pid,revision,model):
    validate(model)
    court=is_courtyard(model)
    rows=_exterior_court(model) if court else _exterior_rect(model)
    rows=sorted(rows,key=lambda o:(SIDES.index(o["model_side"]),o["id"]))
    usable=[o for o in rows if o["unfilled_at_slice"]]
    pairs=[]
    exposures=[]
    plane_status="evaluated"
    if court:
        adj,exposures=_court_paths(model)
        names={r["id"]:r["name"] for r in model["rooms"]}
        exposures=[{**x,"room_name":names[x["room_id"]]} for x in exposures]
        for a,b in combinations(usable,2):
            if a["model_side"]!=b["model_side"]:
                path=_path(adj,a["room_id"],b["room_id"])
                if path is not None:
                    pairs.append({"openings":[a["id"],b["id"]],"interior_path":path})
    elif model["height"]<=Z_MM+EPS:
        plane_status="above_or_on_modeled_wall_top"
    else:
        # No path claims at a degenerate partition head height. Other safe
        # graph geometry such as a door head is treated as obstructing.
        if any(abs(p["height"]-Z_MM)<=EPS for p in model.get("partitions",[])):
            plane_status="coincident_partition_top"
        elif len({o["model_side"] for o in usable})>=2:
            groups=_components(model,usable)
            for a,b in combinations(usable,2):
                if a["model_side"]!=b["model_side"] and groups[a["id"]]&groups[b["id"]]:
                    pairs.append({"openings":[a["id"],b["id"]]})
    return {"kind":"opening_evidence","id":pid,"revision":revision,"committed":False,
            "slice_z_mm":Z_MM,"slice_status":plane_status,"facade_apertures":rows,
            "shared_slice_pairs":pairs,"open_court_exposures":exposures,"limitations":list(LIMITATIONS)}


def summarize(result):
    rows=result["facade_apertures"]
    if rows:
        count=len(rows)
        facades=f"{count} modeled façade aperture{'s' if count!=1 else ''}: "+", ".join(
            f'{r["id"] if r["id"]!="portal_entry" else "Entrance"} '
            f'({r["model_side"]}, {r["width_mm"]:g} × {r["height_mm"]:g} mm)' for r in rows[:6])
        if count>6:
            facades+=f", and {count-6} more"
        facades+="."
    else:
        facades="No modeled façade apertures."
    shown={r["id"]:"Entrance" if r["id"]=="portal_entry" else r["id"] for r in rows}
    pairs=result["shared_slice_pairs"]
    if result["slice_status"]!="evaluated":
        evidence="The 1,000 mm slice meets or exceeds a modeled wall/partition top. No connection assessed."
    elif pairs:
        examples="; ".join(f'{shown[a]} ↔ {shown[b]}' for a,b in (p["openings"] for p in pairs[:3]))
        n=len(pairs)
        evidence=f"At 1,000 mm, {n} unfilled pair{'s' if n!=1 else ''} on different model sides connect through modeled interior geometry: {examples}."
    else:
        evidence="No connected unfilled pair on different model sides was found at the 1,000 mm slice."
    fills=[shown[r["id"]] for r in rows if r["model_fill"]!="unfilled_geometry"]
    details=""
    if fills:
        details+=" Excluded modeled frames or glazing: "+", ".join(fills[:4])+("." if len(fills)<=4 else f", and {len(fills)-4} more.")
    courts=result["open_court_exposures"]
    if courts:
        n=len(courts)
        details+=f" {n} room{'s connect' if n!=1 else ' connects'} via a covered walk to the modeled open court, counted separately from façade pairs."
    return facades+" "+evidence+details+" Real operability and airflow are not verified."
