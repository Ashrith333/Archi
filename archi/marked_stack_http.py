"""Local marked-plan evidence review and explicit, in-memory IFC4 download."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import threading
import time

from bounded_preview_worker import PreviewWorkerError, run_preview_worker
from dimension_witnesses import LIMIT as WITNESS_LIMIT
from marked_stack_ifc_receipt import MAX_RECEIPT, unframe

PAGE = "/review-marked-stack"
REVIEW = "/api/review-marked-stack"
DOWNLOAD = "/api/download-marked-stack-ifc"
WITNESSES = "/api/review-dimension-witnesses"
WITNESS_HASH = "X-Archi-Witness-SHA256"
REVIEW_MODE = "X-Archi-Review-Mode"
REVIEW_PROFILES = {
    "": ("multi_level_vector_review", "reviewed-vector-stack-v1"),
    "walls": ("multi_level_vector_wall_evidence", "reviewed-vector-stack-walls-v1"),
    "opening": ("multi_level_vector_opening_evidence", "reviewed-vector-stack-host-opening-v1"),
}
MAX_IFC = 256 * 1024
CONFIRM = "five-level-slab-ifc4"
ASSETS = {
    "/review-dimension-witnesses": ("dimension-witnesses.html", "text/html; charset=utf-8"),
    "/review-dimension-witnesses.js": ("dimension-witnesses.js", "text/javascript; charset=utf-8"),
    PAGE: ("marked-stack.html", "text/html; charset=utf-8"),
    PAGE + ".js": ("marked-stack.js", "text/javascript; charset=utf-8"),
    PAGE + ".css": ("marked-stack.css", "text/css; charset=utf-8"),
}
MAX_PDF = 256 * 1024
MAX_MANIFEST = 32 * 1024
_CAP = MAX_PDF + MAX_MANIFEST + 4
_LOCK = threading.BoundedSemaphore(1)
_CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "form-action 'none'; base-uri 'none'; worker-src 'none'; frame-ancestors 'none'")


def _body(handler, length):
    end = time.monotonic() + 8
    buf = bytearray()
    while len(buf) < length:
        left = end - time.monotonic()
        if left <= 0:
            raise ValueError
        handler.connection.settimeout(left)
        chunk = handler.rfile.read1(min(65536, length - len(buf)))
        if not chunk:
            raise ValueError
        buf.extend(chunk)
    handler.connection.settimeout(8)
    return bytes(buf)


def serve(handler, method, path, static):
    handler.close_connection = True
    headers = handler.headers

    def error(reason, status=422):
        return handler.json({"error": reason}, status)

    if handler.path != path:
        return error("This review does not accept URL options.")
    lengths, types = [headers.get_all(key, []) for key in ("Content-Length", "Content-Type")]
    hosts = headers.get_all("Host", [])
    origins = headers.get_all("Origin", [])
    sites = headers.get_all("Sec-Fetch-Site", [])
    allowed = {f"{host}:{handler.server.server_port}" for host in ("127.0.0.1", "localhost", "[::1]")}
    if (len(hosts) != 1 or hosts[0] not in allowed or
            origins not in ([], ["http://" + hosts[0]]) or
            sites not in ([], ["same-origin"], ["none"])):
        return error("Open this review on the same loopback address.", 403)
    if "Transfer-Encoding" in headers or "Content-Encoding" in headers:
        return error("Send one unencoded request.")
    if method == "GET" and path in ASSETS:
        if types or lengths not in ([], ["0"]):
            return error("The review page does not accept an upload.")
        file, media = ASSETS[path]
        return handler.send_bytes((static / file).read_bytes(), media, headers={
            "Content-Security-Policy": _CSP, "Referrer-Policy": "no-referrer",
        })
    if method == "POST" and path == WITNESSES:
        digests = headers.get_all(WITNESS_HASH, [])
        if (len(lengths) != 1 or not re.fullmatch(r"[1-9][0-9]{0,4}", lengths[0]) or
                int(lengths[0]) > WITNESS_LIMIT or types != ["application/json"] or
                len(digests) != 1 or not re.fullmatch(r"[a-f0-9]{64}", digests[0])):
            return error("Supply one transcription JSON up to 32 KiB and its recorded SHA-256.")
        if not _LOCK.acquire(blocking=False):
            return error("Another drawing review is running. Try again shortly.", 503)
        try:
            reply, status = _compare_witnesses(handler, int(lengths[0]), digests[0])
        finally:
            _LOCK.release()
        return handler.json(reply, status)
    if method != "POST" or path not in (REVIEW, DOWNLOAD):
        raise FileNotFoundError
    if (len(lengths) != 1 or not re.fullmatch(r"[1-9][0-9]{0,5}", lengths[0]) or
            not 6 <= int(lengths[0]) <= _CAP or types != ["application/octet-stream"]):
        return error("Supply one PDF up to 256 KiB and one review manifest up to 32 KiB.")
    modes = headers.get_all(REVIEW_MODE, [])
    if modes and (path != REVIEW or modes not in (["walls"], ["opening"])):
        return error("Select one supported evidence mode.")
    if path == DOWNLOAD and headers.get_all("X-Archi-Confirm", []) != [CONFIRM]:
        return error("Explicit confirmation is required for the slab-only IFC4 download.")
    if not _LOCK.acquire(blocking=False):
        return error("Another marked drawing review is running. Try again shortly.", 503)
    try:
        reply, status = (_review if path == REVIEW else _download)(handler, int(lengths[0]))
    finally:
        # A client may send the next request before the previous HTTP write
        # returns. The slot covers only bounded input and worker processing.
        _LOCK.release()
    if path == DOWNLOAD and status == 200:
        data, meta = reply
        return handler.send_bytes(data, "application/octet-stream", headers=meta)
    return handler.json(reply, status)


def _receive(handler, length):
    try:
        payload = _body(handler, length)
    except (ValueError, OSError):
        raise ValueError("Upload incomplete. Select both files and try again.") from None
    n = int.from_bytes(payload[:4], "big")
    if not 1 <= n <= MAX_PDF or not 1 <= len(payload)-4-n <= MAX_MANIFEST:
        raise ValueError("The review requires one complete bounded PDF and JSON manifest.")
    return payload, n


def _review(handler, length):
    def refuse(reason):
        return {"error": reason}, 422
    try:
        payload, n = _receive(handler, length)
    except ValueError as exc:
        return refuse(str(exc))
    child = Path(__file__).resolve().with_name("marked_stack_worker.py")
    mode = handler.headers.get(REVIEW_MODE, "")
    args = (mode,) if mode else ()
    try:
        result = json.loads(run_preview_worker(
            (sys.executable, "-I", "-B", str(child), *args), payload,
            cwd=child.parent, output_limit=8192, timeout=8,
        ))
    except (PreviewWorkerError, ValueError, RecursionError):
        return refuse("The local reviewer could not verify these files.")
    if type(result) is not dict:
        return refuse("The local reviewer could not verify these files.")
    if result == {"refused": True}:
        return refuse("The PDF and manifest did not prove the supported marked drawing profile.")
    if ((result.get("kind"), result.get("profile")) != REVIEW_PROFILES[mode] or
            result.get("status") != "evidence_only" or result.get("can_generate_geometry") is not False or
            result.get("pdf_sha256") != sha256(payload[4:4+n]).hexdigest()):
        return refuse("The local reviewer returned inconsistent evidence.")
    result["manifest_sha256"] = sha256(payload[4+n:]).hexdigest()
    return result, 200


def _download(handler, length):
    try:
        payload, n = _receive(handler, length)
    except ValueError as exc:
        return {"error":str(exc)}, 422
    refused = ({"error":"No IFC4 was generated. Verify both files and local optional IFC4 support."}, 422)
    child = Path(__file__).resolve().with_name("marked_stack_ifc_worker.py")
    try:
        framed = run_preview_worker(
            (sys.executable, "-I", "-B", str(child)), payload,
            cwd=child.parent, output_limit=4 + MAX_RECEIPT + MAX_IFC, timeout=18,
        )
        receipt, data = unframe(framed, MAX_IFC)
    except (PreviewWorkerError, ValueError, RecursionError):
        return refused
    if not data.startswith(b"ISO-10303-21;") or not data.rstrip().endswith(b"END-ISO-10303-21;"):
        return refused
    return (data, {
        "Content-Disposition": 'attachment; filename="archi-five-level-slabs.ifc"',
        "X-Archi-Pdf-Sha256": sha256(payload[4:4+n]).hexdigest(),
        "X-Archi-Manifest-Sha256": sha256(payload[4+n:]).hexdigest(),
        "X-Archi-Ifc-Sha256": sha256(data).hexdigest(),
        "X-Archi-Ifc-Readback": receipt,
    }), 200


def _compare_witnesses(handler, length, expected_digest):
    try:
        data = _body(handler, length)
        worker = Path(__file__).resolve().with_name("dimension_witness_worker.py")
        reply = json.loads(run_preview_worker(
            (sys.executable, "-I", "-B", str(worker)), expected_digest.encode("ascii") + data,
            cwd=worker.parent, output_limit=48 * 1024, timeout=8,
        ))
    except (ValueError, OSError, PreviewWorkerError, RecursionError):
        return {"error": "The local comparator could not read the transcription."}, 422
    if (not isinstance(reply, dict) or reply.get("manifest_sha256") != expected_digest or
            reply.get("measurement_provenance") != "manual_transcription_not_verified" or
            reply.get("can_construct_model") is not False):
        return {"error": "Transcription refused. Check its exact digest, units, and four witnesses per panel."}, 422
    return reply, 200
