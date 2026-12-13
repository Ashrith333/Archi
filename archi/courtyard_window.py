"""Exact exterior courtyard apertures with independently bounded hosts."""
from decimal import Decimal
import math
import re

import cadquery as cq
import courtyard_ring as ring

CLEARANCE_MM=75
MIN_DIMENSION_MM=300
WINDOW_CAP=4
WINDOW_HOST_CAP=2
_MARK=re.compile(r"W[0-9]{1,4}")
FIELDS={"id","host","axis","center_mm","width_mm","height_mm","sill_mm"}
_NUM=r"([0-9]{1,5}(?:\.[0-9]{1,4})?)\s*(mm|cm|m|in|ft)"
_FACTORS={"mm":1,"cm":10,"m":1000,"in":Decimal("25.4"),"ft":Decimal("304.8")}
_COMMAND=re.compile(
    rf"(?:please\s+)?add\s+window\s+(W[0-9]{{1,4}})\s+to\s+the\s+"
    rf"(north|east|south|west)\s+wall\s*,\s*station\s+{_NUM}\s*,\s*"
    rf"width\s+{_NUM}\s*,\s*height\s+{_NUM}\s*,\s*sill\s+{_NUM}\s*\.?",
    re.I)


def parse_instruction(text):
    if not isinstance(text,str) or len(text)>260:
        raise ring.CourtyardError("Supply one explicit courtyard window aperture.")
    m=_COMMAND.fullmatch(text.strip())
    if m is None:
        raise ring.CourtyardError(
            "Name the window, exterior side, station, width, height and sill, with explicit units.")
    name,side,*dims=m.groups()
    value=[float(Decimal(n)*_FACTORS[u.lower()]) for n,u in zip(dims[::2],dims[1::2])]
    side=side.lower()
    return {"id":name.upper(),"host":"outside_"+side,"axis":"x" if side in ("north","south") else "y",
            **dict(zip(("center_mm","width_mm","height_mm","sill_mm"),value))}


def _axis_idx(axis):
    return 0 if axis=="x" else 1


def _portal(graph):
    return next(p for p in graph["portals"] if p["id"]=="portal_entry")


def validate_window(graph,row):
    if not isinstance(row,dict) or row.keys()!=FIELDS:
        raise ring.CourtyardError("Supply only the explicitly supported courtyard window fields.")
    mark=row["id"]
    host=row["host"]
    if not isinstance(mark,str) or not _MARK.fullmatch(mark):
        raise ring.CourtyardError("Use a typed window mark such as W01.")
    if not isinstance(host,str) or host not in {"outside_"+side for side in ring.SIDES}:
        raise ring.CourtyardError("A concept window must be hosted by one exterior courtyard wall.")
    side=host.removeprefix("outside_")
    axis="x" if side in ("north","south") else "y"
    if row["axis"]!=axis:
        raise ring.CourtyardError("The window station must run along the selected wall.")
    dims=("center_mm","width_mm","height_mm","sill_mm")
    if not all(type(row[key]) in (int,float) and math.isfinite(row[key]) and 0<row[key]<=30000 for key in dims):
        raise ring.CourtyardError("Window dimensions must be positive finite millimetres.")
    center,w,h,sill=(row[key] for key in dims)
    if min(w,h)<MIN_DIMENSION_MM:
        raise ring.CourtyardError(f"{mark} must be at least {MIN_DIMENSION_MM} mm in both opening directions.")
    H=graph["input"]["dimensions_mm"]["wall_height"]
    if sill<CLEARANCE_MM or sill+h>H-CLEARANCE_MM:
        raise ring.CourtyardError(f"{mark} needs clear material below its sill and above its head.")
    pos=_axis_idx(axis)
    wall=next(item for item in graph["walls"] if item["id"]==host)
    room=next(item for item in graph["rooms"] if item["id"]=="room_"+side)
    a,b=center-w/2,center+w/2
    if a<max(wall["rect_mm"][pos],room["rect_mm"][pos])+CLEARANCE_MM or b>min(wall["rect_mm"][pos+2],room["rect_mm"][pos+2])-CLEARANCE_MM:
        raise ring.CourtyardError(f"{mark} needs clear jambs wholly behind its named exterior room.")
    entry=_portal(graph)
    if entry["host"]==host:
        e,E=entry["station_mm"]
        if not (b+CLEARANCE_MM<=e or E+CLEARANCE_MM<=a):
            raise ring.CourtyardError(f"{mark} is too close to the existing entrance.")
    return {**row,"host":host,"id":mark,"axis":axis}


def validate_windows(graph,rows):
    if not isinstance(rows,list) or not 1<=len(rows)<=WINDOW_CAP:
        raise ring.CourtyardError("Use one to four reviewed courtyard windows.")
    items=sorted((validate_window(graph,row) for row in rows),key=lambda row:row["id"])
    if len({row["id"] for row in items})!=len(items):
        raise ring.CourtyardError("Each courtyard window needs a distinct W mark.")
    hosts={}
    for row in items:
        hosts.setdefault(row["host"],[]).append(row)
    if any(len(rows)>WINDOW_HOST_CAP for rows in hosts.values()):
        raise ring.CourtyardError("Keep at most two courtyard windows on each exterior wall.")
    for rows_on_host in hosts.values():
        ordered=sorted(rows_on_host,key=lambda row:row["center_mm"])
        for left,right in zip(ordered,ordered[1:]):
            gap=right["center_mm"]-right["width_mm"]/2-left["center_mm"]-left["width_mm"]/2
            if gap<CLEARANCE_MM:
                raise ring.CourtyardError(f"Keep at least {CLEARANCE_MM} mm between courtyard window aperture stations on the same wall.")
    return items


