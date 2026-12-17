"""Read-only local entry point for explicitly marked multi-level vector PDFs."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "archi"))

from multi_level_vector_review import (MAX_MANIFEST_BYTES, MAX_PDF_BYTES, ReviewDiscrepancy,
                                       review_vector_stack, review_vector_stack_opening_evidence,
                                       review_vector_stack_wall_evidence)


def _bounded(path, max_bytes):
    with path.open("rb") as source:
        data = source.read(max_bytes + 1)
    if not 0 < len(data) <= max_bytes:
        raise ReviewDiscrepancy("Input exceeds the supported size, or is empty.")
    return data


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReviewDiscrepancy("Duplicate JSON evidence field.")
        result[key] = value
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="original bounded vector PDF")
    parser.add_argument("manifest", type=Path, help="explicit reviewed evidence JSON")
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--wall-evidence", action="store_true",
                         help="Require the explicit measured-wall evidence envelope. No wall export.")
    profile.add_argument("--opening-evidence", action="store_true",
                         help="Review a marked hosted plan opening without generating geometry.")
    args = parser.parse_args(argv)
    try:
        pdf = _bounded(args.pdf, MAX_PDF_BYTES)
        manifest = json.loads(_bounded(args.manifest, MAX_MANIFEST_BYTES), object_pairs_hook=_unique)
        if args.opening_evidence:
            reviewer = review_vector_stack_opening_evidence
        elif args.wall_evidence:
            reviewer = review_vector_stack_wall_evidence
        else:
            reviewer = review_vector_stack
        result = reviewer(pdf, manifest)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Review refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
