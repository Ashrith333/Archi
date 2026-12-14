"""Read-only scan broker. It does not import PyMuPDF into the web process."""
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

from bounded_preview_worker import PreviewWorkerError, run_preview_worker

FIELDS = ("source", "pdf_sha256", "png_sha256", "image_width", "image_height",
          "width", "height", "rotation", "display_width", "display_height")
HEX = re.compile(r"[a-f0-9]{64}")

@dataclass(frozen=True, slots=True)
class Preview:
    source: str
    pdf_sha256: str
    png_sha256: str
    image_width: int
    image_height: int
    width: int
    height: int
    rotation: int
    display_width: int
    display_height: int
    png: bytes = field(repr=False)

def _check(truth):
    if not truth:
        raise PreviewWorkerError("The scan processor returned an invalid preview.")

def _packet(data, encoded):
    size = int.from_bytes(encoded[:4], "big")
    _check(1 <= size <= 2048 and len(encoded) >= 4 + size)
    def unique(rows):
        out = dict(rows)
        _check(len(out) == len(rows))
        return out
    try:
        head = json.loads(encoded[4:4+size].decode("ascii"), object_pairs_hook=unique)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise PreviewWorkerError("The scan processor returned invalid metadata.") from exc
    raw = encoded[4+size:]
    _check(type(head) is dict)
    if set(head) == {"error"}:
        message = head["error"]
        _check(not raw and type(message) is str and 1 <= len(message) <= 160 and message.isascii() and message.isprintable())
        raise PreviewWorkerError(message)
    _check(set(head) == set(FIELDS))
    _check(all(type(head[k]) is str and HEX.fullmatch(head[k]) for k in FIELDS[:3]))
    _check(all(type(head[k]) is int and 1 <= head[k] <= 8192 for k in FIELDS[3:] if k != "rotation"))
    turn = head["rotation"]
    _check(type(turn) is int and turn in (0, 90, 180, 270))
    iw, ih, w, h, dw, dh = (head[k] for k in ("image_width", "image_height", "width", "height", "display_width", "display_height"))
    _check(iw*ih <= 8_000_000 and w*h <= 4_000_000 and (dw, dh) == ((h, w) if turn in (90, 270) else (w, h)))
    if iw*ih > 4_000_000:
        _check((iw, ih) == (2*w, 2*h))
    else:
        _check((iw, ih) == (w, h))
    _check(raw[:16] == b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" and len(raw) >= 45 and
           raw[24:26] == b"\x08\x02" and raw[-12:] == b"\x00\x00\x00\x00IEND\xaeB\x60\x82")
    _check((int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")) == (dw, dh))
    pdf_hash,png_hash=sha256(data).hexdigest(),sha256(raw).hexdigest()
    identity=("full-page-scan-v1",pdf_hash,png_hash,iw,ih,w,h,turn,dw,dh)
    _check(pdf_hash == head["pdf_sha256"] and png_hash == head["png_sha256"] and
           sha256(repr(identity).encode("ascii")).hexdigest() == head["source"])
    return Preview(**head, png=raw)

def preview_scan(payload):
    child=Path(__file__).resolve().with_name("scan_preview_child.py")
    if not child.is_file():
        raise PreviewWorkerError("The local scan processor is unavailable.")
    encoded=run_preview_worker((sys.executable, "-I", "-B", str(child)), payload, cwd=child.parent)
    return _packet(payload, encoded)
