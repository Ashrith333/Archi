"""Compare manually transcribed wall-face scenarios across one straight clear span."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

PROFILE = "archi-wall-clearance-review-v1"
MAX_SPEC = 16 * 1024
MAX_SOURCE = 32 * 1024 * 1024
ANCHORS = {
    "room_face": Fraction(0),
    "centerline": Fraction(1, 2),
    "opposite_face": Fraction(1),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exact_fields(value, fields):
    require(type(value) is dict and set(value) == set(fields.split()), "Unrecognized or incomplete review fields.")


def unique_object(items):
    result = dict(items)
    require(len(result) == len(items), "Duplicate JSON fields.")
    return result


def bounded(path, limit):
    with path.open("rb") as source:
        raw = source.read(limit + 1)
    require(0 < len(raw) <= limit, "Input is empty or exceeds the byte limit.")
    return raw


def measurement(value):
    require(type(value) is str and bool(re.fullmatch(r"(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,3})?", value)),
            "Enter dimensions as nonnegative decimal strings in millimetres (up to 3 decimals).")
    m = Fraction(value)
    require(0 < m <= 100000, "Dimensions must be greater than zero and at most 100000 mm.")
    return m


def decimal(value):
    # All denominators divide 2000 after midpoint anchoring.
    n = value * 10000
    assert n.denominator == 1
    scaled = abs(n.numerator)
    prefix = "-" if n < 0 else ""
    return f"{prefix}{scaled // 10000}.{scaled % 10000:04d}".rstrip("0").rstrip(".")


def compare(source, manifest):
    spec = json.loads(manifest.decode("utf-8"), object_pairs_hook=unique_object)
    exact_fields(spec, "profile source_sha256 units span_axis association clear_span_mm walls")
    require(spec["profile"] == PROFILE and spec["units"] == "mm", "Unsupported profile or units.")
    require(spec["span_axis"] in ("x", "y") and spec["association"] == "reviewer_declares_opposed_parallel_walls",
            "Explicitly declare two opposed parallel faces on an orthogonal span.")
    source_digest = sha256(source).hexdigest()
    require(source_digest == spec["source_sha256"], "The source does not match the review manifest.")
    clear = measurement(spec["clear_span_mm"])
    walls = spec["walls"]
    require(type(walls) is list and len(walls) == 2, "Two ordered wall records are required.")
    for wall, role in zip(walls, ("low", "high")):
        exact_fields(wall, "id side current_mm proposed_mm")
        require(wall["side"] == role and type(wall["id"]) is str
                and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", wall["id"])),
                "Use distinct wall IDs in low-to-high order along the span axis.")
    require(walls[0]["id"] != walls[1]["id"], "Each wall needs a distinct ID.")
    changes = [measurement(w["proposed_mm"]) - measurement(w["current_mm"]) for w in walls]
    scenarios = []
    for lo in ANCHORS:
        for hi in ANCHORS:
            movement = []
            for w, delta, anchor in zip(walls, changes, (lo, hi)):
                room = delta * ANCHORS[anchor]
                # Each wall uses its OWN inward-positive coordinate, toward the clear span.
                movement.append({"id": w["id"], "side": w["side"], "anchor": anchor,
                                 "room_face_inward_mm": decimal(room),
                                 "opposite_face_inward_mm": decimal(room - delta)})
            difference = -sum((changes[0] * ANCHORS[lo], changes[1] * ANCHORS[hi]))
            available = clear + difference
            scenarios.append({"walls": movement, "clear_span_change_mm": decimal(difference),
                              "clear_span_mm": decimal(available) if available > 0 else None,
                              "status": "illustrative" if available > 0 else "nonpositive_clear_span"})
    return {
        "profile": PROFILE, "source_sha256": source_digest, "manifest_sha256": sha256(manifest).hexdigest(),
        "provenance": "manual_transcription_not_verified", "units": "mm", "span_axis": spec["span_axis"],
        "baseline_clear_span_mm": decimal(clear), "scenarios": scenarios,
        "can_construct_model": False, "authority": "unresolved",
        "limitation": ("Source hash binds bytes, not measurements. No scale or governing anchor is chosen. "
                       "Moving opposite faces may change adjacent clearances or the footprint; "
                       "this review computes neither. Not for construction."),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args(argv)
    try:
        result = compare(bounded(args.source, MAX_SOURCE), bounded(args.manifest, MAX_SPEC))
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
