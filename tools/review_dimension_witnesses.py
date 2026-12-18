"""Read-only exact comparison of manually transcribed plot/written spans."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

FIELDS = ("site_x", "site_y", "building_x", "building_y")
LIMIT = 32_768


def pairs(items):
    out = {}
    for key, value in items:
        if key in out:
            raise ValueError("duplicate manifest key")
        out[key] = value
    return out


def span(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?", value):
        raise ValueError("spans must be bounded positive decimal strings")
    result = Fraction(value)
    if result <= 0:
        raise ValueError("spans must be positive")
    return result


def compare(raw, expected):
    digest = sha256(raw).hexdigest()
    if len(raw) > LIMIT or expected != digest:
        raise ValueError("manifest size or SHA-256 mismatch")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs)
    if not isinstance(data, dict) or set(data) != {"profile", "plot_unit", "written_unit", "panels"}:
        raise ValueError("unsupported manifest fields")
    if (data["profile"], data["plot_unit"], data["written_unit"]) != ("archi-witness-v1", "pt", "mm"):
        raise ValueError("expected archi-witness-v1 points and millimetres")
    panels = data["panels"]
    if not isinstance(panels, dict) or not 1 <= len(panels) <= 8:
        raise ValueError("expected one to eight identified panels")
    seen = set()
    rows = {}
    for panel, marks in sorted(panels.items()):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", panel) or not isinstance(marks, dict) or set(marks) != set(FIELDS):
            raise ValueError("each panel needs four labelled site/building axis witnesses")
        values = {}
        for name, pair in marks.items():
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("expected [plot_pt, written_mm] for each witness")
            values[name] = tuple(map(span, pair))
        scales = {name: written / drawn for name, (drawn, written) in values.items()}
        seen.update(scales.values())
        rows[panel] = {
            "exact_single_panel_scale_exists": len(set(scales.values())) == 1,
            "anchors": {
                anchor: {
                    "mm_per_pt_exact": str(scales[anchor]),
                    "plot_minus_written_mm_exact": {
                        name: str(values[name][0] * scales[anchor] - values[name][1]) for name in FIELDS
                    },
                } for anchor in FIELDS
            },
        }
    return {
        "profile": data["profile"], "manifest_sha256": digest, "panels": rows,
        "exact_shared_scale_exists": len(seen) == 1,
        "status": "nominal_consistency_only" if len(seen) == 1 else "nominal_witness_conflict",
        "measurement_provenance": "manual_transcription_not_verified",
        "authority": {"site": "unresolved", "building_footprint": "unresolved", "structural_grid": "unresolved"},
        "can_construct_model": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--sha256", required=True, help="expected digest of the exact manifest bytes")
    args = parser.parse_args()
    try:
        with args.manifest.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
        result = compare(raw, args.sha256)
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        print(f"Witness comparison refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
