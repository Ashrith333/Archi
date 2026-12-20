"""Read explicit IFC4 lift/door records; never infer landing coverage."""
from collections import defaultdict
from hashlib import sha256

from ifc_railing_evidence import _identity
from ifc_transfer_receipt import ReceiptError, _bytes, ifcopenshell, validate_step_bytes

_MAX_RECORDS = 4096
_MAX_RELATIONSHIPS = 16384
_MAX_ASSOCIATIONS = 4096


def _relationships(model, kind):
    result = model.by_type(kind, include_subtypes=False)
    if len(result) > _MAX_RELATIONSHIPS:
        raise ReceiptError("Too many IFC relationships for the scoped lift report.")
    return result


def _direct_edges(model, lifts, doors):
    count = 0
    for kind, parent, children in (
        ("IfcRelAggregates", "RelatingObject", "RelatedObjects"),
        ("IfcRelNests", "RelatingObject", "RelatedObjects"),
        ("IfcRelConnectsElements", "RelatingElement", "RelatedElement"),
    ):
        for relation in _relationships(model, kind):
            main = getattr(relation, parent)
            group = getattr(relation, children)
            if not isinstance(group, tuple):
                group = (group,) if group is not None else ()
            if main is None or not group or any(other is None for other in group):
                raise ReceiptError("Malformed direct IFC relationship.")
            if kind != "IfcRelConnectsElements" and main.id() not in lifts:
                continue
            for other in group:
                if main.id() in lifts and other.id() in doors:
                    lift, door = main, other
                elif (kind == "IfcRelConnectsElements" and
                      main.id() in doors and other.id() in lifts):
                    lift, door = other, main
                else:
                    continue
                count += 1
                if count > _MAX_ASSOCIATIONS:
                    raise ReceiptError("Too many lift-to-door associations.")
                yield lift.id(), door.id(), {
                    "relationship_kind": kind, "relationship_guid": _identity(relation),
                    "direction": "lift_to_door" if main.id() == lift.id() else "door_to_lift",
                }


def _opening_evidence(model, linked_doors):
    """Record only a single explicit fills relation and a single explicit void host."""
    if not linked_doors:
        return {}
    fills = defaultdict(list)
    for relation in _relationships(model, "IfcRelFillsElement"):
        door, opening = relation.RelatedBuildingElement, relation.RelatingOpeningElement
        if door is None or opening is None:
            raise ReceiptError("Malformed IFC opening fill relationship.")
        if door.id() not in linked_doors:
            continue
        if not opening.is_a("IfcOpeningElement"):
            raise ReceiptError("Malformed IFC opening fill endpoint.")
        fills[door.id()].append((relation, opening))

    opening_ids = {opening.id() for group in fills.values() for _, opening in group}
    voids = defaultdict(list)
    if opening_ids:
        for relation in _relationships(model, "IfcRelVoidsElement"):
            opening, host = relation.RelatedOpeningElement, relation.RelatingBuildingElement
            if opening is None or host is None:
                raise ReceiptError("Malformed IFC hosted void relationship.")
            if opening.id() not in opening_ids:
                continue
            if not host.is_a("IfcElement") or host.id() == opening.id():
                raise ReceiptError("Malformed IFC hosted void endpoint.")
            voids[opening.id()].append((relation, host))
    result = {}
    for door_id in linked_doors:
        records = fills[door_id]
        row = {"status": "no_explicit_opening_fill",
               "opening_guid": None, "fill_relationship_guid": None,
               "host_guid": None, "host_ifc_class": None, "void_relationship_guid": None}
        if len(records) > 1:
            row["status"] = "ambiguous_opening_fill"
        elif len(records) == 1:
            fill, opening = records[0]
            hosts = voids[opening.id()]
            row.update(opening_guid=_identity(opening), fill_relationship_guid=_identity(fill),
                       status="no_explicit_void_host" if not hosts else "ambiguous_void_host")
            if len(hosts) == 1:
                void, host = hosts[0]
                row.update(status="explicit_fill_and_host_records", host_guid=_identity(host),
                           host_ifc_class=host.is_a(), void_relationship_guid=_identity(void))
        result[door_id] = row
    return result


def _classify_transport(transport):
    """Conservative record-only interpretation; conflicting type records never win."""
    occurrence = transport.PredefinedType
    records = transport.IsTypedBy
    if len(records) > 1:
        return None, "multiple_type_relationships"
    if not records:
        return ({"source": "occurrence"} if occurrence == "ELEVATOR" else None), None
    record, = records
    inferred = record.RelatingType
    if inferred is None or not inferred.is_a("IfcTransportElementType"):
        return None, "invalid_transport_type"
    declared = inferred.PredefinedType
    if occurrence is not None and occurrence != declared:
        return None, "conflicting_predefined_types"
    if occurrence == "ELEVATOR":
        return {"source": "occurrence"}, None
    if occurrence is None and declared == "ELEVATOR":
        return {"source": "assigned_transport_type", "type_guid": _identity(inferred),
                "type_relationship_guid": _identity(record)}, None
    return None, None


