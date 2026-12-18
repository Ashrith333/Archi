"""Read-only exact comparison of manually transcribed plot/written spans."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "archi"))
from dimension_witnesses import LIMIT, compare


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
