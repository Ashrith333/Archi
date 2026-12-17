"""Report narrowly scoped semantic IFC4 material links, never implied finishes."""
from hashlib import sha256

from ifc_railing_evidence import _identity
from ifc_transfer_receipt import ReceiptError, _bytes, ifcopenshell

CLASSES = ("IfcWall", "IfcSlab", "IfcDoor", "IfcWindow", "IfcRailing")
LIMIT = 4096
_LEGACY_STYLE = {"IfcDoor": ("IfcDoorStyle",), "IfcWindow": ("IfcWindowStyle",)}
_MATERIAL_SELECT = ("IfcMaterialDefinition", "IfcMaterialList", "IfcMaterialUsageDefinition")


def _materials(obj):
    return sorted((rel for rel in obj.HasAssociations
                   if rel.is_a("IfcRelAssociatesMaterial")), key=_identity)


def _material_refs(relations):
    refs = []
    for rel in relations:
        item = rel.RelatingMaterial
        refs.append({
            "relationship_guid": _identity(rel),
            "definition_step_id": item.id() if item else None,
            "definition_class": item.is_a() if item else None,
        })
    return refs


def _presentation(obj):
    # Only direct representation items, not nested mapped geometry or display layers.
    shape = obj.Representation
    return bool(shape and any(item.StyledByItem
                              for rep in shape.Representations for item in rep.Items))


def _valid_material(rel, *, on_type=False):
    material = rel.RelatingMaterial
    return (material is not None
            and any(material.is_a(c) for c in _MATERIAL_SELECT)
            and not (on_type and material.is_a("IfcMaterialUsageDefinition")))


def _row(obj, kind):
    direct = _materials(obj)
    typed_by = sorted(obj.IsTypedBy, key=_identity)
    typ = typed_by[0].RelatingType if len(typed_by) == 1 else None
    # IFC4 permits legacy door/window styles as material carriers as well.
    supported_types = (kind + "Type",) + _LEGACY_STYLE.get(kind, ())
    valid_type = bool(typ and any(typ.is_a(c) for c in supported_types))
    inherited = _materials(typ) if valid_type else []
    styled = _presentation(obj)
    chosen = None
    if len(direct) > 1 or (direct and not _valid_material(direct[0])):
        status = "ambiguous"
    elif direct:
        # IFC4 occurrence material takes precedence over an assigned type material.
        status, chosen = "occurrence", direct[0]
    elif (typed_by and not valid_type) or len(inherited) > 1:
        status = "ambiguous"
    elif inherited:
        if not _valid_material(inherited[0], on_type=True):
            status = "ambiguous"
        else:
            status, chosen = "type", inherited[0]
    else:
        status = "presentation_only_observed" if styled else "no_assignment_found"
    return {
        "element_guid": _identity(obj),
        "ifc_class": obj.is_a(),
        "status": status,
        "occurrence_material_links": _material_refs(direct),
        "type_link_guids": [_identity(rel) for rel in typed_by],
        "type_guid": _identity(typ) if valid_type else None,
        "type_material_links": _material_refs(inherited),
        "selected_material_relationship_guid": _identity(chosen) if chosen else None,
        "direct_item_style_observed": styled,
    }


def inspect(path, expected_sha256):
    if ifcopenshell is None:
        raise ReceiptError("Install requirements-ifc.txt for this review.")
    data = _bytes(path)
    actual = sha256(data).hexdigest()
    if actual != expected_sha256:
        raise ReceiptError("Input IFC does not match the recorded digest.")
    try:
        model = ifcopenshell.file.from_string(data.decode("utf-8-sig"))
        if model.schema_identifier != "IFC4":
            raise ReceiptError("Only IFC4 source evidence is supported.")
        if len(model.by_type("IfcProject")) != 1:
            raise ReceiptError("Expected exactly one IFC project.")
        groups = [(kind, model.by_type(kind)) for kind in CLASSES]
        if sum(len(objects) for _, objects in groups) > LIMIT:
            raise ReceiptError("Too many supported IFC occurrences for this report.")
        seen = set()
        for entity in model.by_type("IfcRoot"):
            guid = _identity(entity)
            if guid in seen:
                raise ReceiptError("Duplicate IFC identity makes the report ambiguous.")
            seen.add(guid)
        rows = [_row(obj, kind) for kind, objects in groups for obj in objects]
    except ReceiptError:
        raise
    except (RuntimeError, ValueError, TypeError, AttributeError, UnicodeError) as error:
        raise ReceiptError("Could not inspect IFC material declarations.") from error
    return {
        "sha256": actual,
        "schema": "IFC4",
        "supported_classes": list(CLASSES),
        "elements": sorted(rows, key=lambda row: row["element_guid"]),
        "detail": ("These are declared assignment links, not material composition, "
                   "finish approval or physical verification. A style is not an "
                   "assignment; missing links do not establish missing physical material."),
    }
