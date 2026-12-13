"""One ordered, atomic entrance relocation followed by one exterior aperture."""
import math
import re

from courtyard_ring import relocate_entry
from courtyard_window import _NUM, apply_window, parse_instruction
from intake import InputError
from intent import parse_courtyard_entry

TYPE="courtyard_entry_window_batch"
_SPLIT=re.compile(r"\s*;\s*then\s+",re.I)
_ORDERED_PLAIN=re.compile(r"(.+?)\s+first\s*;\s*after\s+that\s*,\s*(.+)",re.I)
_PLAIN_WINDOW=re.compile(
    rf"put\s+(W[0-9]{{1,4}})\s+on\s+the\s+(north|east|south|west)\s+wall\s*,\s*"
    rf"(?:centered|centred)\s+{_NUM}\s+along\s+the\s+wall\s*,\s*{_NUM}\s+wide\s+and\s+"
    rf"{_NUM}\s+high\s*,\s*sill\s+at\s+{_NUM}\s*[.?]?",re.I)


def recognize(text):
    if not isinstance(text,str) or len(text)>480:
        return None
    text=text.strip()
    if ordered:=_ORDERED_PLAIN.fullmatch(text):
        side=parse_courtyard_entry(ordered[1])
        window=_PLAIN_WINDOW.fullmatch(ordered[2])
        if side is not None and window is not None:
            mark,host,station,station_unit,width,width_unit,height,height_unit,sill,sill_unit=window.groups()
            return side,parse_instruction(
                f"Add window {mark} to the {host} wall, station {station} {station_unit}, "
                f"width {width} {width_unit}, height {height} {height_unit}, sill {sill} {sill_unit}")
        return None
    parts=_SPLIT.split(text)
    if len(parts)!=2:
        return None
    first,second=parts
    side=parse_courtyard_entry(first)
    if side is None or not re.match(r"(?:please\s+)?add\s+window\b",second,re.I):
        return None
    return side,parse_instruction(second)


def prepare(before,side,window):
    try:
        mid,move=relocate_entry(before,side)
    except InputError as exc:
        raise InputError(f"Entrance step failed: {exc}") from exc
    try:
        end,add=apply_window(mid,window)
    except InputError as exc:
        raise InputError(f"Window step failed: {exc}") from exc
    return mid,end,{"type":TYPE,"steps":[{**move,"origin":"chat"},{**add,"origin":"chat"}]}


def _cuts(model,host):
    cuts=[(*p["station_mm"],p["base_mm"],p["base_mm"]+p["height_mm"])
          for p in model["portals"] if p["host"]==host]
    for w in model.get("windows",[]):
        if w["host"]==host:
            c,half=w["center_mm"],w["width_mm"]/2
            low=w["sill_mm"]
            cuts.append((c-half,c+half,low,low+w["height_mm"]))
    return cuts


def _expected(before,after,host):
    wall=next(w["rect_mm"] for w in before["walls"] if w["id"]==host)
    x,y,X,Y=wall
    depth=Y-y if host in ("outside_north","outside_south") else X-x
    a,b=_cuts(before,host),_cuts(after,host)
    us=sorted({k for r in a+b for k in r[:2]})
    zs=sorted({k for r in a+b for k in r[2:]})
    added,removed=[],[]
    for u,U in zip(us,us[1:]):
        for z,Z in zip(zs,zs[1:]):
            was_void=any(lo<=u and U<=hi and low<=z and Z<=high for lo,hi,low,high in a)
            is_void=any(lo<=u and U<=hi and low<=z and Z<=high for lo,hi,low,high in b)
            if was_void!=is_void:
                (added if was_void else removed).append((U-u)*(Z-z)*depth)
    return math.fsum(added),math.fsum(removed)


def verify(before,after,operation,revision):
    from layer_locks import changed_layer_ids
    from model import solids
    from revision_diff import compare_revisions

    move,window=operation["steps"]
    allowed={"outside_"+move["from_side"],"outside_"+move["to_side"],window["host"]}
    keys=changed_layer_ids(before,after)
    if not {"outside_"+move["from_side"],"outside_"+move["to_side"]}<=keys<=allowed:
        raise InputError("The atomic edit must affect only the reviewed exterior wall hosts.")
    a,b=solids(before),solids(after)
    if a.keys()!=b.keys():
        raise InputError("The atomic edit changed native solid identities.")
    diff=compare_revisions(a,b,from_revision=revision,to_revision=revision)
    changed=[row for row in diff["layers"] if row["status"]!="unchanged"]
    if {row["layer"] for row in changed}!=keys:
        raise InputError("Could not verify all unchanged and modified native layers for the atomic edit.")
    for row in changed:
        added,removed=_expected(before,after,row["layer"])
        if (row["status"]!="modified" or
                not math.isclose(row["added_mm3"],added,rel_tol=0,abs_tol=row["tolerance_mm3"]) or
                not math.isclose(row["removed_mm3"],removed,rel_tol=0,abs_tol=row["tolerance_mm3"])):
            raise InputError("Combined exterior wall material disagrees with the exact door/window overlap calculation.")
        row.update(expected_added_mm3=added,expected_removed_mm3=removed)
    return b,changed,diff["method"]


def preview(before,after,operation,revision):
    from model import mesh_data
    a,changes,method=verify(before,after,operation,revision)
    meshes=mesh_data({row["layer"]:a[row["layer"]] for row in changes})
    move,add=operation["steps"]
    entry={k:move[k] for k in ("from_side","to_side")}
    entry["old_station_mm"]=before["portals"][-1]["station_mm"]
    entry["new_station_mm"]=after["portals"][-1]["station_mm"]
    return {"model":after,"base_revision":revision,"units":"mm","layer_id":meshes[0]["layer"],
            "mesh":meshes[0],"meshes":meshes,"changes":changes,"change":{"method":method},
            "entry":entry,"window":add["window"]}
