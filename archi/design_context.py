"""Strict architectural context: declared inputs, never verified site facts."""

_DEFAULT = {"approach_side": None, "approach_basis": "unknown",
            "occupants": None, "measurement_basis": "concept"}


def validate_context(value):
    if type(value) is not dict or value.keys() != _DEFAULT.keys():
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
    return dict(value)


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


def assumption_summary(context):
    return " ".join([disclosure(context), *(item["summary"] for item in open_checks(context))])
