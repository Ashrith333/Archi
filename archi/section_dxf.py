"""A302 editable millimetre section and locked A3 plotting layout."""
import math

import ezdxf
from ezdxf import units
from ezdxf.lldxf.const import VSF_VIEWPORT_ZOOM_LOCKING

from drawing_set import orthogonal_cut
from model import InputError, is_courtyard, validate_sheet_window


SCALE = 50
ORIGIN = (125 * 25.4 / 72, 250 * 25.4 / 72)
PAPER_LAYER = "ARCHI_A302_PAPER"
VIEW_LAYER = "ARCHI_A302_VIEWPORT"
NOTES_LAYER = "ARCHI_A302_NOTES"
DIM_LAYER = "ARCHI_A302_DIMENSIONS"


def _add_paper_layout(doc, length, height, slab, station, revision):
    """Place the same X/Z geometry as the PDF without duplicating contours."""
    x, y = ORIGIN
    right = x + length / SCALE
    bottom, top = y - slab / SCALE, y + height / SCALE
    doc.layers.new(PAPER_LAYER, dxfattribs={"lineweight":18})
    doc.layers.new(VIEW_LAYER, dxfattribs={"plot":0})
    doc.styles.new("A302_LABEL", dxfattribs={"font":"arial.ttf"})
    doc.header["$TILEMODE"] = 0
    doc.layouts.rename("Layout1", "A302")
    paper = doc.layout("A302")
    paper.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm", scale=(1, 1))
    view = paper.add_viewport(
        center=((x+right)/2, (bottom+top)/2),
        size=(right-x+4, top-bottom+4),
        view_center_point=(length/2, (height-slab)/2),
        view_height=height+slab+4*SCALE,
        dxfattribs={"layer":VIEW_LAYER, "flags":VSF_VIEWPORT_ZOOM_LOCKING},
    )
    # Model annotations remain editable in Model. Dedicated paper labels
    # stay readable and are not clipped by the geometry-only viewport.
    view.freeze(NOTES_LAYER)
    view.freeze(DIM_LAYER)

    def label(text, point, height=2.7):
        paper.add_text(text, height=height, dxfattribs={
            "style":"A302_LABEL", "layer":PAPER_LAYER, "insert":point,
        })

    def line(start, end):
        paper.add_line(start, end, dxfattribs={"layer":PAPER_LAYER})

    paper.add_lwpolyline([(10,10),(410,10),(410,287),(10,287)], close=True,
                         dxfattribs={"layer":PAPER_LAYER})
    label("A302  East-west section", (18,267), 5)
    label(f"B-B at model Y = {station:.12g} mm from southwest origin | West to east", (18,257))
    line((10,37),(410,37))
    label(f"ARCHI / REV {revision} / A3 / 1:50 at 100%", (18,26), 3)
    label("Concept | Cut contours only | Not for construction", (18,17))
    line((340,23),(390,23))
    line((340,21),(340,25))
    line((390,21),(390,25))
    label("50 mm paper calibration", (340,29))

    # Paper annotations state the exported snapshot and do not imply
    # associative dimensions after external edits to the model linework.
    dim_y = bottom - 10
    line((x,dim_y),(right,dim_y))
    for end in (x,right):
        line((end,dim_y-1.5),(end,dim_y+1.5))
    label(f"{length:g} mm E-W", (x+2,dim_y+2))
    label(f"Top +{height:g} mm", (right+8,top))
    label("FFL 0", (right+8,y))
    label(f"Underside -{slab:g} mm", (right+8,min(bottom-2,y-5)))


