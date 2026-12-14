"""Read-only clear-zone report for the one explicitly authored V3 divider."""
from __future__ import annotations
import math

from partition import partition_footprint, partition_layer_id
from section_view import SectionError

_METHOD="authored_spanning_divider_xy_native_cut"
_TOL=1e-6


def _inside_area(rect):
    x,y,a,b=rect
    return (a-x)*(b-y)


def _native_rect(path):
    pts=path["points_mm"]
    if path["role"]!="outer" or path["closed"] is not True or len(pts)<5 or pts[0]!=pts[-1]:
        raise SectionError("Divider section was not a closed positive rectangle.")
    x,y=min(p[0] for p in pts),min(p[1] for p in pts)
    a,b=max(p[0] for p in pts),max(p[1] for p in pts)
    for (u,v),(w,q) in zip(pts,pts[1:]):
        horizontal=v==q and v in (y,b) and u!=w
        vertical=u==w and u in (x,a) and v!=q
        if not (horizontal or vertical):
            raise SectionError("Divider section did not match the expected rectangular boundary.")
    return (x,y,a,b)


def report(model, cut, *, exterior_locked):
    parts=model.get("partitions",[])
    if "schema" in model or len(parts)!=1 or parts[0].get("topology")!="spanning" or cut["plane"]["axis"]!="z":
        return None
    part=parts[0]
    z=cut["plane"]["coordinate_mm"]
    if not 0<z<part["height"]:
        return {"method":_METHOD,"status":"unavailable","revision":cut["source_revision"],"elevation_mm":z,
                "reason":"Place the horizontal cut above finished floor and below the spanning divider top."}
    atom=part["axis"]
    t,L,D=model["thickness"],model["length"],model["depth"]
    x,y,a,b=partition_footprint(part)
    door=part["doorway"]
    low,high=door["center"]-door["width"]/2,door["center"]+door["width"]/2
    is_open=z<door["height"]
    if atom=="x":
        zones=(("south",(t,t,L-t,y)),("north",(t,b,L-t,D-t)))
        threshold=(low,y,high,b)
        expected=[(x,y,low,b),(high,y,a,b)] if is_open else [(x,y,a,b)]
    else:
        zones=(("west",(t,t,x,D-t)),("east",(a,t,L-t,D-t)))
        threshold=(x,low,a,high)
        expected=[(x,y,a,low),(x,high,a,b)] if is_open else [(x,y,a,b)]
    layer=partition_layer_id(part["id"])
    material=sorted(_native_rect(row) for row in cut["paths"] if row["layer"]==layer)
    expected.sort()
    if len(material)!=len(expected) or any(
            abs(v-w)>_TOL for r,s in zip(material,expected) for v,w in zip(r,s)):
        raise SectionError("The native divider cut does not verify these clear zones and passage.")
    areas=[{"side":side,"bounds_mm":list(rect),"area_mm2":round(_inside_area(rect),6)} for side,rect in zones]
    doorway_area=_inside_area(threshold) if is_open else 0
    occupied=cut["layer_area_mm2"].get(layer)
    band_area=_inside_area((x,y,a,b))
    interior_area=(L-2*t)*(D-2*t)
    net=round(math.fsum(z["area_mm2"] for z in areas),6)
    close=lambda a,b:math.isclose(a,b,abs_tol=1e-5,rel_tol=0)
    if (occupied is None or not close(occupied,math.fsum(_inside_area(r) for r in expected))
            or not close(net+band_area,interior_area) or not close(occupied+doorway_area,band_area)):
        raise SectionError("The measured divider section did not conserve inside-face area.")
    return {"method":_METHOD,"status":"verified","revision":cut["source_revision"],"elevation_mm":z,
            "recorded_exterior_locked":exterior_locked,"area_units":"mm2","divider_id":part["id"],
            "zones":areas,"net_zones_area_mm2":net,"divider_occupied_mm2":occupied,
            "passage":{"id":door["id"],"host":part["id"],"between":[side for side,_ in zones],
                "station_mm":[low,high],"station_axis":atom,"clear_width_mm":door["width"],
                "clear_height_mm":door["height"],"sill_mm":0,"open_at_cut":is_open,
                "threshold_bounds_mm":list(threshold),"threshold_clear_mm2_at_cut":round(doorway_area,6)}}
