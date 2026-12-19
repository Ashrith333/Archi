"""Approach facade projection for the bounded axis-aligned envelope."""
from design_context import context_for
from intake import InputError
from window_assembly import validated_window_assemblies

PAPER = "A3"
SCALE = "1:50"
PREVIEW_DPI = 144
_SHEETS = (("A101", "Ground floor plan"), ("A301", "North–south section"), ("A401", None))
FRAME_STROKE = (.38,.23,.14)
FRAME_FILL = (.78,.59,.40)


def sheet_index(model, design, *, orthogonal=False):
    if model.get("schema")=="courtyard-ring-v1":
        if orthogonal:
            raise InputError("Courtyard drawing sets already include two sections.")
        from courtyard_sheets import catalogue
        return catalogue(model,design)
    approach = design["approach_side"] or "south"
    frames = validated_window_assemblies(model)
    side = frames[0][1]["wall"] if frames else None
    items = [(sid, name or f"{approach.title()} elevation") for sid,name in _SHEETS]
    if side is not None and side != approach:
        items.append(("A402",f"{side.title()} framed-wall elevation"))
    if orthogonal:
        items.append(("A302", "East–west section"))
    return items


def frame_contours(geom, info):
    u,_,z,w,_,h,panes = geom
    pw,ph = info["pane_width_mm"],info["pane_height_mm"]
    return [(u,z,u+w,z+h),*((a,b,a+pw,b+ph) for a,b in panes)]


def material_path(c, rectangles, x, y, k):
    path = c.beginPath()
    for u,z,U,Z in rectangles:
        path.rect(x+u*k,y+z*k,(U-u)*k,(Z-z)*k)
    c.saveState()
    c.setStrokeColorRGB(*FRAME_STROKE)
    c.setFillColorRGB(*FRAME_FILL)
    c.setLineWidth(.75)
    c.drawPath(path,fill=1,stroke=1,fillMode=0)
    c.restoreState()


def draw_plan_frames(c, frames, x, y, k):
    c.saveState()
    c.setStrokeColorRGB(*FRAME_STROKE)
    c.setLineWidth(.75)
    c.setDash(2,1)
    for _,host,(u,n,_,w,d,_,_),_ in frames:
        rect=(u,n,w,d) if host["wall"] in ("north","south") else (n,u,d,w)
        a,b,width,height=rect
        c.rect(x+a*k,y+b*k,width*k,height*k,stroke=1,fill=0)
    c.restoreState()


def frame_section(frames, cut):
    """Closed-solid intersection, excluding only interiors of the six holes."""
    regions=[]
    on_face=False

    def includes_face(edges):
        # Distinct planes closer than the section kernel tolerance cannot
        # safely be described as either a visible gap or a coincident face.
        if any(0 < abs(cut-edge) <= 1e-6 for edge in edges):
            raise InputError("The drawing section is too close to a timber-grid face to resolve exactly.")
        return cut in edges

    for _,host,geom,info in frames:
        u,n,z,w,d,h,_=geom
        if host["wall"] in ("east","west"):
            face=includes_face((n,n+d))
            if n<=cut<=n+d:
                regions.append(frame_contours(geom,info))
                on_face |= face
            continue
        face=includes_face((u,u+w))
        if not u<=cut<=u+w:
            continue
        _,*holes=frame_contours(geom,info)
        on_face |= face | includes_face(tuple(e for a,_,b,_ in holes for e in (a,b)))
        removed=sorted((lo,hi) for a,lo,b,hi in holes if a<cut<b)
        bottom=z
        for lo,hi in removed:
            if bottom<lo:
                regions.append([(n,bottom,n+d,lo)])
            bottom=max(bottom,hi)
        if bottom<z+h:
            regions.append([(n,bottom,n+d,z+h)])
    return regions,on_face



def gallery(pid, revision, model, design, *, orthogonal=False):
    base = f"/api/projects/{pid}"
    suffix = f"?revision={revision}"
    scale=SCALE
    dxf_sheets=()
    if model.get("schema")=="courtyard-ring-v1":
        from courtyard_sheets import denominator
        scale=f"1:{denominator(model)}"
        # PDF catalogue remains available even in installs without optional DXF support.
        try:
            from courtyard_section_dxf import supported_sheets
        except ImportError:
            pass
        else:
            dxf_sheets=supported_sheets(model, revision)
    drawing_path="drawings/orthogonal" if orthogonal else "drawings"
    format_name="drawing-set-orthogonal" if orthogonal else "drawing-set"
    return {"id": pid, "revision": revision, "scale": scale, "paper": PAPER,
            "dpi": PREVIEW_DPI,
            "sheets": [{"id": sid, "title": title,
                        "preview_url": f"{base}/{drawing_path}/{sid}{suffix}",
                        **({"section_dxf_url":f"{base}/drawings/{sid}-section-linework.dxf{suffix}"}
                           if sid in dxf_sheets else {})}
                       for sid, title in sheet_index(model,design,orthogonal=orthogonal)],
            "download_url": f"{base}/export/{format_name}{suffix}"}


