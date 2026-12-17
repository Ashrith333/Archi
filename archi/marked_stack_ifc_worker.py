"""Isolated slab-only IFC4 download worker; never creates a disk export."""
import json
from pathlib import Path
import resource
import sys


def main():
    # Apply bounds before importing the native IFC/OpenCASCADE dependencies.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from marked_stack_worker import _constant, _limit, _unique
    for kind, cap in ((resource.RLIMIT_CPU, 14), (resource.RLIMIT_AS, 2 * 1024**3),
                      (resource.RLIMIT_NOFILE, 64), (resource.RLIMIT_FSIZE, 0),
                      (resource.RLIMIT_CORE, 0)):
        _limit(kind, cap)
    from multi_level_vector_ifc import MAX_IFC_BYTES, build_verified_ifc
    from multi_level_vector_review import MAX_MANIFEST_BYTES, MAX_PDF_BYTES
    raw = sys.stdin.buffer.read(MAX_PDF_BYTES + MAX_MANIFEST_BYTES + 5)
    try:
        n = int.from_bytes(raw[:4], "big")
        if not 1 <= n <= MAX_PDF_BYTES or not 1 <= len(raw)-4-n <= MAX_MANIFEST_BYTES:
            raise ValueError
        manifest = json.loads(raw[4+n:].decode("utf-8"), object_pairs_hook=_unique, parse_constant=_constant)
        data, report = build_verified_ifc(raw[4:4+n], manifest)
        if not 0 < len(data) <= MAX_IFC_BYTES or report["bytes"] != len(data):
            raise ValueError
    except (ValueError, TypeError, RuntimeError, AttributeError, OSError):
        return 2
    sys.stdout.buffer.write(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
