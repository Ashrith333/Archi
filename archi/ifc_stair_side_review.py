"""Cross-check explicitly reviewed stair-side declarations against typed IFC4 evidence."""
from hashlib import sha256
import json
import os
import stat

from ifc_transfer_receipt import GUID, ReceiptError

MAX_BYTES = 16 * 1024
MAX_FLIGHTS = 64


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReceiptError("Duplicate keys make the stair-side review ambiguous.")
        result[key] = value
    return result


def _read(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ReceiptError("Stair-side review must be a regular file.")
            data = stream.read(MAX_BYTES + 1)
    except OSError as exc:
        raise ReceiptError("Could not read a regular stair-side review file.") from exc
    return data


def _decode(data):
    if not data or len(data) > MAX_BYTES:
        raise ReceiptError("Stair-side review is empty or exceeds 16 KiB.")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except ReceiptError:
        raise
    except (ValueError, RecursionError) as exc:
        raise ReceiptError("Expected a bounded UTF-8 JSON stair-side review.") from exc


def _guid(value):
    if not isinstance(value, str) or not GUID.fullmatch(value):
        raise ReceiptError("Stair-side review requires exact IFC occurrence GlobalIds.")
    return value


def compare(path, actual_ifc_digest, flight_ids, rails):
    return compare_bytes(_read(path), actual_ifc_digest, flight_ids, rails)


def compare_bytes(raw, actual_ifc_digest, flight_ids, rails):
    review = _decode(raw)
    if (not isinstance(review, dict) or set(review) != {"ifc_sha256", "flights"}
            or review["ifc_sha256"] != actual_ifc_digest or not isinstance(review["flights"], list)
            or not 1 <= len(review["flights"]) <= MAX_FLIGHTS):
        raise ReceiptError("Review must match the exact IFC bytes and name 1–64 stair flights.")

    seen = set()
    reviewed = []
    for item in review["flights"]:
        if not isinstance(item, dict) or set(item) != {"flight_guid", "expected_sides", "handrail_side_assignments"}:
            raise ReceiptError("Each flight requires explicit expected sides and handrail side assignments.")
        flight = _guid(item["flight_guid"])
        if flight not in flight_ids or flight in seen:
            raise ReceiptError("Select unique, existing IfcStairFlight occurrences.")
        seen.add(flight)
        expected = item["expected_sides"]
        assignments = item["handrail_side_assignments"]
        if (not isinstance(expected, list) or not 1 <= len(expected) <= 2
                or any(side not in ("left", "right") for side in expected)
                or len(set(expected)) != len(expected) or not isinstance(assignments, dict)):
            raise ReceiptError("Specify unique expected sides and at most one handrail per reviewed side.")
        hosted = {r["railing_guid"]: r["occurrence_predefined_type"] for r in rails
                  if r["direct_stair_decomposition_parent_guid"] == flight}
        if (any(side not in ("left", "right") or hosted.get(_guid(value)) != "HANDRAIL"
                for side, value in assignments.items())
                or len(set(assignments.values())) != len(assignments)):
            raise ReceiptError("Assign distinct, directly linked HANDRAIL occurrences to explicit sides.")
        unassigned = sorted(set(hosted) - set(assignments.values()))
        rows = []
        for side in expected:
            guid = assignments.get(side)
            status = ("observed_typed_record_with_reviewed_side" if guid else
                      "unresolved_unassigned_direct_railing_records" if unassigned else
                      "missing_direct_side_evidence")
            rows.append({"side": side, "status": status, "railing_guid": guid})
        reviewed.append({"flight_guid": flight, "expected_side_evidence": rows,
                         "unassigned_direct_railing_guids": unassigned})
    return {"review_sha256": sha256(raw).hexdigest(), "side_source": "reviewer_declaration",
            "flight_reviews": reviewed,
            "detail": ("Left/right are reviewer declarations looking up the flight, not extracted from IFC. "
                       "Missing refers only to the scoped, directly decomposed model records. Presence, shape "
                       "and continuity in the building and compliance are not assessed.")}