def render_sheet_png(pdf_bytes, sheet_id, sheet_items):
    import fitz

    ids = [sid for sid, _ in sheet_items]
    if sheet_id not in ids:
        raise FileNotFoundError("Drawing sheet not found.")
    try:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            if len(doc) != len(ids):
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


def draw_approach(c, m, design, *, k, title, body, dim, sheet_id="A401", framed_side=None, frames=()):
    design = context_for({"design_context": design}) if design is not None else context_for({})
    side = framed_side or design["approach_side"] or "south"
    start, end, field, reflected = _VIEWS[side]
    length, height, slab = m[field], m["height"], m["slab"]
    basis = {"unknown": "default south; approach not specified", "assumed": "assumed approach",
             "user_confirmed": "approach confirmed by user"}[design["approach_basis"]]
    visible_frames={host["id"]:(record,geom,info) for record,host,geom,info in frames if host["wall"]==side}
    content="walls, slab, openings and timber-grid frames, no glazing" if visible_frames else "walls, slab and opening voids only"
    if framed_side is not None:
        basis="timber-grid host side"
    name=f"{side.title()} framed-wall elevation" if framed_side is not None else f"{side.title()} elevation"
    title(f"{sheet_id}  {name}",f"Exterior view | {start.title()} to {end} | {basis} | {content}")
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
        if o["id"] not in visible_frames and (b-a)*k>c.stringWidth(o["id"],"Helvetica-Bold",8)+6 and (z1-z0)*k>16:
            c.drawCentredString(x+(a+b)*k/2,y+(z0+z1)*k/2-3,o["id"])
    for _,geom,info in visible_frames.values():
        rects=frame_contours(geom,info)
        if reflected:
            rects=[(length-b,lo,length-a,hi) for a,lo,b,hi in rects]
        material_path(c,rects,x,y,k)
    if visible_frames:
        # Separate notes near lower border, outside the exact facade/schedule.
        c.setFont("Helvetica",8)
        for i,(mark,(record,_,info)) in enumerate(sorted(visible_frames.items())):
            pw,ph=info["pane_width_mm"],info["pane_height_mm"]
            c.drawString(x+i*430,113,f'{mark} timber grid, 6 pane voids {pw:.9g} x {ph:.9g} mm; reveal {record["reveal"]:g} mm, depth {record["depth"]:g} mm')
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


def orthogonal_station(shapes, depth, thickness):
    """Choose a central Y station that does not coincide with a native face."""
    preferred=depth/2
    faces={thickness, depth-thickness}
    for shape in shapes.values():
        for face in shape.Faces():
            bounds=face.BoundingBox()
            if (face.geomType()=="PLANE" and bounds.ymax-bounds.ymin<=2e-6
                    and thickness<bounds.ymin<depth-thickness):
                faces.add((bounds.ymin+bounds.ymax)/2)
    if all(abs(preferred-edge)>4e-6 for edge in faces):
        return preferred
    boundaries=sorted(faces)
    # Keep the station legible and use its exact printed millimetre value.
    choices=(round((a+b)/2,6) for a,b in zip(boundaries,boundaries[1:]) if b-a>1e-5)
    safe=[value for value in choices if all(abs(value-edge)>4e-6 for edge in faces)]
    if not safe:
        raise InputError("No reliable east–west cutting station fits this envelope.")
    return min(safe,key=lambda value:(abs(value-preferred),value))


def orthogonal_cut(model, revision):
    """Use the same native path and station for the A302 PDF, preview and CAD."""
    if model.get("schema")=="courtyard-ring-v1":
        raise InputError("The A302 section DXF supports rectangular envelopes only.")
    from model import solids
    from section_view import cut_section
    material=solids(model)
    station=orthogonal_station(material,model["depth"],model["thickness"])
    return cut_section(material,axis="y",coordinate_mm=station,revision=revision)


def draw_orthogonal_section(c, section, length, height, slab, *, k, title, dim):
    """Render actual X–Z cut material. Group nested loops, preserving voids."""
    station=section["plane"]["coordinate_mm"]
    title("A302  East–west section",
          f"Cut B–B at Y = {station:.12g} mm from outside SW corner. West to east; X increases right.")
    x,y=125,250
    contours={}
    for path in section["paths"]:
        contours.setdefault((path["layer"],path["region"]),[]).append(path["points_mm"])
    for (layer,_),rings in contours.items():
        path=c.beginPath()
        for ring in rings:
            u,z=ring[0]
            path.moveTo(x+u*k,y+z*k)
            for u,z in ring[1:]:
                path.lineTo(x+u*k,y+z*k)
            path.close()
        fill=FRAME_FILL if layer.startswith("assembly_") else (
            (.64,.75,.80) if layer.startswith("partition_") else (.79,.84,.84))
        c.setFillColorRGB(*fill)
        c.drawPath(path,stroke=1,fill=1,fillMode=0)
    c.setFillColorRGB(.13,.23,.25)
    dim(x,y-55,x+length*k,y-55,f"{length:g} E–W")
    right=x+length*k+24
    c.setFont("Helvetica",10)
    c.drawString(right,y,"FFL 0")
    c.drawString(right,y+height*k,f"Top +{height:g}")
    c.drawString(right,y-slab*k-12,f"Underside -{slab:g}")
