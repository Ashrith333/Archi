"""Prove physical A3 source calibration, then place it without scaling on A2."""
from math import isfinite

from intake import InputError
from single_sheet import extract_sheet

MODE = "single-1-50"
PRINT = "Print Actual Size (100%); turn Fit off."
PT = 72 / 25.4
EPS = .025  # PDF points; < .01 mm on paper, includes PDF roundoff.


def need(ok, reason):
    if not ok:
        raise InputError("Actual-size sheet unavailable: " + reason)


def near(a, b):
    return isinstance(a, (int, float)) and isfinite(a) and abs(a-b) < EPS


def close(*pairs):
    return all(near(a, b) for a, b in pairs)


def contained(bounds, frame):
    return (len(bounds) == 4 and all(isfinite(p) for p in bounds)
            and frame.x0 <= bounds[0] <= bounds[2] <= frame.x1
            and frame.y0 <= bounds[1] <= bounds[3] <= frame.y1)


def vectors(page):
    return page.get_drawings()


def text_spans(page):
    return [(span, "".join(chr(ch[0]) for ch in span["chars"])) for span in page.get_texttrace()]


def supported(page, source, frame):
    # Require no clipping, exotic placeholders, optional overlays or rasterized objects.
    key = page.parent.xref_get_key(page.xref, "UserUnit")
    need(not page.rotation and key in (("null","null"),("int","1"),("float","1"))
         and page.cropbox==page.mediabox and page.rect==page.mediabox
         and not source.embfile_count() and not page.get_images() and not page.get_links()
         and not page.first_annot and not page.first_widget and not source.get_ocgs(),
         "the source is not an uncropped, unrotated vector page.")
    log = page.get_bboxlog()
    need(log and all(kind in ("fill-path", "stroke-path", "fill-text") and contained(box,frame)
                     for kind,box in log),
         "source ink or text extends outside the original sheet frame, or is not plain vector content.")


def exact_line(paths, coordinates):
    def match(entry):
        if entry["type"]!="s" or len(entry["items"])!=1:
            return False
        item=entry["items"][0]
        return (item[0]=="l" and close(*zip((*item[1],*item[2]),coordinates)))
    return sum(match(p) for p in paths)==1


def anchors(view, model, design, width, height):
    k = PT/50
    L,D = model["length"],model["depth"]
    ruler = width-210,height-75,width-210+50*PT,height-75
    if view=="A101":
        line = 125,height-(248+D*k),125+L*k,height-(248+D*k)
    elif view=="A301":
        line = 125,height-195,125+D*k,height-195
    elif view=="A302":
        line = 125,height-195,125+L*k,height-195
    else:
        length = D if design.get("approach_side") in ("east","west") else L
        line = 112,height-130,112+length*k,height-130
    return ruler,line


def moved_shape(a, b, dx, dy, fitz):
    if isinstance(a, (fitz.Point, fitz.Rect, fitz.Quad)):
        parts = tuple(a)
        if type(a) is not type(b) or len(parts)!=len(b):
            return False
        if isinstance(a,fitz.Quad):
            return all(moved_shape(x,y,dx,dy,fitz) for x,y in zip(a,b))
        return close(*zip(tuple(x+(dx if i%2==0 else dy) for i,x in enumerate(parts)),b))
    return type(a) is type(b) and a==b


def same_path(a, b, dx, dy, fitz):
    styles=("type","color","fill","dashes","lineCap","lineJoin","closePath","even_odd",
            "fill_opacity","stroke_opacity")
    return (all(a.get(k)==b.get(k) for k in styles)
            and (a.get("width")==b.get("width") or near(b.get("width"),a["width"]))
            and moved_shape(a["rect"],b["rect"],dx,dy,fitz)
            and len(a["items"])==len(b["items"])
            and all(len(x)==len(y) and all(moved_shape(i,j,dx,dy,fitz) for i,j in zip(x,y))
                    for x,y in zip(a["items"],b["items"])))


