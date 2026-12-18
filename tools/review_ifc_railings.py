"""Report actual IFC4 railing declarations, not coverage or compliance."""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "archi"))
from ifc_railing_evidence import ReceiptError, inspect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ifc", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--stair-side-review", type=Path, help="Review expected sides against separately recorded declarations.")
    args = parser.parse_args()
    if not re.fullmatch("[0-9a-f]{64}", args.sha256):
        parser.error("Provide the recorded lowercase SHA-256 digest.")
    try:
        result = inspect(args.ifc, args.sha256, args.stair_side_review)
    except ReceiptError as error:
        print(f"Review refused: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
