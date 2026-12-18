"""Bounded stdin worker for the same arithmetic used by the witness CLI."""
import json
from pathlib import Path
import resource
import sys


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from dimension_witnesses import LIMIT, compare
    from marked_stack_worker import _limit
    for kind, cap in ((resource.RLIMIT_CPU, 5), (resource.RLIMIT_AS, 256 * 1024**2),
                      (resource.RLIMIT_NOFILE, 32), (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CORE, 0)):
        _limit(kind, cap)
    try:
        expected_digest = sys.stdin.buffer.read(64).decode("ascii")
        reply = compare(sys.stdin.buffer.read(LIMIT + 1), expected_digest)
    except (ValueError, UnicodeError, RecursionError):
        reply = {"refused": True}
    print(json.dumps(reply))


if __name__ == "__main__":
    main()
