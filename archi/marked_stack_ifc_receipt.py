"""Bounded internal framing for the reopened slab inventory and exact IFC bytes."""
from hashlib import sha256
import json
import re

MAX_RECEIPT = 2048
PROFILE = "reviewed_rectangular_slab_ifc4"
_FIELDS = {"profile", "units", "slabs", "ifc_sha256", "bytes"}
_LEVEL_FIELDS = {"level", "top_mm", "through_void"}
_DIM = re.compile(r"-?[0-9]{1,45}(?:/[1-9][0-9]{0,44})?")


def _json(receipt):
    return json.dumps(receipt, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def unframe(raw, max_ifc):
    size = int.from_bytes(raw[:4], "big")
    if not 0 < size <= MAX_RECEIPT or not 0 < len(raw)-4-size <= max_ifc:
        raise ValueError("Invalid IFC receipt framing.")
    meta, data = raw[4:4+size], raw[4+size:]
    receipt = json.loads(meta.decode("ascii"))
    if (type(receipt) is not dict or receipt.keys() != _FIELDS or _json(receipt) != meta
            or receipt["profile"] != PROFILE or receipt["units"] != "mm"
            or type(receipt["bytes"]) is not int or receipt["bytes"] != len(data)
            or receipt["ifc_sha256"] != sha256(data).hexdigest()
            or type(receipt["slabs"]) is not list or len(receipt["slabs"]) != 5):
        raise ValueError("Invalid IFC readback receipt.")
    for i, slab in enumerate(receipt["slabs"], 1):
        if (type(slab) is not dict or slab.keys() != _LEVEL_FIELDS or slab["level"] != f"L{i}"
                or type(slab["top_mm"]) is not str or not _DIM.fullmatch(slab["top_mm"])
                or slab["through_void"] is not (i == 2)):
            raise ValueError("Invalid slab readback.")
    return meta.decode("ascii"), data


def frame(data, report, max_ifc):
    meta = _json({"profile":report["kind"], "units":report["units"], "bytes":report["bytes"],
                  "ifc_sha256":report["ifc_sha256"],
                  "slabs":[{k:slab[k] for k in sorted(_LEVEL_FIELDS)} for slab in report["slabs"]]})
    raw = len(meta).to_bytes(4, "big") + meta + data
    unframe(raw, max_ifc)
    return raw
