"""Private, purely measured North+West draft prefills. No route, writer or signer."""
from copy import deepcopy
from fractions import Fraction as F
from math import floor, ceil
import re
import unicodedata

from composite_authority import preflight
from north_split_adapter import Refused, whole
from north_split_review import eligible
from north_split_suggestion import suggest as north_suggest, integer_center
from six_room_preview import audit
from west_split_review import WEST_HOST, trusted

OBJECTIVE = "equal_clear_area_per_wing"
NAME_ORDER = ("north_west", "north_east", "west_south", "west_north")
FIELDS = {"revision", "source_sha256", "objective", "room_names",
          "divider_thickness_mm", "clear_door_width_mm", "clear_door_head_mm"}


def require(ok, message):
    if not ok:
        raise Refused(message)


def _part(rows, mark):
    values = [r for r in rows if r["id"] == mark]
    require(len(values) == 1, "The source is missing an exact measured room, walk or wall.")
    return values[0]


def _label(text):
    return (type(text) is str and 1 <= len(text) <= 32 and
            text == unicodedata.normalize("NFC", text) and text == " ".join(text.split()) and
            all(c.isalnum() or c == " " for c in text))


def _west(head, labels, thickness, width, door_head):
    graph, fingerprint = trusted(head)
    x, y, X, Y = map(F, _part(graph["rooms"], "room_west")["rect_mm"])
    hx, h0, HX, h1 = map(F, _part(graph["walls"], WEST_HOST)["rect_mm"])
    wx, w0, _, w1 = map(F, _part(graph["circulation"]["bands"], "walk_west")["rect_mm"])
    require((hx, HX, h0, h1) == (X, wx, y, Y) and X-x >= 1200,
            "West needs one measured host along the room and a continuous covered walk.")
    jamb = F(graph["input"]["dimensions_mm"]["wall"])
    half_wall, half_door = F(thickness, 2), F(width, 2)
    # Exact fixed min South and max North doorway centers after all three
    # room/walk/host jamb constraints. The opposite end depends on the split.
    margin = jamb + half_door
    host_lo, host_hi = max(w0, h0), min(w1, h1)
    south_first = ceil(max(y, host_lo) + margin)
    north_last = floor(min(Y, host_hi) - margin)
    require(south_first <= north_last, "West host cannot fit these door dimensions and jambs.")
    # c ± half_wall is each face. Room minimum is inclusive; walk face is
    # strict, and door bounds permit an exact geometric jamb.
    lo = max(ceil(y + 1200 + half_wall),
             floor(w0 + jamb + half_wall) + 1,
             ceil(south_first + margin + half_wall))
    hi = min(floor(Y - 1200 - half_wall),
             ceil(w1 - jamb - half_wall) - 1,
             floor(north_last - margin - half_wall))
    midpoint = (y + Y) / 2
    equal = max(lo, ceil(midpoint-F(1, 2))), min(hi, floor(midpoint+F(1, 2)))
    require(equal[0] <= equal[1],
            "No balanced whole-mm West divider fits both quoted doorways and their jambs.")
    # Exact centered or nearest whole mm; South wins a half-mm tie.
    center = min(range(equal[0], equal[1]+1),key=lambda c:(abs(F(c)-midpoint),c))
    a, b = F(center)-half_wall, F(center)+half_wall
    rows, bounds = [], []
    for label, (lower, upper) in zip(labels, ((y,a),(b,Y))):
        lo_door, hi_door = max(lower,host_lo)+margin, min(upper,host_hi)-margin
        station = integer_center(lo_door, hi_door)
        bounds.append([ceil(lo_door), floor(hi_door)])
        rows.append({"name":label,"door":{"axis":"y","center_mm":station,"width_mm":width,
                     "height_mm":door_head,"sill_mm":0}})
    return {"revision":head["revision"],"fingerprint":fingerprint,
            "divider":{"line_axis":"x","station_axis":"y","center_mm":center,"thickness_mm":thickness},
            "rooms":rows}, {"divider_feasible_integer_mm":[lo,hi],"nominal_midpoint_mm":float(midpoint),
                            "door_center_bounds_mm":bounds,"area_rounding_bound_mm2":float(X-x)}


