"""Approach facade projection for the bounded axis-aligned envelope."""
from design_context import context_for

PAPER = "A3"
SCALE = "1:50"
PREVIEW_DPI = 144
_SHEETS = (("A101", "Ground floor plan"), ("A301", "North–south section"), ("A401", None))
SHEET_COUNT = len(_SHEETS)


def gallery(pid, revision, design):
    base = f"/api/projects/{pid}"
    suffix = f"?revision={revision}"
    side = design["approach_side"] or "south"
    return {"id": pid, "revision": revision, "scale": SCALE, "paper": PAPER,
            "dpi": PREVIEW_DPI,
            "sheets": [{"id": sid, "title": title or f"{side.title()} elevation",
                        "preview_url": f"{base}/drawings/{sid}{suffix}"}
                       for sid, title in _SHEETS],
            "download_url": f"{base}/export/drawing-set{suffix}"}


def render_sheet_png(pdf_bytes, sheet_id):
    import fitz
    from model import InputError

    ids = [sid for sid, _ in _SHEETS]
    if sheet_id not in ids:
        raise FileNotFoundError("Drawing sheet not found.")
    try:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            if len(doc) != SHEET_COUNT:
                raise InputError("Drawing set does not contain the expected sheets.")
            page = doc[ids.index(sheet_id)]
            rect = page.rect
            width, height = 420 * 72 / 25.4, 297 * 72 / 25.4
            if abs(rect.width - width) > .05 or abs(rect.height - height) > .05:
                raise InputError("Drawing preview requires a landscape A3 sheet.")
            image = page.get_pixmap(dpi=PREVIEW_DPI, colorspace=fitz.csRGB, alpha=False)
            return image.tobytes("png")
    except (RuntimeError, ValueError) as exc:
        if isinstance(exc, InputError):
            raise
        raise InputError("The saved revision drawing could not be rendered.") from exc

_VIEWS = {"south": ("west", "east", "length", False),
          "north": ("east", "west", "length", True),
          "west": ("north", "south", "depth", True),
          "east": ("south", "north", "depth", False)}


def draw_approach(c, m, design, *, k, title, body, dim):
    design = context_for({"design_context": design}) if design is not None else context_for({})
    side = design["approach_side"] or "south"
    start, end, field, reflected = _VIEWS[side]
    length, height, slab = m[field], m["height"], m["slab"]
    basis = {"unknown": "default south; approach not specified", "assumed": "assumed approach",
             "user_confirmed": "approach confirmed by user"}[design["approach_basis"]]
    title(f"A401  {side.title()} elevation",
          f"Exterior view | {start.title()} to {end} | {basis} | walls, slab and opening voids only")
    x, y = 112, 230
    holes = []
    for o in m["openings"]:
        if o["wall"] != side:
            continue
        station = length - o["center"] if reflected else o["center"]
        a, b = station - o["width"]/2, station + o["width"]/2
        holes.append((a, b, o["base"], o["base"]+o["height"], station, o))
    holes.sort(key=lambda h: (h[0],h[2]))
    stations = sorted({0, length, *(station for h in holes for station in h[:2])})
    # Sweep the native stations for wall material instead of drawing a filled
    # background behind voids. Draw only real edges, not the sweep boundaries.
    c.setFillColorRGB(.79,.84,.84)
    for a, b in zip(stations,stations[1:]):
        bottom = 0
        cuts = sorted((z0,z1) for lo,hi,z0,z1,_,_ in holes if lo < b and hi > a)
        for z0,z1 in cuts:
            if z0 > bottom:
                c.rect(x+a*k,y+bottom*k,(b-a)*k,(z0-bottom)*k,stroke=0,fill=1)
            bottom = max(bottom,z1)
        if bottom < height:
            c.rect(x+a*k,y+bottom*k,(b-a)*k,(height-bottom)*k,stroke=0,fill=1)
    body(x,y-slab*k,length*k,slab*k)
    c.line(x,y,x,y+height*k)
    c.line(x,y+height*k,x+length*k,y+height*k)
    c.line(x+length*k,y,x+length*k,y+height*k)
    for a,b,z0,z1,_,o in holes:
        c.rect(x+a*k,y+z0*k,(b-a)*k,(z1-z0)*k,stroke=1,fill=0)
        c.setFont("Helvetica-Bold",8)
        if (b-a)*k>c.stringWidth(o["id"],"Helvetica-Bold",8)+6 and (z1-z0)*k>16:
            c.drawCentredString(x+(a+b)*k/2,y+(z0+z1)*k/2-3,o["id"])
    # Dimensions stay outside the true projection; list exact stations, void
    # widths, heights and sill levels in a separate bounded schedule.
    dim(x,130,x+length*k,130,f"{length:g} {start.upper()} TO {end.upper()}")
    c.line(x-24,y,x-24,y+height*k)
    for z in (0,height):
        c.line(x-28,y+z*k-3,x-20,y+z*k+3)
    c.saveState()
    c.translate(x-34,y+height*k/2)
    c.rotate(90)
    c.setFont("Helvetica",9); c.drawCentredString(0,0,f"{height:g} wall height")
    c.restoreState()
    c.setFont("Helvetica",9)
    c.drawString(x,178,f"FFL 0 | Slab underside -{slab:g}")
    c.setFont("Helvetica-Bold",10); c.drawString(922,714,"Opening dimensions (mm)")
    if not holes:
        c.setFont("Helvetica",9); c.drawString(922,697,"No openings on this side.")
    for i,(_,_,_,_,center,o) in enumerate(holes):
        column,row=divmod(i,30)
        lx,ly=922+column*117,697-row*17
        c.setFont("Helvetica-Bold",7)
        c.drawString(lx,ly,f'{o["id"]} / station {center:g}')
        c.setFont("Helvetica",7)
        c.drawString(lx,ly-8,f'{o["width"]:g} W x {o["height"]:g} H / sill {o["base"]:g}')
