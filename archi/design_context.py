"""Strict architectural context: declared inputs, never verified site facts."""

import re

_SCOPES = ("plot", "footprint")


def _size(value):
    if (type(value) is not dict or set(value) != {"width", "depth", "unit", "approximate"}
            or value["unit"] not in ("ft", "m", "cm", "mm")
            or type(value["approximate"]) is not bool):
        raise ValueError("Choose the units and precision of both dimensions.")
    for axis in ("width", "depth"):
        number = value[axis]
        if (type(number) is not str or not re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,3})?", number)
                or float(number) <= 0):
            raise ValueError("Provide two positive dimensions with up to three decimal places.")
    return dict(value)


_DEFAULT = {"approach_side": None, "approach_basis": "unknown",
            "occupants": None, "measurement_basis": "concept"}


def validate_context(value):
    if type(value) is not dict or not _DEFAULT.keys() <= value.keys() <= _DEFAULT.keys() | set(_SCOPES):
        raise ValueError("Supply the four structured design context fields.")
    side, basis, count, measurement = (value[key] for key in _DEFAULT)
    if (side not in (None, "north", "east", "south", "west")
            or basis not in ("unknown", "assumed", "user_confirmed")
            or (side is None) != (basis == "unknown")):
        raise ValueError("Choose an approach side and indicate whether it is assumed or user-confirmed, or leave both unknown.")
    if count is not None and (type(count) is not int or not 1 <= count <= 50):
        raise ValueError("Occupants must be an integer from 1 to 50 or unspecified.")
    if measurement not in ("concept", "user_reference"):
        raise ValueError("Measurement basis must be concept or user_reference.")
    return {**value, **{key: _size(value[key]) for key in _SCOPES if key in value}}


def edited_context(current, submitted):
    # A four-field legacy client must never implicitly erase declared dimensions.
    if type(submitted) is not dict:
        raise ValueError("Expected a project brief.")
    merged = dict(submitted)
    for scope in _SCOPES:
        if scope not in submitted and scope in current:
            merged[scope] = current[scope]
        elif submitted.get(scope) is None:
            merged.pop(scope, None)  # explicit null removes this scope only
    return validate_context(merged)


def context_for(revision):
    return validate_context(revision.get("design_context", _DEFAULT))


def open_checks(context):
    items = []
    if context["approach_basis"] != "user_confirmed":
        items.append(("approach", "Confirm the site approach side."))
    items.extend((("setbacks", "Verify setbacks against approved site information."),
                  ("site_levels", "Verify site levels against a survey."),
                  ("drainage", "Verify drainage with site and engineering information.")))
    return [{"id": key, "status": "needs_verification", "summary": summary}
            for key, summary in items]


def disclosure(context):
    side = context["approach_side"]
    basis = context["approach_basis"]
    approach = "not specified" if side is None else f"{side} ({'user-confirmed' if basis == 'user_confirmed' else 'assumed'})"
    occupants = context["occupants"]
    measures = "user reference (not independently verified)" if context["measurement_basis"] == "user_reference" else "concept"
    return f"Approach: {approach}; planned occupants: {occupants if occupants is not None else 'not specified'}; measurements: {measures}."


def assumption_summary(context, policy=None):
    items = [disclosure(context)]
    for scope in _SCOPES:
        size = context.get(scope)
        if size is None:
            items.append(f"{scope.capitalize()} size not declared.")
        else:
            qualifier = "about " if size["approximate"] else ""
            items.append(f"{scope.capitalize()} (declared): {qualifier}{size['width']} × {size['depth']} {size['unit']}.")
    if any(scope in context for scope in _SCOPES):
        items.append("Brief sizes are unverified, not measured model geometry.")
    if policy is not None:
        items.append("Exterior locked." if policy["exterior_locked"] else
                     "Exterior not locked; this is not permission to edit.")
        items.append(f"Active layer/group locks: {len(policy.get('layer_locks', []))}.")
    return " ".join([*items, *(item["summary"] for item in open_checks(context))])
