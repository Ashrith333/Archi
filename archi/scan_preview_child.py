"""Fixed local subprocess entry point for bounded single-page scan inspection."""
from dataclasses import fields
from pathlib import Path
import json
import resource
import sys

def _limit(kind, ceiling):
    soft, hard = resource.getrlimit(kind)
    bound = min(v for v in (soft, hard, ceiling) if v != resource.RLIM_INFINITY)
    resource.setrlimit(kind, (bound, bound))

def main():
    _limit(resource.RLIMIT_CPU, 5)
    _limit(resource.RLIMIT_AS, 768 * 1024 * 1024)
    _limit(resource.RLIMIT_NOFILE, 64)
    _limit(resource.RLIMIT_FSIZE, 0)
    _limit(resource.RLIMIT_CORE, 0)
    # Python is launched in isolated mode; load this one trusted sibling module.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from scan_preflight import MAX_BYTES, ScanError, preview_pdf
    data = sys.stdin.buffer.read(MAX_BYTES + 1)
    try:
        result = preview_pdf(data)
        header = {f.name: getattr(result, f.name) for f in fields(result) if f.name != "png"}
        png = result.png
    except ScanError as exc:
        header, png = {"error": str(exc)}, b""
    encoded = json.dumps(header, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    assert len(encoded) <= 2048
    sys.stdout.buffer.write(len(encoded).to_bytes(4, "big"))
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.write(png)

if __name__ == "__main__":
    main()
