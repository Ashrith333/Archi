"""Stateless, opt-in loopback scan ruler. Never read the application store."""
import json
import re
import threading
import time

from bounded_preview_worker import MAX_INPUT, PreviewWorkerError
from scan_preview import preview_scan
from scan_ruler_wire import measure_packet, review_packet

ASSETS = {
    "/ruler": ("ruler.html", "text/html; charset=utf-8"),
    "/ruler.js": ("ruler.js", "text/javascript; charset=utf-8"),
    "/ruler.css": ("ruler.css", "text/css; charset=utf-8"),
}
PREVIEW = "/api/ruler/preview"
JSON = {"/api/ruler/check": review_packet, "/api/ruler/measure": measure_packet}
_SLOT = threading.BoundedSemaphore(1)


def _unique(entries):
    obj = dict(entries)
    if len(obj) != len(entries):
        raise ValueError
    return obj


def _reject_constant(_):
    raise ValueError


def _body(handler, length):
    # Close rather than reuse an incomplete connection. Bound slow local senders,
    # including the time a PDF can hold the only worker slot before processing.
    end = time.monotonic() + 10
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
    handler.connection.settimeout(10)
    return bytes(buf)


def serve(handler, method, path, static):
    """Called only after the application's loopback Host and POST Origin checks."""
    headers = handler.headers
    handler.close_connection = True
    def error(message, code=422):
        return handler.json({"error":message}, code)
    if not ((method == "GET" and path in ASSETS) or
            (method == "POST" and (path == PREVIEW or path in JSON))):
        raise FileNotFoundError
    if handler.path != path:
        return error("No query parameters are accepted.")
    host = headers.get("Host")
    if (len(headers.get_all("Host", [])) != 1 or
            host not in {f"{name}:{handler.server.server_port}" for name in ("localhost","127.0.0.1","[::1]")} or
            len(headers.get_all("Origin", [])) > 1 or
            headers.get("Origin") not in (None, "http://" + host) or
            headers.get("Sec-Fetch-Site") not in (None,"same-origin","none")):
        return error("Open the ruler on this loopback address.",403)
    lengths = headers.get_all("Content-Length", [])
    types = headers.get_all("Content-Type", [])
    if ("Transfer-Encoding" in headers or "Content-Encoding" in headers or
            len(lengths) > 1 or len(types) > 1):
        return error("Use a single unencoded request.")
    if method == "GET":
        if lengths and lengths != ["0"]:
            return error("Read-only resources do not accept a body.")
        name, mime = ASSETS[path]
        return handler.send_bytes((static/name).read_bytes(),mime)
    preview = path == PREVIEW
    media = "application/pdf" if preview else "application/json"
    if (len(types)!=1 or types[0].strip().lower()!=media or not lengths or
            not re.fullmatch("[1-9][0-9]{0,7}", lengths[0]) or
            int(lengths[0]) > (MAX_INPUT if preview else 4096)):
        return error("Supply one PDF up to 8 MiB." if preview else "Supply one JSON request up to 4 KiB.")
    if preview:
        if not _SLOT.acquire(blocking=False):
            return error("Another scan is in progress. Try again shortly.",503)
        try:
            result, failure = _process_preview(handler, int(lengths[0]))
        finally:
            # A client can already be issuing the next request during send_bytes.
            # Bound upload and worker cleanup, not independent slow readers.
            # This route is for trusted loopback use only.
            _SLOT.release()
        if failure:
            return error(*failure)
        meta = {"X-Archi-Scan-" + key.replace("_","-").title():str(getattr(result,key))
                for key in ("source","width","height","rotation","display_width","display_height")}
        return handler.send_bytes(result.png,"image/png",headers=meta)
    try:
        data = _body(handler, int(lengths[0]))
    except (ValueError, OSError):
        return error("Incomplete request. Send the entire input again.")
    try:
        packet = json.loads(data.decode("utf-8"),object_pairs_hook=_unique,parse_constant=_reject_constant)
    except (ValueError,RecursionError,OverflowError):
        return error("Supply strict UTF-8 JSON without duplicate fields.")
    try:
        reply = JSON[path](packet)
    except ValueError as exc:
        # The wire validator emits static guidance, never submitted values.
        return error(str(exc))
    return handler.json(reply)


def _process_preview(handler, length):
    """Keep the input and any worker exceptions local to the processing phase."""
    try:
        data = _body(handler, length)
    except (ValueError, OSError):
        return None, ("Incomplete request. Send the entire input again.",422)
    try:
        return preview_scan(data), None
    except PreviewWorkerError:
        return None, ("Cannot verify this scan. Use a single full-page raster PDF without overlays.",422)
    except Exception:
        return None, ("The local scan processor is unavailable.",503)
