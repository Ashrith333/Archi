"""Local IFC4 compatibility check. No saving, no world-height or occupancy inference."""
from hashlib import sha256
from math import isfinite
from threading import BoundedSemaphore

import ifc_import as intake
from ifc_doorway_inspection import inspect_apertures
from model import InputError, validate


_LIMIT = BoundedSemaphore(1)
_TYPES = dict(walls="IfcWall", slabs="IfcSlab", doors="IfcDoor", windows="IfcWindow")


def _report(f):
    intake.need(f.schema=="IFC4","Check a plain IFC4 STEP file, not IFC2X3 or IFC4X3.")
    project=intake.one(f.by_type("IfcProject"),"Check one IFC4 project at a time.")
    factor,unit=intake.units_of(project)
    levels=sorted(f.by_type("IfcBuildingStorey"),key=lambda obj:obj.id())
    intake.need(len(levels)<=128,"Inspect a file with at most 128 declared storeys.")
    # Direct containment only. Never guess via placements, names or elevation.
    rows={}
    for level in levels:
        height=level.Elevation
        if height is not None:
            height=float(height)*factor
            intake.need(isfinite(height) and abs(height)<1e11,"Invalid declared storey elevation.")
        rows[level.id()]={"step_id":level.id(),"elevation_mm":height,**dict.fromkeys(_TYPES,0)}
    types={obj.id():k for k,kind in _TYPES.items() for obj in f.by_type(kind)}
    assigned={}
    remaining=100000
    for relation in f.by_type("IfcRelContainedInSpatialStructure"):
        target=relation.RelatingStructure.id()
        products=relation.RelatedElements
        remaining-=len(products)
        intake.need(remaining>=0,"Too many IFC containment references.")
        for product in products:
            key=product.id()
            if key in types:
                assigned[key]=target if key not in assigned else None
    unresolved=dict.fromkeys(_TYPES,0)
    totals=dict.fromkeys(_TYPES,0)
    for key,kind in types.items():
        totals[kind]+=1
        rows.get(assigned.get(key),unresolved)[kind]+=1
    try:
        result=intake.graph_from_ifc(f)
        validate(result["model"])
    except InputError as exc:
        reason=str(exc)
    else:
        reason=None
    return dict(kind="ifc_inspection",committed=False,schema="IFC4",source_unit=unit,
                storeys=list(rows.values()),totals=totals,unresolved=unresolved,
                opening_elements=len(f.by_type("IfcOpeningElement")),
                doorway_geometry=inspect_apertures(f,factor),
                profile_match=reason is None,reason=reason)


def inspect(data):
    report=intake._read_step(data,_report)
    return dict(report,sha256=sha256(data).hexdigest())


def serve(handler,url):
    h=handler.headers
    if (url.query or url.fragment or "Transfer-Encoding" in h or "Content-Encoding" in h
            or len(h.get_all("Content-Type",[]))!=1 or len(h.get_all("Content-Length",[]))!=1
            or h.get_content_type()!="application/x-step"):
        raise InputError("Send one raw IFC4 as application/x-step with no options.")
    data=handler.body(intake.MAX_FILE_BYTES)
    if len(data)!=int(h["Content-Length"]):
        raise InputError("The IFC upload is incomplete.")
    if not _LIMIT.acquire(blocking=False):
        handler.json({"error":"Another IFC check is running. Try again after it finishes."},409)
        return
    try:
        reply=inspect(data)
    finally:
        _LIMIT.release()
    handler.json(reply)


def serve_stair_review(handler, url):
    from ifc_railing_evidence import ReceiptError, inspect_bytes
    from ifc_stair_side_review import MAX_BYTES
    h = handler.headers
    origin = h.get("Origin")
    hosts = {f"127.0.0.1:{handler.server.server_port}", f"localhost:{handler.server.server_port}"}
    if (handler.server.server_address[0] != "127.0.0.1" or len(h.get_all("Host", [])) != 1
            or h.get("Host") not in hosts or len(h.get_all("Origin", [])) > 1
            or (origin is not None and origin != f"http://{h['Host']}")):
        handler.json({"error": "Use the same local editor origin."}, 403)
        return
    if (url.query or url.fragment or "Transfer-Encoding" in h or "Content-Encoding" in h
            or len(h.get_all("Content-Type", [])) != 1 or len(h.get_all("Content-Length", [])) != 1
            or h["Content-Type"] != "application/vnd.archi.stair-review"):
        raise InputError("Send a bounded IFC4 and stair review pair, with no options.")
    data = handler.body(4 + MAX_BYTES + intake.MAX_FILE_BYTES)
    if len(data) < 6 or len(data) != int(h["Content-Length"]):
        raise InputError("The IFC and stair review pair is incomplete.")
    review_length = int.from_bytes(data[:4], "big")
    if not 1 <= review_length <= MAX_BYTES or not 1 <= len(data) - 4 - review_length <= intake.MAX_FILE_BYTES:
        raise InputError("Choose one IFC up to 8 MiB and review JSON up to 16 KiB.")
    if not _LIMIT.acquire(blocking=False):
        handler.json({"error": "Another IFC check is running. Try again after it finishes."}, 409)
        return
    try:
        report = inspect_bytes(data[4 + review_length:], stair_side_review=data[4:4 + review_length])
    except ReceiptError as error:
        raise InputError(str(error)) from None
    finally:
        _LIMIT.release()
    handler.json({"kind": "ifc_stair_side_review", "committed": False, "sha256": report["sha256"],
                  "review": report["stair_side_review"]})
