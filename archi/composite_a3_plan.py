"""One actual-size A3 sheet from a committed North + West native revision."""
from composite_authority import PROFILE
from composite_derived_plan import DIVIDERS, select_native_parts
from five_room_a3_labels import annotate_regions
from five_room_a3_plan import Z, measured, opening_spans, render
from intake import InputError
from section_view import cut_section

ROOMS={"room_east","room_south","room_north_west","room_north_east",
       "room_west_south","room_west_north"}

def sheet(cut,selected):
    model=selected["model"]
    n=selected["revision"]
    if (type(n) is not int or n<2 or cut["source_revision"]!=n or model["schema"]!=PROFILE
        or cut["units"]!="mm" or cut["plane"]!={"axis":"z","coordinate_mm":Z,
                                                "u_world_axis":"x","v_world_axis":"y"}):
        raise InputError("A3 requires the matching saved six-room horizontal cut at +1,000 mm.")
    rows=cut["paths"]
    if (any(len(r["points_mm"])<4 or r["points_mm"][0]!=r["points_mm"][-1] for r in rows)
        or any(sum(r["layer"]==name for r in rows)!=1 for name in DIVIDERS)):
        raise InputError("A3 requires closed contours and both native split dividers.")
    _,north=measured(cut)
    west=opening_spans(rows,"walk_wall_west",1)
    for wing,axis,spans in (("north","x",north),("west","y",west)):
        portals=[p for p in model["portals"] if p["host"]=="walk_wall_"+wing]
        if (any(p["axis"]!=axis for p in portals) or
            sorted(tuple(p["station_mm"]) for p in portals)!=[(a,b) for a,b,_,_ in spans]):
            raise InputError("Measured openings do not agree with the selected revision.")
    # Keep the two sets of dimension witnesses out of each other's way.
    if any(a-50<right+425 and top-425<d+50 for a,_,top,_ in north for _,d,_,right in west):
        raise InputError("The two dimension strings would overlap in this corner.")
    pdf,labels=annotate_regions(render(cut,west_doors=west),cut,selected,PROFILE,ROOMS)
    if not all(r["emitted"] for r in labels):
        raise InputError("Not all six room names and the court fit on this fixed-scale sheet.")
    return pdf

def from_shapes(shapes,selected):
    cut=cut_section(shapes,axis="z",coordinate_mm=Z,revision=selected["revision"])
    return sheet(cut,selected)

def fits_a3(shapes,selected):
    # A dry run on checked bodies only controls visibility. Downloads always
    # re-open the sealed asset and repeat every layout check against that cut.
    try:
        from_shapes(shapes,selected)
        return True
    except (ValueError,RuntimeError,KeyError,TypeError):
        return False

def export(raw,expected,selected):
    try:
        return from_shapes(select_native_parts(raw,expected),selected)
    except (ValueError,RuntimeError,KeyError,TypeError) as exc:
        if isinstance(exc,InputError):raise
        raise InputError("Could not verify the measured six-room A3 sheet.") from exc
