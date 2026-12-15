"""Read-only single A101 source export and local plain PDF comment review."""
import hashlib
import hmac
import json
import math
from pathlib import Path
import re
import sys
import threading
import unicodedata

from bounded_preview_worker import PreviewWorkerError,run_preview_worker
from composed_sheet import catalog
from design_context import context_for
from intake import InputError
from scan_http import _body
from single_sheet import extract_sheet

MAX_PDF=2*1024*1024
REV=re.compile(r"revision=([1-9][0-9]{0,10})(?:&pin=([a-f0-9]{64}))?",re.ASCII)
SLOT=threading.BoundedSemaphore(1)
STALE="The drawing pin does not match this saved project and revision. Reopen Redline review."
MODEL="Select a saved rectangular unframed A101 drawing."


def _unique(rows):
    result=dict(rows)
    if len(rows)!=len(result):raise ValueError
    return result


def _constant(_):
    raise ValueError


def _review(clean,annotated):
    require_bytes=type(clean) is bytes and 1<=len(clean)<=MAX_PDF
    if not require_bytes:raise InputError(MODEL)
    packet=len(clean).to_bytes(4,"big")+clean+annotated
    argv=[str(Path(sys.executable).absolute()),"-I","-B",str(Path(__file__).with_name("redline_child.py").resolve())]
    try:
        encoded=run_preview_worker(argv,packet,cwd="/",output_limit=40*1024,timeout=8)
        result=json.loads(encoded.decode("ascii"),object_pairs_hook=_unique,parse_constant=_constant)
    except (PreviewWorkerError,ValueError,RecursionError,OverflowError):
        raise InputError("The local redline reader could not verify this PDF.") from None
    if type(result) is dict and set(result)=={"error"} and type(result["error"]) is str:
        message=result["error"]
        if 1<=len(message)<=180 and message.isascii() and message.isprintable():
            raise InputError(message)
    notes=result.get("notes") if type(result) is dict and set(result)=={"notes"} else None
    if type(notes) is not list or not 1<=len(notes)<=8:
        raise InputError("The local redline reader returned an invalid result.")
    for note in notes:
        if (type(note) is not dict or set(note)!={"text","x_mm","y_mm"}
                or type(note["text"]) is not str or not 1<=len(note["text"])<=480
                or any(ch!="\n" and unicodedata.category(ch).startswith("C") for ch in note["text"])
                or any(type(note[k]) not in (int,float) or not math.isfinite(note[k]) or not 0<note[k]<hi
                       for k,hi in (("x_mm",420),("y_mm",297)))):
            raise InputError("The local redline reader returned an invalid result.")
    return notes


def serve(handler,method,u,pid,action,revision_reader,drawing_bytes,lock):
    """Called after loopback and POST Origin checks. No uploaded parser in handler."""
    pinned=action=="redline-ready.pdf" or method=="POST"
    matches=REV.fullmatch(u.query)
    if not matches or bool(matches[2])!=pinned:
        raise InputError("Select one exact saved A101 revision and its current drawing pin.")
    n,pin=int(matches[1]),matches[2]
    if method=="GET":handler.no_get_body()
    else:
        headers=handler.headers
        # Close this bounded raw body connection on all exits, including a stale pin.
        handler.close_connection=True
        if (len(headers.get_all("Origin",[]))>1 or headers.get("Sec-Fetch-Site") not in (None,"same-origin","none")
                or "Transfer-Encoding" in headers or "Content-Encoding" in headers):
            raise InputError("Send one uncompressed PDF from this local workspace.")
        sizes=headers.get_all("Content-Length",[])
        types=headers.get_all("Content-Type",[])
        if len(sizes)!=1 or not re.fullmatch(r"[1-9][0-9]{0,7}",sizes[0]) or not 1<=int(sizes[0])<=MAX_PDF or types!=["application/pdf"]:
            raise InputError("Choose the annotated Redline-ready A101 PDF (up to 2 MiB).")
    with lock:
        item=revision_reader(handler.server.data,pid,n)
        if item["revision"]!=n:raise InputError(MODEL)
        design=context_for(item)
        info,index=catalog(pid,item,design)
        trusted=info["pin"]
        if pinned and not hmac.compare_digest(trusted,pin):
            handler.json({"error":STALE},409);return
        from redline_pdf import RedlineError,printed_stamp,stamp_pdf
        source_id=printed_stamp(trusted).removeprefix("REDLINE SOURCE ")
        anchor=f"/api/projects/{pid}"
        pair=f"revision={n}&pin={trusted}"
        standard=f"{anchor}/drawings/orthogonal/A101.pdf?revision={n}"
        ready=f"{anchor}/redline-ready.pdf?{pair}"
        packet={"project_id":pid,"revision":n,"pin":trusted,"source_id":source_id,"sheet":"A101",
                "paper_mm":[420,297],"download_url":ready,"drawing_url":standard,
                "review_url":f"{anchor}/a101-redline?{pair}"}
        if not pinned:
            handler.json(packet);return
        try:
            clean=stamp_pdf(extract_sheet(drawing_bytes(item,orthogonal=True),"A101",index,n),trusted)
        except (RedlineError,RuntimeError,ValueError,IndexError,OverflowError):
            raise InputError("Cannot generate a verified Redline-ready A101 from this saved revision.") from None
    if method=="GET":
        handler.send_bytes(clean,"application/pdf",
                           headers={"Content-Disposition":f'attachment; filename="archi-A101-redline-ready-r{n}.pdf"'})
        return
    if not SLOT.acquire(blocking=False):
        handler.json({"error":"Another redline review is in progress. Try again shortly."},503);return
    try:
        try:
            annotated=_body(handler,int(sizes[0]))
        except (ValueError,OSError):
            raise InputError("The annotated PDF upload was incomplete.") from None
        if not annotated.startswith(b"%PDF-1."):
            raise InputError("Choose the annotated Redline-ready A101 PDF.")
        notes=_review(clean,annotated)
    finally:
        SLOT.release()
    handler.json({**packet,"notes":notes,"source_annotation_sha256":hashlib.sha256(annotated).hexdigest()})
