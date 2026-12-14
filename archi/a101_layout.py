"""A101 only. The plan is authoritative model geometry, never scaled PDF linework.

The server passes a *generated* individual A101 PDF from this same saved revision.
Paper annotations are static; they do not track edits after export.
"""
from io import StringIO
from math import dist
from intake import InputError

MM = 25.4 / 72
ORIGIN = 125 * MM, 200 * MM
SCALE = 50


def _require(ok):
    if not ok:
        raise InputError("Cannot verify an unframed rectangular A101 A3 layout at 1:50.")


def _bodies(m):
    # Reproduce the exact projected spans used by the A101 sheet. Reject stacked
    # openings when they overlap in projection, not just in three dimensions.
    L, D, T = m["length"], m["depth"], m["thickness"]
    for wall in ("north", "south", "east", "west"):
        along_x = wall in ("north", "south")
        low = {"north": D-T, "south": 0, "east": L-T, "west": 0}[wall]
        start, end = (0, L) if along_x else (T, D-T)
        gaps = sorted((o["center"]-o["width"]/2, o["center"]+o["width"]/2)
                      for o in m["openings"] if o["wall"] == wall)
        for a, b in gaps + [(end, end)]:
            _require(start < a <= b <= end)
            bounds = (start, low, a, low+T) if along_x else (low, start, low+T, a)
            yield "ARCHI_WALL_" + wall.upper(), bounds
            start = b
    if m.get("partitions"):
        from drawing_projection import partition_plan_rectangles
        for part in m["partitions"]:
            for box in partition_plan_rectangles(part):
                yield "ARCHI_PARTITION_" + part["id"], box


def _rect(space, layer, box):
    a, b, c, d = box
    space.add_lwpolyline([(a,b), (c,b), (c,d), (a,d)], close=True,
                         dxfattribs={"layer": layer})


def _paper(page, layout, bodies, revision, orthogonal, model):
    _require(not page.rotation and abs(page.rect.width*MM-420) < .01
             and abs(page.rect.height*MM-297) < .01 and not page.get_images())
    def xy(p):
        return p[0]*MM, (page.rect.height-p[1])*MM

    expected = [(ORIGIN[0]+a/SCALE, ORIGIN[1]+b/SCALE,
                 ORIGIN[0]+c/SCALE, ORIGIN[1]+d/SCALE) for _, (a,b,c,d) in bodies]
    L, D = model["length"], model["depth"]
    station = next((o["center"] for o in model["openings"]
                    if o["id"].startswith("D") and o["wall"] in ("north", "south")), L/2)
    x = ORIGIN[0]+station/SCALE
    borders = vertical = horizontal = bars = 0
    for path in page.get_drawings():
        _require(len(path["items"]) == 1 and path["type"] in ("s", "fs"))
        kind, a, b = path["items"][0]
        if kind == "re":
            _require(b == 1)
            box = (*xy(a.bl), *xy(a.tr))
            if path["fill"] is not None:
                # Guard registration to 0.001 mm on paper only. Never use these
                # floating point coordinates for the DXF model or viewport.
                matches = [r for r in expected if dist(r, box) < .001]
                _require(len(matches) == 1)
                expected.remove(matches[0])
            else:
                _require(dist(box, (28*MM,28*MM,420-28*MM,297-28*MM)) < .001)
                _rect(layout, "A101_BORDER", box)
                borders += 1
        else:
            _require(kind == "l" and path["fill"] is None)
            dashed = path["dashes"].replace(" ", "")
            _require(dashed in ("[]0", "[53]0"))
            cut = dashed == "[53]0"
            if cut:
                lo, hi = xy(a), xy(b)
                if abs(lo[0]-hi[0]) < .001:
                    _require(dist((*lo,*hi), (x,170*MM,x,237*MM+D/SCALE)) < .001)
                    vertical += 1
                else:
                    _require(orthogonal and ORIGIN[1] < lo[1] < ORIGIN[1]+D/SCALE and
                             dist((*lo,*hi), (118*MM,lo[1],132*MM+L/SCALE,lo[1])) < .001)
                    horizontal += 1
            bars += dist((*xy(a), *xy(b)), (420-210*MM,75*MM,470-210*MM,75*MM)) < .001
            layout.add_line(xy(a), xy(b), dxfattribs={"layer":"A101_CUT" if cut else "A101_RULE"})
    _require(not expected and borders == bars == vertical == 1 and horizontal == int(orthogonal))
    labels = []
    for span in page.get_texttrace():
        _require(span["dir"] == (1., 0.) and span["type"] == 0 and span["chars"]
                 and span["font"] in ("Helvetica", "Helvetica-Bold"))
        text = "".join(chr(ch[0]) for ch in span["chars"])
        labels.append(" ".join(text.split()))
        layout.add_text(text, height=span["size"]*.718*MM,
                        dxfattribs={"style":"PLAN_FONT", "layer":"A101_TEXT",
                                    "insert":xy(span["chars"][0][2])})
    _require("A101 Ground floor plan" in labels and f"ARCHI / REV {revision} / A3" in labels
             and any(s.startswith("1:50 at 100%") for s in labels)
             and any("A302" in s for s in labels) == orthogonal)


