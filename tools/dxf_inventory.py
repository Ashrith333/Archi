"""Read-only DXF inventory. Reports declarations, never design geometry."""
import argparse
from collections import Counter
import io
import json
import os
import stat
import sys

try:
    import ezdxf
except ImportError:
    ezdxf = None

MAX_BYTES = 2 * 1024 * 1024
MAX_TAGS = 50_000
MAX_ENTITIES = 10_000
UNITS = {0: "unitless", 1: "inch", 2: "foot", 3: "mile", 4: "millimetre",
         5: "centimetre", 6: "metre", 7: "kilometre", 21: "US survey foot"}


def read_local(path):
    if path == "-":
        return sys.stdin.buffer.read(MAX_BYTES + 1)
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags), "rb") as source:
        status = os.fstat(source.fileno())
        if not stat.S_ISREG(status.st_mode) or status.st_size > MAX_BYTES:
            raise ValueError("expected a bounded regular DXF file")
        return source.read(MAX_BYTES + 1)


def inventory(data):
    if not data or len(data) > MAX_BYTES or b"\0" in data:
        raise ValueError("expected ASCII-form DXF up to 2 MiB; binary/DWG unsupported")
    raw = data.decode("utf-8", errors="strict")
    lines = raw.splitlines()
    if len(lines) % 2 or len(lines) > MAX_TAGS * 2:
        raise ValueError("invalid or too many DXF tags")
    if not lines or lines[-2].strip() != "0" or lines[-1].strip() != "EOF":
        raise ValueError("missing DXF EOF")
    if any(len(line) > 4096 for line in lines):
        raise ValueError("DXF line exceeds 4096 characters")
    # ezdxf normalizes/defaults the header; record only the explicitly authored tag.
    header = False
    declarations = []
    for i in range(0, len(lines), 2):
        code, value = lines[i].strip(), lines[i + 1].strip()
        if code == "0" and value == "SECTION":
            header = (
                i + 3 < len(lines) and lines[i + 2].strip() == "2"
                and lines[i + 3].strip() == "HEADER"
            )
        elif code == "0" and value == "ENDSEC":
            header = False
        elif header and code == "9" and value == "$INSUNITS":
            if i + 3 >= len(lines) or lines[i + 2].strip() != "70":
                raise ValueError("malformed $INSUNITS")
            declarations.append(int(lines[i + 3].strip()))
    if len(declarations) > 1:
        raise ValueError("multiple $INSUNITS declarations")
    doc = ezdxf.read(io.StringIO(raw))
    model = doc.modelspace()
    papers = [space for space in doc.layouts if space.name != model.name]
    layout_blocks = {space.block_record_handle for space in [model, *papers]}
    blocks = [block for block in doc.blocks if block.block_record_handle not in layout_blocks]
    remaining = MAX_ENTITIES

    def scan(space):
        nonlocal remaining
        types, layers = Counter(), Counter()
        inserts, dimensions = [], []
        for entity in space:
            remaining -= 1
            if remaining < 0:
                raise ValueError("DXF entity count exceeds limit")
            kind, layer = entity.dxftype(), entity.dxf.get("layer", "0")
            types[kind] += 1
            layers[layer] += 1
            ref = {"handle": entity.dxf.handle, "layer": layer}
            if kind == "INSERT":
                inserts.append({**ref, "block": entity.dxf.name,
                                "transform": "not evaluated",
                                "nested_geometry": "not expanded"})
            elif kind == "DIMENSION":
                dimensions.append({**ref, "text_override": entity.dxf.get("text", None),
                                   "cached_measurement": repr(entity.dxf.get("actual_measurement", None)),
                                   "geometry_authority": False})
        return {"name": space.name, "entity_count": sum(types.values()),
                "entity_types": dict(types), "layer_counts": dict(layers),
                "inserts": inserts, "dimensions": dimensions}

    unit = declarations[0] if declarations else None
    return {
        "status": "inventory_only", "geometry_authority": False,
        "dxf_version": doc.dxfversion, "units": {
            "source": "$INSUNITS" if declarations else None, "code": unit,
            "name": UNITS.get(unit), "authoritative_scale": False,
        },
        "declared_layers": sorted(layer.dxf.name for layer in doc.layers),
        "model_space": scan(model), "paper_spaces": [scan(space) for space in papers],
        "block_definitions": [scan(space) for space in blocks],
        "limitations": ["No unit conversion or geometric measurement.",
                        "Dimension text and cached measurements are unverified metadata.",
                        "No transformed/nested INSERT expansion, xref loading, or mesh generation.",
                        "No DWG, binary DXF, legacy non-UTF-8 encodings, repair, or project writes."],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="DXF file or - for stdin")
    args = parser.parse_args()
    if ezdxf is None:
        print("DXF preflight refused: install requirements-dxf-preflight.txt.", file=sys.stderr)
        return 2
    try:
        result = inventory(read_local(args.input))
    except Exception as exc:
        # No raw source fragments or paths in errors; no partial JSON is emitted.
        print("DXF preflight refused: " + type(exc).__name__, file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