def _verify_paper_layout(path, length, height, slab, revision):
    try:
        copy = ezdxf.readfile(path)
        audit = copy.audit()
        sheet = copy.layout("A302")
        plot = sheet.dxf_layout.dxf
        view, = (e for e in sheet.query("VIEWPORT") if e.dxf.id != 1)
        tx = view.get_transformation_matrix()
        x, y = ORIGIN
        bar = sheet.query("LINE")
        ok = (
            not audit.errors and not audit.fixes and copy.units == units.MM
            and copy.header["$TILEMODE"] == 0
            and (plot.paper_width,plot.paper_height,plot.plot_paper_units,
                 plot.plot_rotation,plot.scale_numerator,plot.scale_denominator) == (420,297,1,0,1,1)
            and view.dxf.flags & VSF_VIEWPORT_ZOOM_LOCKING
            and view.dxf.layer == VIEW_LAYER and not copy.layers.get(VIEW_LAYER).dxf.plot
            and set(view.frozen_layers) == {NOTES_LAYER,DIM_LAYER}
            and math.dist(tx.transform((0,0,0)), (x,y,0)) < 1e-8
            and math.dist(tx.transform((length,height,0)), (x+length/SCALE,y+height/SCALE,0)) < 1e-8
            and math.dist(tx.transform((0,-slab,0)), (x,y-slab/SCALE,0)) < 1e-8
            and math.isclose(view.dxf.width,length/SCALE+4,rel_tol=0,abs_tol=1e-8)
            and math.isclose(view.dxf.height,(height+slab)/SCALE+4,rel_tol=0,abs_tol=1e-8)
            and any(e.dxf.text == f"ARCHI / REV {revision} / A3 / 1:50 at 100%"
                    for e in sheet.query("TEXT"))
            and any(tuple(e.dxf.start)==(340,23,0) and tuple(e.dxf.end)==(390,23,0) for e in bar)
        )
    except (ezdxf.DXFError, OSError, ValueError, KeyError, TypeError) as exc:
        raise InputError("Could not reopen the A302 CAD plotting layout.") from exc
    if not ok:
        raise InputError("Could not verify the A302 A3 plotting layout.")


def write_a302(model, path, revision):
    if is_courtyard(model):
        raise InputError("The A302 section DXF supports rectangular envelopes only.")
    validate_sheet_window(model)
    section=orthogonal_cut(model,revision)
    length,height,slab=(model[key] for key in ("length","height","slab"))
    doc=ezdxf.new("R2010",setup=True)
    doc.units=units.MM
    doc.header["$MEASUREMENT"]=1
    doc.header["$LUNITS"]=2
    doc.header["$DIMASSOC"]=1
    msp=doc.modelspace()

    def layer(name,color,weight):
        if name not in doc.layers:
            doc.layers.new(name,dxfattribs={"color":color,"lineweight":weight})
        return name

    for contour in section["paths"]:
        source=contour["layer"]
        name=layer("ARCHI_A302_CUT_"+source.upper(),4 if source.startswith("partition_") else
                   34 if source.startswith("assembly_") else 7,35)
        # Native closed curves. Interior loops are preserved independently
        # with their inner winding; nothing fills a pane or doorway void.
        msp.add_lwpolyline(contour["points_mm"][:-1],close=True,
                          dxfattribs={"layer":name})

    size=max(45.,min(110.,min(length,height)/35))
    dimlayer=layer(DIM_LAYER,2,18)
    for p1,p2,base,angle,expected in (
            ((0,-slab),(length,-slab),(0,-slab-3*size),0,length),
            ((length,0),(length,height),(length+5*size,0),90,height),
            ((length,-slab),(length,0),(length+2*size,0),90,slab)):
        item=msp.add_linear_dim(base=base,p1=p1,p2=p2,angle=angle,dimstyle="EZDXF",
                                override={"dimtxt":size,"dimasz":size*.65,"dimexo":size*.18,
                                          "dimexe":size*.25,"dimlfac":1,"dimdec":6,"dimzin":8},
                                dxfattribs={"layer":dimlayer})
        item.render()
        if not math.isclose(item.dimension.get_measurement(),expected,rel_tol=0,abs_tol=1e-6):
            raise InputError("A section dimension does not match the model extent.")

    notes=layer(NOTES_LAYER,7,18)
    station=section["plane"]["coordinate_mm"]
    for i,note in enumerate((
            f"A302 EAST-WEST SECTION | SAVED REVISION {revision}",
            f"CUT B-B AT MODEL Y = {station:.12g} MM FROM SOUTHWEST ORIGIN",
            "CAD X = MODEL X (WEST TO EAST); CAD Y = MODEL Z; FFL = 0",
            "MODEL SPACE 1:1 MM | CUT CONTOURS ONLY | CONCEPT, NOT CONSTRUCTION",
    )):
        msp.add_text(note,height=size,dxfattribs={"layer":notes}).set_placement((0,height+(8-1.7*i)*size))
    doc.set_modelspace_vport(height=max(height+slab+16*size,(length+11*size)*.85),
                            center=((length+4*size)/2,(height-slab+4*size)/2))
    _add_paper_layout(doc,length,height,slab,station,revision)
    if doc.audit().errors:
        raise InputError("Could not create a valid editable section DXF.")
    doc.saveas(path,fmt="asc")
    _verify_paper_layout(path,length,height,slab,revision)
