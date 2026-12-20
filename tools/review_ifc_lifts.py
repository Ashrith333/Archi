"""Report actual IFC4 lift-to-door relationship records, not landing coverage or compliance."""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "archi"))
from ifc_lift_evidence import ReceiptError, inspect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ifc", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--include-typed-occurrences", action="store_true",
                        help="Also report explicit assigned elevator types on unset occurrences.")
    args = parser.parse_args()
    if not re.fullmatch("[0-9a-f]{64}", args.sha256):
        parser.error("Provide the recorded lowercase SHA-256 digest.")
    try:
        result = inspect(args.ifc, args.sha256, include_typed_occurrences=args.include_typed_occurrences)
    except ReceiptError as error:
        print(f"Review refused: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
