"""Revision-pinned, read-only vector composition for supported rectangular sheets."""
import hashlib
import json
import re

from drawing_set import sheet_index
from intake import InputError
from single_sheet import extract_sheet
from scaled_sheet import MODE as ACTUAL_SIZE, export as export_actual

VIEWS = ("A101", "A301", "A302", "A401")
VERSION = "archi-composed-sheet-v1"
SCALE = "Fit to sheet - not to scale"
TITLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,_&()+/:-]{0,63}", re.ASCII)
PIN = re.compile(r"[a-f0-9]{64}", re.ASCII)


def catalog(pid, item, design):
    m = item["model"]
    if m.get("schema") == "courtyard-ring-v1" or m.get("window_assemblies"):
        raise InputError("Custom sheets currently support unframed rectangular projects only.")
    revision = item["revision"]
    index = sheet_index(m, design, orthogonal=True)
    labels = dict(index)
    if not all(key in labels for key in VIEWS):
        raise InputError("The required saved rectangular views are unavailable.")
    pin = hashlib.sha256(json.dumps([VERSION, pid, revision, m, design, index],
                         sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return {"id": pid, "revision": revision, "pin": pin, "scale": SCALE,
            "views": [{"id": key, "title": labels[key]} for key in VIEWS]}, index


def layout(payload):
    if not isinstance(payload, dict) or set(payload) != {"revision", "pin", "title", "views", "layout"}:
        raise InputError("Supply the saved revision, drawing pin, title, layout, and ordered views.")
    revision, pin, title, views, style = (payload[k] for k in ("revision","pin","title","views","layout"))
    if type(revision) is not int or not 1 <= revision <= 99999999999 or not isinstance(pin,str) or not PIN.fullmatch(pin):
        raise InputError("Select an exact saved revision and its drawing pin.")
    if not isinstance(title,str) or not TITLE.fullmatch(title) or title != title.strip():
        raise InputError("Use a 1–64 character title with letters, numbers, spaces, or basic punctuation.")
    if (not isinstance(views,list) or not 1 <= len(views) <= 3
            or not all(isinstance(view,str) and view in VIEWS for view in views)
            or len(views) != len(set(views))):
        raise InputError("Select different supported drawing views.")
    if not (style == ACTUAL_SIZE and len(views)==1 or style == "grid" and len(views) in (2,3)
            or style == "stacked" and len(views)==2):
        raise InputError("Actual size 1:50 requires one view; Fit grid two or three; Fit stack exactly two.")
    return revision, pin, title, views, style


def export(raw, index, revision, title, views, style, *, model=None, design=None):
    """Put intact vector Form XObjects on one A2 sheet. Original scale marks are not the board scale."""
    if style == ACTUAL_SIZE:
        return export_actual(raw,index,revision,title,views[0],model,design)
    import fitz
    pt = 72 / 25.4
    w,h = (420 * pt, 594 * pt) if style == "stacked" else (594 * pt, 420 * pt)
    margin, gap, top, bottom = 32, 18, 102, 45
    columns, rows = (1,2) if style=="stacked" else (2, 1 if len(views)==2 else 2)
    cell_w = (w - 2*margin - (columns-1)*gap)/columns
    cell_h = (h - top - bottom - (rows-1)*gap)/rows
    geometry, headings = [], []
    try:
        with fitz.open() as doc:
            page = doc.new_page(width=w, height=h)
            title_size = min(24, 24 * (w-2*margin) / fitz.get_text_length(title,fontname="hebo",fontsize=24))
            page.insert_text((margin, 42), title, fontsize=title_size, fontname="hebo")
            page.insert_text((margin, 64), f"Saved revision R{revision} / A2 composition / {SCALE}", fontsize=12)
            page.insert_text((margin, 82), "Scale notes in source drawings refer to the original A3 sheets only.", fontsize=11)
            for n,key in enumerate(views):
                x = margin+(n%columns)*(cell_w+gap)
                y = top+(n//columns)*(cell_h+gap)
                page.draw_rect(fitz.Rect(x,y,x+cell_w,y+cell_h), color=(.65,.69,.73), width=.6)
                heading = f"{n+1:02d}   {key}"
                page.insert_text((x+8,y+16),heading,fontsize=12,fontname="hebo")
                # The page title may legitimately equal a slot heading. The
                # heading band is separate from both the page title and source.
                headings.append((fitz.Rect(x+1,y+1,x+cell_w-1,y+22),heading))
                inner = fitz.Rect(x+8,y+23,x+cell_w-8,y+cell_h-8)
                sheet = extract_sheet(raw,key,index,revision)
                with fitz.open(stream=sheet,filetype="pdf") as original:
                    lines = len(original[0].get_drawings())
                    page.show_pdf_page(inner, original, 0, keep_proportion=True)
                geometry.append(lines)
            page.insert_text((margin,h-21),"ARCHI / CUSTOM SHEET / NOT TO SCALE", fontsize=10)
            doc.set_metadata({"title":title})
            pdf = doc.tobytes(garbage=4,deflate=True,no_new_id=True)
        with fitz.open(stream=pdf,filetype="pdf") as opened:
            page = opened[0]
            text = page.get_text()
            if (len(opened)!=1 or opened.embfile_count() or page.get_images()
                    or len(page.get_drawings())<sum(geometry)+len(views)
                    or any(page.get_text(clip=band).strip()!=heading for band,heading in headings)
                    or "NOT TO SCALE" not in text):
                raise InputError("The custom sheet did not reopen as complete vector drawings.")
        return pdf
    except InputError:
        raise
    except (RuntimeError, ValueError, IndexError, TypeError, OverflowError) as exc:
        raise InputError("The custom drawing sheet could not be exported.") from exc