def inspect(path, expected_sha256, *, include_typed_occurrences=False):
    if ifcopenshell is None:
        raise ReceiptError("Install requirements-ifc.txt for this report.")
    return inspect_bytes(_bytes(path), expected_sha256,
                         include_typed_occurrences=include_typed_occurrences)


def inspect_bytes(data, expected_sha256, *, include_typed_occurrences=False):
    """Review the exact bytes; the caller remains responsible for transport limits."""
    if ifcopenshell is None:
        raise ReceiptError("Install requirements-ifc.txt for this report.")
    data = validate_step_bytes(data)
    actual = sha256(data).hexdigest()
    if actual != expected_sha256:
        raise ReceiptError("Input IFC does not match the recorded digest.")
    try:
        model = ifcopenshell.file.from_string(data.decode("utf-8-sig"))
        if model.schema_identifier != "IFC4":
            raise ReceiptError("Only IFC4 source evidence is supported.")
        if len(model.by_type("IfcProject")) != 1:
            raise ReceiptError("Expected exactly one IFC project.")
        seen = set()
        for entity in model.by_type("IfcRoot"):
            guid = _identity(entity)
            if guid in seen:
                raise ReceiptError("Duplicate IFC identity makes the report ambiguous.")
            seen.add(guid)
        transports = model.by_type("IfcTransportElement")
        door_records = model.by_type("IfcDoor")
        if max(len(transports), len(door_records)) > _MAX_RECORDS:
            raise ReceiptError("Too many transport or door occurrences for this report.")
        if include_typed_occurrences:
            classifications, unresolved_transport = {}, []
            for occurrence in transports:
                evidence, problem = _classify_transport(occurrence)
                if evidence is not None:
                    classifications[occurrence.id()] = evidence
                elif problem is not None:
                    unresolved_transport.append({"transport_guid": _identity(occurrence), "status": problem})
            lifts = {occurrence.id(): occurrence for occurrence in transports
                     if occurrence.id() in classifications}
        else:
            lifts = {e.id(): e for e in transports if e.PredefinedType == "ELEVATOR"}
        doors = {e.id(): e for e in door_records}
        pairs = defaultdict(dict)
        lifts_by_door = defaultdict(set)
        for lift, door, rel in _direct_edges(model, lifts, doors) if lifts and doors else ():
            pair = pairs[lift].setdefault(door, {})
            pair[rel["relationship_guid"]] = rel
            lifts_by_door[door].add(lift)
        openings = _opening_evidence(model, lifts_by_door)
        rows = []
        for lift_id, lift in lifts.items():
            links = []
            for door_id, relations in pairs[lift_id].items():
                links.append({
                    "door_guid": _identity(doors[door_id]),
                    "association_status": ("multiple_elevators_linked" if len(lifts_by_door[door_id]) > 1
                                           else "direct_relationship_recorded"),
                    "relationships": [relations[k] for k in sorted(relations)],
                    "opening_records": openings[door_id],
                })
            rows.append({"lift_guid": _identity(lift), "occurrence_predefined_type": lift.PredefinedType,
                         "door_link_status": ("direct_door_records_found" if links
                                              else "no_supported_direct_door_record"),
                         "linked_doors": sorted(links, key=lambda x: x["door_guid"])})
            if include_typed_occurrences:
                rows[-1]["classification_evidence"] = classifications[lift_id]
    except ReceiptError:
        raise
    except (RuntimeError, UnicodeError, ValueError, TypeError, AttributeError) as error:
        raise ReceiptError("Could not inspect IFC lift declarations.") from error
    result = {
        "schema": "IFC4", "sha256": actual,
        "evidence_status": "recorded" if rows else "no_explicit_elevator_occurrences",
        "other_transport_occurrences": len(transports) - len(rows),
        "elevators": sorted(rows, key=lambda x: x["lift_guid"]),
        "landing_door_coverage": "unresolved", "served_levels": "unresolved",
        "detail": ("Direct IFC links and opening records do not prove a landing door, served floor, "
                   "operability, or compliance. Missing supported evidence does not prove absence."),
    }
    if include_typed_occurrences:
        result["unresolved_transport_classification"] = sorted(unresolved_transport,
                                                                key=lambda row: row["transport_guid"])
    return result
