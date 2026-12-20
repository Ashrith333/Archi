"""Report IFC4 door boundary records for selected spaces without inferring access."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "archi"))
from ifc_space_door_evidence import ReceiptError, inspect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ifc", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--space-guid", action="append", required=True,
                        help="Reviewer-designated IfcSpace GlobalId; may be repeated.")
    args = parser.parse_args()
    try:
        result = inspect(args.ifc, args.sha256, args.space_guid)
    except ReceiptError as error:
        print(f"Review refused: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
