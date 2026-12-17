"""Print a read-only IFC transfer receipt as JSON to standard output."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "archi"))

from ifc_transfer_receipt import ReceiptError, transfer_receipt


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("destination", type=Path)
    args = cli.parse_args(argv)
    try:
        report = transfer_receipt(args.source, args.destination)
    except ReceiptError as exc:
        cli.exit(2, f"IFC receipt: {exc}\n")
    print(json.dumps(report, allow_nan=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
