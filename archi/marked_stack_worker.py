"""Bounded fixed-argv worker for the local marked-plan reviewer."""
import json
from pathlib import Path
import resource
import sys


def _limit(kind, ceiling):
    soft, hard = resource.getrlimit(kind)
    bound = min(v for v in (soft, hard, ceiling) if v != resource.RLIM_INFINITY)
    resource.setrlimit(kind, (bound, bound))


def _unique(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError
    return out


def _constant(_):
    raise ValueError


def main():
    for kind, cap in ((resource.RLIMIT_CPU, 5), (resource.RLIMIT_AS, 768*1024*1024),
                      (resource.RLIMIT_NOFILE, 64), (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CORE, 0)):
        _limit(kind, cap)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from multi_level_vector_review import (
        MAX_MANIFEST_BYTES, MAX_PDF_BYTES, review_vector_stack,
        review_vector_stack_wall_evidence, review_vector_stack_opening_evidence,
    )
    reviewers = {
        (): review_vector_stack,
        ("walls",): review_vector_stack_wall_evidence,
        ("opening",): review_vector_stack_opening_evidence,
    }
    data = sys.stdin.buffer.read(MAX_PDF_BYTES + MAX_MANIFEST_BYTES + 5)
    try:
        reviewer = reviewers.get(tuple(sys.argv[1:]))
        if reviewer is None:
            raise ValueError
        n = int.from_bytes(data[:4], "big")
        if not 1 <= n <= MAX_PDF_BYTES or not 1 <= len(data)-4-n <= MAX_MANIFEST_BYTES:
            raise ValueError
        manifest = json.loads(data[4+n:].decode("utf-8"), object_pairs_hook=_unique, parse_constant=_constant)
        result = reviewer(data[4:4+n], manifest)
    except (ValueError, TypeError, RecursionError, OverflowError):
        result = {"refused": True}
    sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
