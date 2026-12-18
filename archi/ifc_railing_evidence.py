"""Read explicit IFC4 railing declarations without inferring physical coverage."""
from hashlib import sha256

from ifc_transfer_receipt import GUID, ReceiptError, _bytes, ifcopenshell, MAX_IFC_BYTES
from ifc_stair_side_review import compare_bytes, _read

_LIMIT = 256


def _identity(obj):
    guid = obj.GlobalId
    if not isinstance(guid, str) or not GUID.fullmatch(guid):
        raise ReceiptError("An IFC root has an invalid GlobalId.")
    return guid


def inspect(path, expected_sha256, stair_side_review=None):
    return inspect_bytes(_bytes(path), expected_sha256, _read(stair_side_review) if stair_side_review is not None else None)


def inspect_bytes(data, expected_sha256=None, stair_side_review=None):
    if (not data or len(data) > MAX_IFC_BYTES or not data.startswith(b"ISO-10303-21;")
            or not data.rstrip().endswith(b"END-ISO-10303-21;")):
        raise ReceiptError("Expected complete plain ISO-10303-21 IFC within the size limit.")
    if ifcopenshell is None:
        raise ReceiptError("Install requirements-ifc.txt for this report.")
    actual = sha256(data).hexdigest()
    if expected_sha256 is not None and actual != expected_sha256:
        raise ReceiptError("Input IFC does not match the recorded digest.")
    try:
        model = ifcopenshell.file.from_string(data.decode("utf-8-sig"))
        if model.schema_identifier != "IFC4":
            raise ReceiptError("Only IFC4 source evidence is supported.")
        rails = model.by_type("IfcRailing")
        if len(rails) > _LIMIT:
            raise ReceiptError("Too many IFC railing occurrences for this report.")
        if len(model.by_type("IfcProject")) != 1:
            raise ReceiptError("Expected exactly one IFC project.")
        seen = set()
        for entity in model.by_type("IfcRoot"):
            guid = _identity(entity)
            if guid in seen:
                raise ReceiptError("Duplicate IFC identity makes the report ambiguous.")
            seen.add(guid)
        rows = []
        for rail in rails:
            guid = _identity(rail)
            raw_type = rail.PredefinedType
            kind = raw_type if raw_type not in (None, "NOTDEFINED") else None
            parents = rail.Decomposes
            if len(parents) > 1:
                raise ReceiptError("A railing has conflicting decomposition relationships.")
            parent = parents[0].RelatingObject if parents else None
            if parents and parent is None:
                raise ReceiptError("Missing railing decomposition parent.")
            stair = (_identity(parent) if parent and
                     (parent.is_a("IfcStair") or parent.is_a("IfcStairFlight")) else None)
            rows.append({"railing_guid": guid, "occurrence_predefined_type": kind,
                         "direct_stair_decomposition_parent_guid": stair})
    except ReceiptError:
        raise
    except (RuntimeError, ValueError, TypeError, AttributeError, UnicodeError) as error:
        raise ReceiptError("Could not inspect IFC railing declarations.") from error
    result = {
        "sha256": actual, "schema": "IFC4",
        "evidence_status": "recorded" if rows else "no_typed_occurrences",
        "railings": sorted(rows, key=lambda row: row["railing_guid"]),
        "stair_rail_coverage": "unresolved",
        "balcony_guard_coverage": "unresolved",
        "detail": ("Typed IFC records are not proof of installed, complete or continuous "
                   "guards. Missing records do not establish an unguarded edge."),
    }
    if stair_side_review is not None:
        flights = {_identity(flight) for flight in model.by_type("IfcStairFlight")}
        result["stair_side_review"] = compare_bytes(stair_side_review, actual, flights, rows)
    return result
