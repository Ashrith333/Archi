"""Report direct IFC4 space-to-door boundary records for reviewer-selected spaces."""
from hashlib import sha256
import re

from ifc_transfer_receipt import GUID, ReceiptError, _bytes, ifcopenshell

_MAX_SPACES = 64
_MAX_BOUNDARIES = 4096


def inspect(path, expected_sha256, space_guids):
    if not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ReceiptError("Provide the recorded lowercase SHA-256 digest.")
    if (not isinstance(space_guids, (list, tuple)) or not 1 <= len(space_guids) <= _MAX_SPACES
            or any(not isinstance(x, str) or not GUID.fullmatch(x) for x in space_guids)
            or len(set(space_guids)) != len(space_guids)):
        raise ReceiptError("Provide 1 to 64 distinct valid reviewer-selected space GlobalIds.")
    data = _bytes(path)
    actual_sha = sha256(data).hexdigest()
    if actual_sha != expected_sha256:
        raise ReceiptError("Input IFC does not match the recorded digest.")
    if ifcopenshell is None:
        raise ReceiptError("Install requirements-ifc.txt for this report.")
    try:
        model = ifcopenshell.file.from_string(data.decode("utf-8-sig"))
        if model.schema_identifier != "IFC4" or len(model.by_type("IfcProject")) != 1:
            raise ReceiptError("Expected plain IFC4 with exactly one IFC project.")
        roots = {}
        for obj in model.by_type("IfcRoot"):
            guid = obj.GlobalId
            if not isinstance(guid, str) or not GUID.fullmatch(guid) or guid in roots:
                raise ReceiptError("Invalid or duplicate IFC GlobalId; matching is unsafe.")
            roots[guid] = obj
        rows = []
        count = 0
        for guid in sorted(space_guids):
            space = roots.get(guid)
            if space is None or not space.is_a("IfcSpace"):
                raise ReceiptError("Every reviewer-selected GlobalId must resolve to an IfcSpace.")
            boundaries = space.BoundedBy
            count += len(boundaries)
            if count > _MAX_BOUNDARIES:
                raise ReceiptError("Too many space boundary records in the reviewer selection.")
            records = []
            for boundary in boundaries:
                door = boundary.RelatedBuildingElement
                if (boundary.RelatingSpace != space or boundary.PhysicalOrVirtualBoundary != "PHYSICAL"
                        or door is None or not door.is_a("IfcDoor")):
                    continue
                records.append({"boundary_guid": boundary.GlobalId, "boundary_ifc_class": boundary.is_a(),
                                "door_guid": door.GlobalId, "door_ifc_class": door.is_a()})
            rows.append({"space_guid": guid, "space_designation": "reviewer_selected",
                         "direct_physical_door_boundaries": sorted(records, key=lambda x: x["boundary_guid"]),
                         "evidence_status": "records_present" if records else "no_supported_records",
                         "traversal": "unresolved"})
    except ReceiptError:
        raise
    except (RuntimeError, ValueError, TypeError, AttributeError, UnicodeError) as exc:
        raise ReceiptError("Could not inspect IFC space boundary records.") from exc
    return {"sha256": actual_sha, "schema": "IFC4", "spaces": rows,
            "detail": ("Selection is a reviewer designation, not IFC balcony classification. "
                       "The report records direct physical door boundaries only. "
                       "Correspondence, conflicting interpretations, physical access, and compliance remain unresolved. "
                       "Missing records do not establish missing access.")}