def export_layout(model, revision, pdf, *, orthogonal=False):
    import ezdxf
    from ezdxf.lldxf.const import VSF_VIEWPORT_ZOOM_LOCKING
    import fitz

    _require(type(revision) is int and revision > 0 and type(orthogonal) is bool
             and not model.get("window_assemblies") and "schema" not in model)
    bodies = list(_bodies(model))
    L, D = model["length"], model["depth"]
    doc = ezdxf.new("R2010", units=ezdxf.units.MM)
    doc.header["$MEASUREMENT"] = 1
    doc.header["$TILEMODE"] = 0
    doc.styles.new("PLAN_FONT", dxfattribs={"font":"arial.ttf"})
    doc.linetypes.new("PLAN_DASH", dxfattribs={"pattern":[8*MM,5*MM,-3*MM]})
    for name in ("A101_BORDER", "A101_RULE", "A101_CUT", "A101_TEXT", "A101_VIEWPORT"):
        doc.layers.new(name, dxfattribs={"plot":int(name != "A101_VIEWPORT"),
                                         "linetype":"PLAN_DASH" if name == "A101_CUT" else "Continuous"})
    for name, box in bodies:
        if not doc.layers.has_entry(name):
            doc.layers.new(name, dxfattribs={"lineweight":25 if "PARTITION" in name else 35})
        _rect(doc.modelspace(), name, box)
    doc.set_modelspace_vport(height=max(D*1.3, L), center=(L/2,D/2))
    doc.layouts.rename("Layout1", "A101")
    layout = doc.layout("A101")
    layout.page_setup(size=(420,297), units="mm", scale=(1,1))
    # 2 mm paper breathing room each side; 1:50 locked viewport, not a fit.
    layout.add_viewport(center=(ORIGIN[0]+L/(2*SCALE), ORIGIN[1]+D/(2*SCALE)),
                        size=(L/SCALE+4, D/SCALE+4), view_center_point=(L/2,D/2),
                        view_height=D+4*SCALE, dxfattribs={"layer":"A101_VIEWPORT",
                                                          "flags":VSF_VIEWPORT_ZOOM_LOCKING})
    try:
        with fitz.open(stream=pdf, filetype="pdf") as src:
            _require(len(src) == 1)
            _paper(src[0], layout, bodies, revision, orthogonal, model)
        stream = StringIO()
        doc.write(stream)
        data = stream.getvalue()
        reopened = ezdxf.read(StringIO(data))
        audit = reopened.audit()
        _require(not audit.errors and not audit.fixes)
        saved = reopened.layout("A101")
        plot = saved.dxf_layout.dxf
        views = [v.dxf for v in saved.query("VIEWPORT") if v.dxf.id != 1]
        _require(reopened.units == ezdxf.units.MM and len(views) == 1 and
                 (plot.paper_width, plot.paper_height, plot.plot_paper_units, plot.plot_rotation,
                  plot.scale_numerator, plot.scale_denominator) == (420,297,1,0,1,1))
        view = views[0]
        _require(view.flags & VSF_VIEWPORT_ZOOM_LOCKING and
                 abs(view.view_height/view.height-SCALE) < 1e-9 and
                 dist(tuple(view.view_center_point)[:2], (L/2,D/2)) < 1e-8 and
                 dist((view.center.x-L/(2*SCALE),view.center.y-D/(2*SCALE)), ORIGIN) < 1e-8)
        return data.encode("utf-8")
    except InputError:
        raise
    except (ValueError, RuntimeError, IndexError, TypeError, ezdxf.DXFError) as exc:
        raise InputError("The A101 CAD layout could not be verified.") from exc
