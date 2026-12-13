"""Read-only review of one explicit width conflict in a bounded vector PDF."""
from __future__ import annotations

import re

import fitz

from intake import InputError, SHEET_ID, TOLERANCE, align, build_graph, collect, prepare
from model import validate

CHOICES = "pdf_width_choices"
PREVIEW = "pdf_width_preview"
PLANNER = "Deterministic labeled vector PDF width review"
WARNINGS = (
    "The selected sheet supplies only the disputed clear width; other written dimensions must agree.",
    "Exterior southwest origin, finished floor at zero, and one rectangular single-storey perimeter.",
    "No OCR, inferred dimensions, or external model service was used.",
)
_SHEET = re.compile(r"[A-Z]{1,3}-?[0-9]{2,3}", re.ASCII)
_MARK = re.compile(r"[DW][0-9]{1,4}", re.ASCII)
_HEADING = re.compile(
    rf"(?:sheet\s*[:#]?\s*)?{SHEET_ID}(?:\s*[:|\-]\s*|\s+)"
    r"(?=.*\b(?:plan|sched(?:ule)?|elev(?:ation)?|section|architectural)\b)", re.I)
_MAX_PAGES = 20


def page_number(raw):
    if not isinstance(raw,bytes) or not re.fullmatch(rb"(?:[1-9]|1[0-9]|20)",raw):
        raise InputError("Choose one labeled PDF page using its exact one-based ASCII page number.")
    return int(raw)


def vector_pages(data):
    if not data.startswith(b"%PDF-"):
        raise InputError("Supply a readable, born-digital PDF for width review.")
    try:
        with fitz.open(stream=data,filetype="pdf") as doc:
            if doc.is_encrypted or not 2<=len(doc)<=_MAX_PAGES:
                raise InputError("Width review requires an unlocked PDF with 2–20 uniquely labeled vector pages.")
            pages=[]
            for page in doc:
                if page.rect.width>2400 or page.rect.height>2400:
                    raise InputError("A width-review page exceeds the vector intake size limit.")
                if page.get_images() or page.get_image_info():
                    raise InputError("Raster or mixed PDF pages are not supported by the vector width review.")
                # Reject invisible/overlay-only OCR text; no rendering or OCR.
                traces=page.get_texttrace()
                if not traces or any(row["type"] not in (0,1) or row["opacity"]<=0 for row in traces):
                    raise InputError("Width review requires visible, born-digital text on every page.")
                text=page.get_text()
                if len(text.strip())<20 or len(text)>25000:
                    raise InputError("Width review requires bounded readable vector text on every page.")
                pages.append(text)
            if sum(map(len,pages))>120000:
                raise InputError("Drawing text exceeds the vector width intake limit.")
            return pages
    except InputError:
        raise
    except (RuntimeError,ValueError,KeyError,TypeError,OverflowError):
        raise InputError("The vector PDF could not be read reliably.") from None


def read(data):
    pages=vector_pages(data)
    sheets=prepare(pages,False,strict_units=True)
    labels={}
    for sheet in sheets:
        headings=[(j,m[1].upper()) for j,line in enumerate(align(pages[sheet.index-1]))
                  if (m:=_HEADING.match(line))]
        if (len(headings)!=1 or headings[0][0]>=8 or headings[0][1]!=sheet.label
                or not _SHEET.fullmatch(sheet.label) or sheet.label in labels):
            raise InputError("Every vector page needs one distinct, unambiguous ASCII sheet label at its top.")
        labels[sheet.label]=sheet
    e=collect(pages,False,strict_units=True)
    conflicts=[]
    for opening in sorted(e.open_ids):
        facts=e.parts.get((opening,"width"),())
        if not facts:
            continue  # build_graph supplies the exact missing-evidence error.
        groups={}
        for fact in facts:
            groups.setdefault(fact.sheet,[]).append(fact)
        if any(len({f.value for f in group})!=1 for group in groups.values()):
            raise InputError("Width review cannot choose between values that disagree on the same source page.")
        values={fact.value for fact in facts}
        if max(values)-min(values)<=TOLERANCE:
            continue
        if len(groups)!=2:
            raise InputError("Width review needs exactly two labeled pages and no same-page disagreement.")
        conflicts.append((opening,groups))
    if len(conflicts)!=1:
        raise InputError("Vector width review requires exactly one inconsistent opening clear width.")
    opening,groups=conflicts[0]
    choices=[]; models={}
    for label,group in sorted(groups.items(),key=lambda row:labels[row[0]].index):
        sheet=labels[label]
        value=group[0].value
        if not any(fact.explicit_clear_width for fact in group):
            raise InputError("Both source sheets must explicitly label the disputed dimension as clear width.")
        graph,_=build_graph(e,reviewed_width=(opening,value))
        validate(graph)
        row={"page":sheet.index,"sheet":label,"width_mm":float(value)}
        choices.append(row)
        models[sheet.index]=graph
    return {"opening":opening,"choices":choices},models


def provenance(record,model):
    """Validate only bounded metadata in a persisted manifest, never source text."""
    if not isinstance(record,dict) or set(record)!={"opening","choices","selected_page"}:
        raise InputError("Malformed saved PDF width review.")
    oid,choices,page=record["opening"],record["choices"],record["selected_page"]
    if (not isinstance(oid,str) or not _MARK.fullmatch(oid) or not isinstance(choices,list)
            or len(choices)!=2 or type(page) is not int):
        raise InputError("Malformed saved PDF width review.")
    for choice in choices:
        if (not isinstance(choice,dict) or set(choice)!={"page","sheet","width_mm"}
                or type(choice["page"]) is not int or not 1<=choice["page"]<=_MAX_PAGES
                or not isinstance(choice["sheet"],str) or not _SHEET.fullmatch(choice["sheet"])
                or type(choice["width_mm"]) not in (int,float) or not 0<choice["width_mm"]<1e6):
            raise InputError("Malformed saved PDF width review choices.")
    left,right=choices
    if (left["page"]>=right["page"] or left["sheet"]==right["sheet"]
            or abs(left["width_mm"]-right["width_mm"])<=float(TOLERANCE)):
        raise InputError("Saved PDF width choice does not retain one verified conflict.")
    chosen=next((choice for choice in choices if choice["page"]==page),None)
    target=next((item for item in model["openings"] if item["id"]==oid),None)
    if chosen is None or target is None or target["width"]!=chosen["width_mm"]:
        raise InputError("Saved PDF width choice does not match the authored opening.")
    return {"opening":oid,"choices":[dict(item) for item in choices],"selected_page":page}