def suggest(head, *, sealed_source_sha256, request):
    """Input head and raw-revision seal are paired by an independently verified reader.

    Caller must obtain both with its existing current-store guard and check them
    again after native solving and before returning. No arbitrary project JSON
    or caller-chosen seal should be passed as the trusted head/seal arguments.
    """
    require(type(request) is dict and request.keys() == FIELDS and request["objective"] == OBJECTIVE,
            "Provide the exact revision, source binding, objective, four names and explicit measured sizes.")
    require(type(sealed_source_sha256) is str and re.fullmatch("[0-9a-f]{64}", sealed_source_sha256)
            and type(request["source_sha256"]) is str and request["source_sha256"] == sealed_source_sha256,
            "The source binding is stale or invalid.")
    head, request = deepcopy(head), deepcopy(request)
    require(type(head) is dict and type(head.get("id")) is str and re.fullmatch("[0-9a-f]{32}",head["id"])
            and type(request["revision"]) is int and type(head.get("revision")) is int and
            request["revision"] == head["revision"] and
            head.get("current_revision",head.get("latest_revision",head["revision"])) == head["revision"] and
            head.get("policy") == {"exterior_locked":True},
            "Choose the current locked measured four-room source.")
    info = eligible(head)
    require(info is not None and info[0]["model"]["input"]["entry_side"] == "south",
            "This prefill only supports the centered South-entry four-room brief.")
    labels = request["room_names"]
    require(type(labels) is dict and set(labels) == set(NAME_ORDER) and all(_label(n) for n in labels.values())
            and len({n.casefold() for n in labels.values()}) == 4,
            "Use four different short literal labels.")
    keep = {r["name"].casefold() for r in head["model"]["rooms"]}
    # Both existing independent reviewers see their original sibling rooms.
    require(not ({n.casefold() for n in labels.values()} & keep),
            "New names must be distinct from all four original rooms.")
    thickness,width,door_head = (request[field] for field in
        ("divider_thickness_mm","clear_door_width_mm","clear_door_head_mm"))
    require(whole(thickness,40,600) and whole(width,600,2000) and whole(door_head,1800),
            "Use explicit whole-mm divider thickness 40–600, width 600–2000 and head at least 1800.")
    require(door_head < head["model"]["input"]["dimensions_mm"]["canopy_underside"],
            "Door head must stay below the measured canopy underside.")
    # Cheap West dimensions can refuse before running the native North solver.
    west, west_report = _west(head, [labels[k] for k in NAME_ORDER[2:]],thickness,width,door_head)
    north,_ = north_suggest(head,{"objective":"equal_clear_area","room_names":[labels[k] for k in NAME_ORDER[:2]],
                "divider_thickness_mm":thickness,"clear_door_width_mm":width,"clear_door_head_mm":door_head})
    drafts = {"north":north["draft"],"west":west}
    merged, bodies, prior = preflight(head,drafts)
    evidence = audit(merged,bodies,prior,head["model"])
    rooms = [_part(merged["rooms"],"room_"+key) for key in NAME_ORDER]
    access = [_part(merged["portals"],"portal_"+key) for key in NAME_ORDER]
    require(all(room["name"] == labels[key] and portal["nodes"][0] == room["id"] and
                portal["height_mm"] == door_head and portal["station_mm"][1]-portal["station_mm"][0] == width
                for key,room,portal in zip(NAME_ORDER,rooms,access)) and len(evidence["door_access"])==4,
            "The actual combined native openings no longer match the four measured prefills.")
    area = [room["area_mm2"] for room in rooms]
    north_area, west_area = abs(area[0]-area[1]), abs(area[2]-area[3])
    require(north_area==north["absolute_area_difference_mm2"] and west_area<=west_report["area_rounding_bound_mm2"],
            "The independent combined build differs from the per-wing balance.")
    return {"kind":"balanced_north_west_draft_suggestion","committed":False,"project_id":head["id"],
            "revision":head["revision"],"source_sha256":sealed_source_sha256,"drafts":drafts,
            "objective":OBJECTIVE,"room_areas_mm2":dict(zip(NAME_ORDER,area)),
            "area_difference_mm2":{"north":north_area,"west":west_area},
            "placements":{"north":{"nominal_midpoint_mm":north["nominal_midpoint_mm"],
                        "door_center_bounds_mm":north["door_center_bounds_mm"]},"west":west_report},
            "native_evidence":{"solid_count":len(bodies),"door_access":evidence["door_access"],
                               "occupied_section_mm2":evidence["occupied_section_mm2"]}}
