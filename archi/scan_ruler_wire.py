"""Strict stateless JSON adapter for an ephemeral same-page scan ruler.

No Flask/server state, source uploads, geometry, model writes, or persistence.
The review digest binds display inputs against accidental changes, not trust.
A route must separately restrict request size and reject duplicate JSON keys.
"""
from decimal import Decimal, ROUND_HALF_UP, localcontext, Context
import re

from scan_ruler import Sheet, Span, Reference, Unit, review, confirm, length_mm

UNITS = {name.lower(): value for name, value in Unit.__members__.items()}
DIM_MAX = 8192
PIXEL_MAX = 4_000_000
SCOPE = "scan-reference-only"
DIGEST = re.compile(r"[0-9a-f]{64}")

def _fields(value, names):
    if type(value) is not dict or set(value) != set(names):
        raise ValueError("Use only the exact expected ruler fields.")
    return value

def _point(value):
    if type(value) is not list or len(value) != 2 or any(type(n) is not int for n in value):
        raise ValueError("Use two integer coordinates in the displayed image.")
    if any(n < 0 or n >= DIM_MAX for n in value):
        raise ValueError("Point outside the image.")
    return tuple(value)

def _span(value, names=("a", "b")):
    row = _fields(value, names)
    return Span(_point(row["a"]), _point(row["b"]))

def _reference(row):
    span = _span(row, ("a", "b", "value", "unit"))
    text, unit = row["value"], row["unit"]
    if type(text) is not str or type(unit) is not str or unit not in UNITS:
        raise ValueError("Enter a decimal length and choose mm, cm, m, ft or in.")
    return Reference(span, text, UNITS[unit])

def _sheet(value):
    d = _fields(value, ("source", "width", "height", "rotation", "first", "check"))
    source, w, h, angle = (d[x] for x in ("source", "width", "height", "rotation"))
    if (type(source) is not str or DIGEST.fullmatch(source) is None or
            any(type(x) is not int or not 1 <= x <= DIM_MAX for x in (w, h)) or
            w * h > PIXEL_MAX or type(angle) is not int or angle not in (0, 90, 180, 270)):
        raise ValueError("Invalid scan image, rotation or source identity.")
    return Sheet(source, w, h, angle, _reference(d["first"]), _reference(d["check"]))

def _decimal(q):
    return Decimal(q.numerator) / Decimal(q.denominator)

def _print(number, places):
    rounding = Decimal(1).scaleb(-places)
    s = format(number.quantize(rounding, rounding=ROUND_HALF_UP), "f")
    return s.rstrip("0").rstrip(".") if "." in s else s

def _scale_text(number):
    # Avoid displaying a valid small positive ratio as zero.
    if number < Decimal("0.000000001"):
        return format(number.normalize(), ".6g")
    return _print(number, 9)

def review_packet(payload):
    sheet = _sheet(payload)
    r = review(sheet)
    with localcontext(Context(prec=32)):
        primary = r.mm_per_pixel
        secondary = _decimal(r.check_scale_squared).sqrt()
        return {
            "scope": SCOPE,
            "review_digest": r.digest,
            "first_reference_mm": _print(_decimal(r.primary_mm), 7),
            "check_reference_mm": _print(_decimal(r.check_mm), 7),
            "primary_mm_per_pixel": _scale_text(primary),
            "check_mm_per_pixel": _scale_text(secondary),
            "difference_percent": _print(abs(secondary / primary - 1) * 100, 4),
            "maximum_difference_percent": 1,
            "requires_confirmation": True,
            "committed": False,
        }

def measure_packet(payload):
    d = _fields(payload, ("sheet", "review_digest", "accepted", "span"))
    sheet = _sheet(d["sheet"])
    r = review(sheet)
    if type(d["review_digest"]) is not str or d["review_digest"] != r.digest or d["accepted"] is not True:
        raise ValueError("Review and confirm the current two references before measuring.")
    validated = confirm(sheet, r, accept=True)
    value = length_mm(sheet, _span(d["span"]), validated)
    with localcontext(Context(prec=32)):
        display = "<1" if value < 1 else _print(value, 0)
    return {
        "scope": SCOPE,
        "review_digest": r.digest,
        "approximate_length_mm": display,
        "approximate": True,
        "committed": False,
    }
