"""Review evidence in one exact local native Archi export, not building compliance."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys

import rhino3dm as rhino


MAX_BYTES = 32 * 1024 * 1024
MAX_OBJECTS = 4000
MAX_LAYERS = 4000
MATERIAL_NOTE = "Archi presentation materials only; not finish specifications."
UNRESOLVED = (
    ("stair_rail", "No supported per-flight or landing rail coverage evidence."),
    ("balcony_guard", "No supported balcony edge and continuous guard evidence."),
    ("balcony_access", "No supported balcony host, door, and clear route evidence."),
    ("lift_door", "No supported served-floor and shaft-face landing door evidence."),
)


def inspect(export, digest, revision):
    """Only report properties verified on the bytes actually parsed."""
    if not re.fullmatch("[0-9a-f]{64}", digest) or type(revision) is not int or revision < 1:
        raise ValueError("Provide an exact SHA-256 and a positive expected saved revision.")
    fd = os.open(export, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as handle:
        meta = os.fstat(handle.fileno())
        if not stat.S_ISREG(meta.st_mode) or not 0 < meta.st_size <= MAX_BYTES:
            raise ValueError("Expected a regular, nonempty export no larger than 32 MiB.")
        data = handle.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Export is empty or exceeds the 32 MiB review limit.")
    actual = sha256(data).hexdigest()
    if actual != digest:
        raise ValueError("Export digest does not match the supplied evidence.")
    doc = rhino.File3dm.FromByteArray(data)
    if (doc is None or doc.ApplicationName != "Archi"
            or doc.Settings.ModelUnitSystem != rhino.UnitSystem.Millimeters
            or doc.Strings.GetValue("archi:revision") != str(revision)):
        raise ValueError("Not a matching Archi millimetre export and saved revision.")
    if (not 0 < len(doc.Objects) <= MAX_OBJECTS or not 0 < len(doc.Layers) <= MAX_LAYERS
            or len(doc.Materials) > MAX_LAYERS):
        raise ValueError("Export tables are empty or exceed the review scope.")
    populated = {}
    for obj in doc.Objects:
        attrs = obj.Attributes
        index = attrs.LayerIndex
        if not 0 <= index < len(doc.Layers):
            raise ValueError("Export object has an invalid layer index.")
        layer = doc.Layers[index]
        slot = layer.RenderMaterialIndex
        mat = doc.Materials[slot] if 0 <= slot < len(doc.Materials) else None
        record = populated.setdefault(index, {"layer": layer.Name, "objects": 0,
                                              "bound_objects": 0, "material": None})
        record["objects"] += 1
        if (attrs.MaterialSource == rhino.ObjectMaterialSource.MaterialFromLayer
                and attrs.GetUserString("archi:layer") == layer.Name
                and mat is not None and mat.Name.strip()):
            record["bound_objects"] += 1
            record["material"] = mat.Name
    layers = list(populated.values())
    unresolved = [{"kind": k, "status": "unresolved", "detail": why} for k, why in UNRESOLVED]
    native_ok = (doc.Strings.GetValue("archi:materials") == MATERIAL_NOTE
                 and all(i["objects"] == i["bound_objects"] for i in layers))
    unresolved.append({
        "kind": "presentation_material",
        "status": "verified_for_export" if native_ok else "unresolved",
        "detail": ("Named native presentation materials are bound on every populated export layer."
                   if native_ok else
                   "At least one binding or presentation provenance marker is missing. Colors alone are insufficient."),
    })
    return {"revision": revision, "sha256": actual, "scope": "supplied_export_populated_layers_only",
            "checks": unresolved, "layers": sorted(layers, key=lambda row: row["layer"]),
            "all_declared_model_checks_verified": False,
            "code_compliance_verified": False, "finish_spec_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--revision", type=int, required=True)
    args = parser.parse_args()
    try:
        report = inspect(args.export, args.sha256, args.revision)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Review refused: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
