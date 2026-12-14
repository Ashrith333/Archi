"""Bounded, literal labels for one saved North five-room measured A3 page."""
import math
import re
import fitz
from five_room_a3_plan import measured,H,ANCHOR,SCALE
from north_split_adapter import GRAPH

PT=72/25.4
FONT=fitz.Font("helv")
FONT_SIZE=10
PAD=2*PT
IDS={"room_east","room_west","room_south","room_north_west","room_north_east"}

def padded(r,p=PAD):return fitz.Rect(r.x0-p,r.y0-p,r.x1+p,r.y1+p)

def inside(point,polygon):
    x,y=point
    found=False
    for a,b in zip(polygon,polygon[1:]):
        if (a[1]<=y<b[1] or b[1]<=y<a[1]) and x<a[0]+(b[0]-a[0])*(y-a[1])/(b[1]-a[1]):
            found=not found
    return found

def overlaps(a,b):
    return a.x0<=b.x1 and b.x0<=a.x1 and a.y0<=b.y1 and b.y0<=a.y1

def text_ink(text,point,size=FONT_SIZE):
    x,y=point
    width=FONT.text_length(text,fontsize=size)
    return fitz.Rect(x,y-FONT.ascender*size,x+width,y-FONT.descender*size)

def annotate(base_pdf,cut,selected):
    return annotate_regions(base_pdf,cut,selected,GRAPH,IDS)

def annotate_regions(base_pdf,cut,selected,schema,ids):
    """Literal glyph coverage + safe centered placement, or one printed omission note."""
    n=cut["source_revision"]
    if selected["revision"]!=n or selected["model"]["schema"]!=schema:
        raise ValueError("Labels require the exact selected room graph matching this cut.")
    doc=fitz.open(stream=base_pdf,filetype="pdf")
    page=doc[0]
    if page.get_text().count(f"REVISION {n} ")!=1 or len(doc)!=1:
        raise ValueError("The print page is not stamped with the selected native revision.")
    m=selected["model"]
    rooms=m["rooms"]
    if len(rooms)!=len(ids) or {r["id"] for r in rooms}!=ids:
        raise ValueError("The selected saved graph is not the expected room profile.")
    (x0,y0,_,_),_=measured(cut)
    def paper(p):
        x,y=p
        return (ANCHOR[0]+(x-x0)/SCALE)*PT,(H-ANCHOR[1]-(y-y0)/SCALE)*PT
    material=[[paper(p) for p in r["points_mm"]] for r in cut["paths"]]
    obstacle=[]
    for block in page.get_text("dict")["blocks"]:
        if block["type"]==0:
            obstacle.extend(padded(fitz.Rect(span["bbox"]),.5*PT)
                for line in block["lines"] for span in line["spans"])
    # The unmodified PDF already contains exact geometry, witnesses, ticks,
    # and scale bar. Use individual path segments/edges, not a whole wrap bbox.
    for d in page.get_drawings():
        half=max(.2,d["width"] or 0)/2
        for item in d["items"]:
            if item[0]=="l":
                a,b=item[1:]
                obstacle.append(padded(fitz.Rect(min(a.x,b.x),min(a.y,b.y),max(a.x,b.x),max(a.y,b.y)),half))
            elif item[0]=="re":
                r=item[1]; ps=(r.tl,r.tr,r.br,r.bl)
                for a,b in zip(ps,ps[1:]+ps[:1]):
                    obstacle.append(padded(fitz.Rect(min(a.x,b.x),min(a.y,b.y),max(a.x,b.x),max(a.y,b.y)),half))
            else:
                raise ValueError("This bounded layout did not expect curved or non-linear page art.")
    court=m["court"]
    items=[(r["id"],r["name"],r["rect_mm"]) for r in sorted(rooms,key=lambda r:r["id"])]
    if court.get("open_to_sky") is True and court.get("has_floor_slab") is False:
        items.append(("court","Open court",court["rect_mm"]))
    else:
        raise ValueError("Cannot label a covered or unsupported court.")
    result=[]
    for key,text,rect in items:
        reason=None
        target=None
        if not isinstance(text,str) or not re.fullmatch(r"[ -~]{1,32}",text) or text!=text.strip() or any(not FONT.has_glyph(ord(c)) for c in text):
            reason="unsupported strict print-font text"
        else:
            a,b,A,B=rect
            if not all(math.isfinite(v) for v in (a,b,A,B)) or not a<A or not b<B:
                reason="invalid saved footprint"
            else:
                px,py=paper(((a+A)/2,(b+B)/2))
                width=FONT.text_length(text,fontsize=FONT_SIZE)
                target=(px-width/2,py+(FONT.ascender+FONT.descender)*FONT_SIZE/2)
                ink=padded(text_ink(text,target))
                aa,bb=paper((a,B)),paper((A,b))
                footprint=fitz.Rect(*aa,*bb)
                if not footprint.contains(ink):
                    reason="too wide or tall for the exact room footprint"
                elif any(overlaps(ink,r) for r in obstacle) or any(inside((px,py),p) for p in material):
                    reason="would touch native material, dimensions or another label"
        if reason:
            result.append({"region":key,"emitted":False,"reason":reason})
            continue
        page.insert_text(target,text,fontname="helv",fontsize=FONT_SIZE,color=(.13,.19,.27),overlay=True)
        obstacle.append(ink)
        result.append({"region":key,"emitted":True,"text":text,"paper_center_x_mm":round(px/PT,4),
                       "paper_center_y_mm":round(H-py/PT,4)})
    omitted=sum(not r["emitted"] for r in result)
    if omitted:
        note=f"Plan labels omitted: {omitted} (font or fit). Exact names remain in the project."
        position=(15*PT,(H-280.7)*PT)
        if any(overlaps(text_ink(note,position,7.0),r) for r in obstacle):
            raise ValueError("No reserved margin for the label omission note.")
        page.insert_text(position,note,fontname="helv",fontsize=7.0,color=(.30,.27,.24),overlay=True)
    # Keep the base plan's stable PDF identity across identical exports.
    out=doc.tobytes(garbage=3,deflate=True,no_new_id=True)
    return out,result