def apply_window(graph, request):
    old=ring.validate_graph(graph)
    rows=old.get("windows",[])
    if len(rows)>=WINDOW_CAP:
        raise ring.CourtyardError("This release supports four courtyard windows.")
    row=validate_window(old,request)
    candidate=ring.validate_graph({**old,"windows":validate_windows(old,[*rows,row])})
    return candidate,{
        "type":"courtyard_window_add","opening":row["id"],"host":row["host"],"window":dict(row)}


def subtract_window(checked, shapes):
    if "windows" not in checked:
        return shapes
    for row in checked["windows"]:
        _subtract_one(checked,shapes,row)
    return shapes


def _subtract_one(checked,shapes,row):
    host=row["host"]
    rect=next(w["rect_mm"] for w in checked["walls"] if w["id"]==host)
    x,y,X,Y=rect
    c,w,h,s=(row[k] for k in ("center_mm","width_mm","height_mm","sill_mm"))
    a=c-w/2
    if row["axis"]=="x":
        width=(w,Y-y+2,h); origin=(a,y-1,s); depth=Y-y
    else:
        width=(X-x+2,w,h); origin=(x-1,a,s); depth=X-x
    cut=cq.Solid.makeBox(*width,cq.Vector(*origin))
    old=shapes[host]
    current=old.cut(cut)
    expected=w*h*depth
    if (len(current.Solids())!=1 or not current.isValid()
            or not math.isclose(old.Volume()-current.Volume(),expected,rel_tol=1e-12,abs_tol=1e-4)):
        raise ring.CourtyardError(f"Could not verify exact courtyard window material removal for {row['id']}.")
    shapes[host]=current


_WIDTH_COMMANDS=tuple(re.compile(rf"(?:please\s+)?{phrase}\s*\.?",re.I) for phrase in (
    rf"make\s+(?:window\s+)?(W[0-9]{{1,4}})\s+{_NUM}\s+wide",
    rf"(?:set|change)\s+(?:the\s+)?width\s+of\s+(?:window\s+)?(W[0-9]{{1,4}})\s+to\s+{_NUM}",
))

def parse_width(text):
    if isinstance(text,str) and len(text)<=180:
        for grammar in _WIDTH_COMMANDS:
            if m:=grammar.fullmatch(text.strip()):
                mark,value,unit=m.groups()
                return mark.upper(),float(Decimal(value)*_FACTORS[unit.lower()])
    return None


def apply_width(graph,mark,width):
    base=ring.validate_graph(graph)
    rows=base.get("windows",[])
    target=next((row for row in rows if row["id"]==mark),None)
    if target is None:
        raise ring.CourtyardError("Name an existing courtyard W mark to change its width.")
    old_width=target["width_mm"]
    if abs(width-old_width)<=1e-6:
        raise ring.CourtyardError("The window is already that width within 0.000001 mm.")
    candidate=ring.validate_graph({**base,"windows":[
        {**row,"width_mm":width} if row["id"]==mark else row for row in rows]})
    return candidate,{"type":"courtyard_window_width","opening":mark,"host":target["host"],
                      "from_width_mm":old_width,"to_width_mm":width}


def preview_width(base,candidate,op,revision):
    from courtyard_glazing import pane_ids
    from model import mesh_data, solids
    from revision_diff import compare_revisions
    from window_assembly import layer_id

    host,mark=op["host"],op["opening"]
    target=next(row for row in candidate["windows"] if row["id"]==mark)
    before,after=solids(base),solids(candidate)
    if before.keys()!=after.keys():
        raise ring.CourtyardError("Window width must preserve the native layer identities.")
    keys=[k for k in (host,layer_id(mark),*pane_ids(mark)) if k in before]
    diff=compare_revisions({k:before[k] for k in keys},{k:after[k] for k in keys},
                           from_revision=revision,to_revision=revision)
    by_layer={row["layer"]:row for row in diff["layers"]}
    primary=by_layer[host]
    d=op["to_width_mm"]-op["from_width_mm"]
    expected=abs(d)*target["height_mm"]*candidate["input"]["dimensions_mm"]["wall"]
    cut,fill=("removed_mm3","added_mm3") if d>0 else ("added_mm3","removed_mm3")
    if (any(row["status"]!="modified" for row in by_layer.values()) or primary[fill]!=0
            or not math.isclose(primary[cut],expected,rel_tol=0,abs_tol=primary["tolerance_mm3"])):
        raise ring.CourtyardError("Could not verify the exact material change for this window width.")
    meshes=mesh_data({k:after[k] for k in keys})
    c=target["center_mm"]
    a,b=op["from_width_mm"]/2,op["to_width_mm"]/2
    return {"base_revision":revision,"model":candidate,"units":"mm","layer_id":host,
            "meshes":meshes,"mesh":meshes[0],"changes":[by_layer[k] for k in keys],
            "change":{**op,"method":diff["method"],**{k:v for k,v in primary.items() if k!="layer"},
                      "center_mm":c,"sill_mm":target["sill_mm"],
                      "head_mm":target["sill_mm"]+target["height_mm"],
                      "from_station_mm":[c-a,c+a],"to_station_mm":[c-b,c+b]}}