def same_span(a,b,dx,dy,fitz):
    src,text=a
    dst,desc=b
    scalar=("type","font","dir","color","opacity","flags")
    return (text==desc and all(src[k]==dst[k] for k in scalar)
            and near(dst["size"],src["size"]) and len(src["chars"])==len(dst["chars"])
            and moved_shape(fitz.Rect(src["bbox"]),fitz.Rect(dst["bbox"]),dx,dy,fitz)
            and all(x[:2]==y[:2] and moved_shape(fitz.Point(x[2]),fitz.Point(y[2]),dx,dy,fitz)
                    and moved_shape(fitz.Rect(x[3]),fitz.Rect(y[3]),dx,dy,fitz)
                    for x,y in zip(src["chars"],dst["chars"])))


def export(raw, index, revision, title, view, model, design):
    import fitz

    try:
        # Check the original input page before extract_sheet can drop annotations.
        ids=[sid for sid,_ in index]
        need(ids.count(view)==1, "select one supported source view.")
        with fitz.open(stream=raw,filetype="pdf") as original:
            need(len(original)==len(ids), "the source views could not be verified.")
            page=original[ids.index(view)]
            need(close((page.rect.width,420*PT),(page.rect.height,297*PT)),
                 "the source is not landscape A3.")
            supported(page,original,page.rect)
        sheet=extract_sheet(raw,view,index,revision)
        with fitz.open(stream=sheet,filetype="pdf") as source, fitz.open() as output:
            a=source[0]
            a3=a.rect
            material, spans=vectors(a),text_spans(a)
            labels=[" ".join(text.split()) for _,text in spans]
            need(labels.count("2.5 m at 1:50")==1 and any(t.startswith("1:50 at 100%") for t in labels),
                 "the source has no unique printed 1:50 calibration.")
            ruler,known=anchors(view,model,design,a3.width,a3.height)
            need(exact_line(material,ruler) and exact_line(material,known),
                 "the 50 mm calibration bar or model-based dimension could not be verified.")
            b=output.new_page(width=594*PT,height=420*PT)
            dx,dy=(b.rect.width-a3.width)/2,(b.rect.height-a3.height)/2
            mount=fitz.Rect(dx,dy,dx+a3.width,dy+a3.height)
            b.show_pdf_page(mount, source, 0, keep_proportion=False, rotate=0, overlay=True)
            # Bound the board heading independently of the untouched A3 XObject.
            title_width = fitz.get_text_length(title,fontname="hebo",fontsize=24)
            title_size = min(24,24*(a3.width-16)/title_width)
            b.insert_text((dx,60),title,fontsize=title_size,fontname="hebo")
            b.insert_text((dx,85),f"Saved revision R{revision} / {view} / Landscape A2 / Actual size 1:50",fontsize=12)
            b.insert_text((dx,b.rect.height-69),PRINT,fontsize=13,fontname="hebo")
            b.insert_text((dx,b.rect.height-47),"The original A3 drawing stays at 1:50. The 2.5 m ruler should measure 50 mm.",fontsize=11)
            output.set_metadata({"title":title})
            pdf=output.tobytes(no_new_id=True,garbage=4,deflate=True)
        with fitz.open(stream=pdf,filetype="pdf") as checked:
            need(len(checked)==1, "the composed document is not one page.")
            b=checked[0]
            supported(b,checked,b.rect)
            need(close((b.rect.width,594*PT),(b.rect.height,420*PT)),
                 "the resulting page is not landscape A2.")
            drawn = vectors(b)
            embedded = [span for span in text_spans(b) if contained(span[0]["bbox"],mount)]
            need(len(drawn)==len(material) and all(same_path(x,y,dx,dy,fitz) for x,y in zip(material,drawn))
                 and len(embedded)==len(spans) and all(same_span(x,y,dx,dy,fitz) for x,y in zip(spans,embedded))
                 and exact_line(drawn,[p+(dx if i%2==0 else dy) for i,p in enumerate(ruler)])
                 and PRINT in b.get_text(),
                 "the complete original vector drawing did not reopen as a pure translation.")
        return pdf
    except InputError:
        raise
    except (ValueError, RuntimeError, IndexError, TypeError, OverflowError, KeyError) as exc:
        raise InputError("Actual-size sheet unavailable: the source or output could not be calibrated.") from exc
