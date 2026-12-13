"""A302 native, editable model-space section for a saved rectangular envelope."""
import math

import ezdxf
from ezdxf import units

from drawing_set import orthogonal_cut
from model import InputError, is_courtyard, validate_sheet_window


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
    dimlayer=layer("ARCHI_A302_DIMENSIONS",2,18)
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

    notes=layer("ARCHI_A302_NOTES",7,18)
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
    if doc.audit().errors:
        raise InputError("Could not create a valid editable section DXF.")
    doc.saveas(path,fmt="asc")
