"""Compare two open IFC snapshots without geometry or identity inference."""
import hashlib
import os
from pathlib import Path
import re
import stat

try:
    import ifcopenshell
    from ifcopenshell.util.unit import calculate_unit_scale
except ImportError:
    ifcopenshell = None
    calculate_unit_scale = None

MAX_IFC_BYTES = 32 * 1024 * 1024
KINDS = ("IfcBuildingStorey", "IfcWall", "IfcSlab", "IfcOpeningElement", "IfcRelVoidsElement")
GUID = re.compile(r"[0-3][0-9A-Za-z_$]{21}", flags=re.ASCII)


class ReceiptError(ValueError):
    """Invalid or out-of-scope input."""


def _bytes(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ReceiptError("Input must be a regular file.")
            data = stream.read(MAX_IFC_BYTES + 1)
    except OSError as exc:
        raise ReceiptError("Could not read regular IFC input.") from exc
    return validate_step_bytes(data)


def validate_step_bytes(data):
    """Validate the bounded plain STEP envelope before model parsing."""
    if not isinstance(data, bytes) or len(data) > MAX_IFC_BYTES or not data.startswith(b"ISO-10303-21;"):
        raise ReceiptError("Expected plain ISO-10303-21 IFC within the size limit.")
    if not data.rstrip().endswith(b"END-ISO-10303-21;"):
        raise ReceiptError("Missing end-of-file marker.")
    return data


def _snapshot(path):
    if ifcopenshell is None:
        raise ReceiptError("Install requirements-ifc.txt for this receipt.")
    data = _bytes(path)
    try:
        model = ifcopenshell.file.from_string(data.decode("utf-8-sig"))
        roots = {}
        groups = {kind: set() for kind in KINDS}
        for entity in model.by_type("IfcRoot"):
            guid = entity.GlobalId
            if not isinstance(guid, str) or not GUID.fullmatch(guid) or guid in roots:
                raise ReceiptError("Invalid or duplicate IFC GlobalId; matching is unsafe.")
            roots[guid] = entity
            for kind in groups:
                if entity.is_a(kind):
                    groups[kind].add(guid)
        projects = model.by_type("IfcProject")
        length_units = [u for u in projects[0].UnitsInContext.Units
                        if getattr(u, "UnitType", None) == "LENGTHUNIT"] if (
                            len(projects) == 1 and projects[0].UnitsInContext) else []
        length_scale = (calculate_unit_scale(model) * 1000
                        if len(length_units) == 1 else None)
        records = {}
        for guid, entity in roots.items():
            row = {"ifc_class": entity.is_a(), "name": entity.Name}
            if entity.is_a("IfcBuildingStorey"):
                value = getattr(entity, "Elevation", None)
                row["declared_elevation_mm"] = (round(value * length_scale, 6)
                    if value is not None and length_scale is not None else None)
            if entity.is_a("IfcRelVoidsElement"):
                host = entity.RelatingBuildingElement
                opening = entity.RelatedOpeningElement
                if (host is None or opening is None or not host.is_a("IfcElement")
                        or not opening.is_a("IfcFeatureElementSubtraction")):
                    raise ReceiptError("Malformed hosted-void relation.")
                row.update(host_id=host.GlobalId, opening_id=opening.GlobalId)
            records[guid] = row
        if not projects:
            raise ReceiptError("Missing IfcProject.")
    except ReceiptError:
        raise
    except (RuntimeError, UnicodeError, ValueError, TypeError, AttributeError) as exc:
        raise ReceiptError("IFC could not be read.") from exc
    return {"sha256": hashlib.sha256(data).hexdigest(), "schema": model.schema_identifier,
            "bytes": len(data)}, groups, records


def _edges(groups, records):
    result = {}
    for guid in groups["IfcRelVoidsElement"]:
        row = records[guid]
        result.setdefault((row["host_id"], row["opening_id"]), set()).add(guid)
    return result


def transfer_receipt(source: Path, destination: Path):
    """Return deterministic JSON-ready receipt; only same GlobalIds match."""
    src, src_groups, src_rows = _snapshot(source)
    dst, dst_groups, dst_rows = _snapshot(destination)
    kinds = {}
    for kind in KINDS:
        old, new = src_groups[kind], dst_groups[kind]
        relevant = old | new
        matches = []
        for guid in sorted(relevant & src_rows.keys() & dst_rows.keys()):
            before, after = src_rows[guid], dst_rows[guid]
            # Null placement/elevation is unknown, not an export geometry test.
            changes = {field: {"source": before.get(field), "destination": after.get(field)}
                       for field in sorted(before.keys() | after.keys())
                       if before.get(field) != after.get(field)}
            matches.append({"global_id": guid, "field_changes": changes})
        kinds[kind] = {
            "source_count": len(old), "destination_count": len(new),
            "net_count_change": len(new) - len(old),
            "global_id_matches": matches,
            "source_ids_not_found": [{"global_id": guid, **src_rows[guid]}
                                     for guid in sorted(old - dst_rows.keys())],
            "destination_ids_not_found_in_source": [{"global_id": guid, **dst_rows[guid]}
                                                    for guid in sorted(new - src_rows.keys())],
        }
    old_edges, new_edges = _edges(src_groups, src_rows), _edges(dst_groups, dst_rows)
    topology = []
    for host_id, opening_id in sorted(old_edges.keys() | new_edges.keys()):
        pair = host_id, opening_id
        topology.append({
            "host_global_id": host_id, "opening_global_id": opening_id,
            "source_relation_ids": sorted(old_edges.get(pair, ())),
            "destination_relation_ids": sorted(new_edges.get(pair, ())),
            "host_global_id_present_in_destination": host_id in dst_rows,
            "opening_global_id_present_in_destination": opening_id in dst_rows,
        })
    return {
        "receipt_version": 1, "source": src, "destination": dst,
        "by_ifc_type": kinds, "hosted_void_endpoint_pairs": topology,
        "limits": [
            "Unmatched IDs may be removed, replaced, or regenerated; no inferred identity.",
            "Endpoint pairs compare exact global IDs, independent of relation global IDs.",
            "Only selected metadata and topology are compared; no geometry, placement, schema validation, or compliance certification.",
            "The files alone do not establish what happened at any intermediate stage.",
        ],
    }
