"""Read-only evidence for unfilled rectangular IFC4 wall apertures."""
from collections import defaultdict
import re

import ifc_import as intake
from model import InputError

_GUID = re.compile(r"[0-3][A-Za-z0-9_$]{21}")
_SCOPE = "Tagged, unfilled rectangular IFC4 door voids in one storey; through the host wall only. Not a door, circulation, accessibility, egress, or construction check."
_SUPPORTED = {"IfcWall", "IfcWallStandardCase", "IfcSlab", "IfcColumn"}
_EPS = intake.EPS


def _overlaps(a, b):
    return all(min(a[i+3], b[i+3])-max(a[i], b[i]) > _EPS for i in range(3))


def _bounds(item, factor):
    return tuple(float(n) for n in intake.rectangular_body(item, factor))


def inspect_apertures(f, factor):
    """Exact box intersection for a strict subset, never inferred from marks alone."""
    all_openings = f.by_type("IfcOpeningElement")
    doors = [o for o in all_openings if isinstance(o.Tag, str) and
             intake.PARTITION_DOOR_MARK.fullmatch(o.Tag)]
    if not doors:
        return {"scope": _SCOPE, "rows": []}
    if len(doors) > 64:
        return {"scope": _SCOPE, "rows": [], "reason": "Too many doorway candidates."}
    void_links = f.by_type("IfcRelVoidsElement")
    fill_links = f.by_type("IfcRelFillsElement")
    if max(len(void_links), len(fill_links), len(all_openings)) > 128:
        return {"scope": _SCOPE, "rows": [], "reason": "Too many opening or fill relationships."}
    roots = [r.GlobalId for r in f.by_type("IfcRoot")]
    valid_ids = (len(roots) == len(set(roots)) and
                 all(isinstance(g, str) and _GUID.fullmatch(g) for g in roots))
    hosts, cuts = defaultdict(list), defaultdict(list)
    for r in void_links:
        wall, cut = r.RelatingBuildingElement, r.RelatedOpeningElement
        if wall is None or cut is None:
            valid_ids = False
            continue
        hosts[cut.id()].append(wall)
        cuts[wall.id()].append(cut)
    fills = set()
    for r in fill_links:
        opening, element = r.RelatingOpeningElement, r.RelatedBuildingElement
        if opening is None or element is None:
            valid_ids = False
        else:
            fills.add(opening.id())
    # Unknown physical products are intentionally unresolved even if a partial
    # bounding box suggests they are far away. Do not invent unseen geometry.
    physical = [p for p in f.by_type("IfcElement") if not p.is_a("IfcOpeningElement")]
    issue, boxes = None, {}
    if not valid_ids:
        issue = "Missing, malformed, duplicate, or unlinked IFC identities."
    elif (len(f.by_type("IfcBuildingStorey")) != 1 or f.by_type("IfcCoordinateOperation")
          or len(physical) > 128
          or any(not p.is_a("IfcElement") and p.is_a() not in
                 {"IfcSite", "IfcBuilding", "IfcBuildingStorey"} for p in f.by_type("IfcProduct"))):
        issue = "Unsupported storey, coordinate system, or product count."
    elif f.by_type("IfcRelConnectsElements"):
        issue = "Joined elements are outside the supported doorway check."
    else:
        for item in physical:
            if item.is_a() not in _SUPPORTED:
                issue = "Unsupported building element or fill; obstruction not resolved."
                break
            try:
                boxes[item.id()] = _bounds(item, factor)
            except (InputError, AttributeError, TypeError, ValueError):
                issue = "Unsupported physical geometry; obstruction not resolved."
                break

    def review(door):
        linked = hosts[door.id()]
        wall = linked[0] if len(linked) == 1 else None
        row = dict(mark=door.Tag, opening_guid=door.GlobalId if valid_ids else None,
                   host_guid=wall.GlobalId if wall is not None and valid_ids else None,
                   status="unresolved")
        if issue:
            return dict(row, reason=issue)
        if (wall is None or wall.is_a() not in {"IfcWall", "IfcWallStandardCase"}
                or wall.id() not in boxes or door.id() in fills
                or door.is_a() != "IfcOpeningElement"
                or door.PredefinedType != "OPENING" or door.ObjectType != "Door void"):
            return dict(row, reason="Require one explicit wall host and an unfilled door void.")
        gross = boxes[wall.id()]
        try:
            cut = _bounds(door, factor)
        except (InputError, AttributeError, TypeError, ValueError):
            return dict(row, reason="Unsupported opening geometry.")
        # Geometry, not the smaller wall dimension, identifies the through axis.
        # Wall base here is not a finished-floor or accessible threshold datum.
        through = [axis for axis in (0, 1) if
                   cut[axis] <= gross[axis] + _EPS and
                   cut[axis+3] >= gross[axis+3] - _EPS and
                   cut[1-axis] > gross[1-axis] + _EPS and
                   cut[4-axis] < gross[4-axis] - _EPS]
        if (len(through) != 1 or abs(cut[2] - gross[2]) > _EPS
                or cut[5] >= gross[5] - _EPS):
            return dict(row, status="host_mismatch",
                        reason="Void does not pass through its declared wall with two jambs, a header, and a wall-base threshold.")
        t = through[0]
        along = 1-t
        # Clip away any Boolean cutter padding. Only evidence through the host
        # thickness is claimed; adjacent circulation is outside this check.
        aperture = tuple(max(gross[i],cut[i]) if i < 3 else min(gross[i],cut[i])
                         for i in range(6))
        if any(aperture[i+3]-aperture[i] <= _EPS for i in range(3)):
            return dict(row, status="host_mismatch", reason="No positive aperture within its declared wall.")
        for other in cuts[wall.id()]:
            if other.id() == door.id():
                continue
            try:
                if not _overlaps(_bounds(other, factor), aperture):
                    continue
            except (InputError, AttributeError, TypeError, ValueError):
                pass
            return dict(row, reason="Another host cut makes the claimed aperture ambiguous.")
        hits = [p for p in physical if p.id() != wall.id() and _overlaps(boxes[p.id()], aperture)]
        blocked = sorted(p.GlobalId for p in hits if not cuts[p.id()])
        if blocked:
            return dict(row, status="obstructed", blocking_guids=blocked)
        if hits:
            return dict(row, reason="Intersecting element has its own opening; obstruction not resolved.")
        return dict(row, status="verified", width_mm=aperture[along+3]-aperture[along],
                    height_mm=aperture[5]-aperture[2], thickness_mm=aperture[t+3]-aperture[t])
    return {"scope": _SCOPE, "rows": [review(o) for o in doors]}
