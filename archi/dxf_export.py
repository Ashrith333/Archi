"""Native editable DXF drawings and an explicit Archi authoring exchange profile."""
import math
import re
from decimal import Decimal
from pathlib import Path

import ezdxf
from ezdxf import units
from ezdxf.enums import TextEntityAlignment
from drawing_projection import partition_plan_rectangles, partition_plan_marks
from model import InputError, validate
from partition import partition_profile

WALLS = ("north", "south", "east", "west")


def _new_drawing(*, setup=False):
    doc = ezdxf.new("R2010", setup=setup)
    doc.units = units.MM
    doc.header["$MEASUREMENT"] = 1
    return doc, doc.modelspace()


def _rectangle(msp, layer, x0, y0, x1, y1):
    msp.add_lwpolyline(
        [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
        close=True, dxfattribs={"layer": layer}
    )


def _gaps(model, wall):
    spans = sorted(
        (o["center"] - o["width"]/2, o["center"] + o["width"]/2)
        for o in model["openings"] if o["wall"] == wall
    )
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def write_dxf_plan(model, path):
    """Write editable model-space XY geometry in mm, with projected opening gaps."""
    doc, msp = _new_drawing(setup=True)
    length, depth, thickness = (model[k] for k in ("length", "depth", "thickness"))
    for wall in WALLS:
        layer = "ARCHI_WALL_" + wall.upper()
        doc.layers.new(layer, dxfattribs={"color": 7, "lineweight": 35})
        if wall in ("north", "south"):
            start, stop = 0, length
            y0, y1 = (depth-thickness, depth) if wall == "north" else (0, thickness)
            def segment(a, b):
                _rectangle(msp, layer, a, y0, b, y1)
        else:
            start, stop = thickness, depth-thickness
            x0, x1 = (length-thickness, length) if wall == "east" else (0, thickness)
            def segment(a, b):
                _rectangle(msp, layer, x0, a, x1, b)
        for a, b in _gaps(model, wall):
            if a > start:
                segment(start, a)
            start = max(start, b)
        if start < stop:
            segment(start, stop)

    doc.layers.new("ARCHI_SLAB", dxfattribs={"color": 8, "linetype": "DASHED", "lineweight": 13})
    _rectangle(msp, "ARCHI_SLAB", 0, 0, length, depth)

    height = max(1.0, min(150.0, thickness*0.6, length/32, depth/32))
    doc.layers.new("ARCHI_OPENING_LABELS", dxfattribs={"color": 3})
    for opening in model["openings"]:
        center, wall = opening["center"], opening["wall"]
        point = {
            "north": (center, depth + 1.5*height),
            "south": (center, -1.5*height),
            "east": (length + 3*height, center),
            "west": (-3*height, center),
        }[wall]
        msp.add_text(
            opening["id"], height=height, dxfattribs={"layer": "ARCHI_OPENING_LABELS"}
        ).set_placement(point, align=TextEntityAlignment.MIDDLE_CENTER)

    parts=model.get("partitions",[])
    if parts:
        label_layer="ARCHI_PARTITION_LABELS"
        doc.layers.new(label_layer,dxfattribs={"color":4})
        for part in parts:
            layer="ARCHI_PARTITION_"+part["id"]
            doc.layers.new(layer,dxfattribs={"color":4,"lineweight":25})
            for bounds in partition_plan_rectangles(part):
                _rectangle(msp,layer,*bounds)
            rotation=90 if part["axis"]=="y" else 0
            part_label_height=min(height,max(1.0,part["thickness"]*0.65))
            for mark,point in partition_plan_marks(part):
                msp.add_text(mark,height=part_label_height,
                             dxfattribs={"layer":label_layer,"rotation":rotation}).set_placement(
                    point,align=TextEntityAlignment.MIDDLE_CENTER)

    # Fit enough space to show projected opening labels outside the plan.
    doc.set_modelspace_vport(height=depth + max(8*height, depth*0.15),
                            center=(length/2, depth/2))
    doc.saveas(path, fmt="asc")


def _number(value):
    if not math.isfinite(value):
        raise ValueError("Non-finite DXF dimension.")
    # Keep up to 12 decimals, matching the exchange profile's numeric grammar.
    # This is substantially finer than its 1e-6 mm geometry tolerance.
    return format(Decimal(str(value)).quantize(Decimal("0.000000000001")), "f").rstrip("0").rstrip(".")


def write_dxf_exchange(model, path):
    """Write a strict ASCII Archi Envelope V1–V4 drawing for validated reimport."""
    parts=model.get("partitions",[])
    if parts:
        validate(model)
    spanning=next((part["id"] for part in parts if part.get("topology")=="spanning"),None)
    branch=next((part for part in parts if part.get("topology")=="branch"),None)
    profile=partition_profile(parts)
    doc, msp = _new_drawing()
    length, depth = (model[k] for k in ("length", "depth"))
    doc.layers.new("ARCHI_OUTLINE", dxfattribs={"color": 7})
    _rectangle(msp, "ARCHI_OUTLINE", 0, 0, length, depth)
    doc.layers.new("ARCHI_NOTES", dxfattribs={"color": 8})
    notes = [
        f"ARCHI ENVELOPE V{profile}", "FFL=0",
        f"WALL_THICKNESS={_number(model['thickness'])}",
        f"WALL_HEIGHT={_number(model['height'])}",
        f"SLAB_THICKNESS={_number(model['slab'])}",
    ]
    if spanning:
        notes.append(f"SPANNING_PARTITION {spanning}")
    if branch is not None:
        notes.append(f'BRANCH_PARTITION {branch["id"]} HOST={branch["host"]}')
    if not model["openings"]:
        notes.append("OPENINGS=NONE")
    for opening in model["openings"]:
        label, host = opening["id"], opening["wall"].upper()
        if not re.fullmatch(r"[DW][0-9]{1,4}", label):
            raise ValueError("DXF model export requires an opening ID like D01 or W01.")
        layer = "ARCHI_OPENING_" + label
        doc.layers.new(layer, dxfattribs={"color": 3})
        lo = opening["center"] - opening["width"]/2
        hi = opening["center"] + opening["width"]/2
        if host in ("NORTH", "SOUTH"):
            side = depth if host == "NORTH" else 0
            p, q = (lo, side), (hi, side)
        else:
            side = length if host == "EAST" else 0
            p, q = (side, lo), (side, hi)
        msp.add_line(p, q, dxfattribs={"layer": layer})
        notes.append(
            f"OPENING {label} HOST={host} HEIGHT={_number(opening['height'])} "
            f"SILL={_number(opening['base'])}"
        )
    for part in sorted(parts,key=lambda p:p["id"]):
        mark,center=part["id"],part["centerline"]
        layer="ARCHI_PARTITION_"+mark
        doc.layers.new(layer,dxfattribs={"color":4})
        def xy(station):
            return (station,center) if part["axis"]=="x" else (center,station)
        msp.add_line(xy(part["start"]),xy(part["end"]),dxfattribs={"layer":layer})
        notes.append(f"PARTITION {mark} THICKNESS={_number(part['thickness'])} HEIGHT={_number(part['height'])}")
        if "doorway" in part:
            door=part["doorway"]
            door_layer="ARCHI_PARTITION_OPENING_"+door["id"]
            doc.layers.new(door_layer,dxfattribs={"color":3})
            half=door["width"]/2
            msp.add_line(xy(door["center"]-half),xy(door["center"]+half),dxfattribs={"layer":door_layer})
            notes.append(f"INTERIOR_DOOR {door['id']} HOST={mark} HEIGHT={_number(door['height'])}")
    height = max(1.0, min(100.0, depth/50))
    for i, note in enumerate(notes):
        msp.add_text(note, height=height, dxfattribs={"layer": "ARCHI_NOTES"}) \
            .set_placement((0, -(i+2)*height*1.4))
    doc.set_modelspace_vport(height=depth*1.25, center=(length/2, depth/2))
    doc.saveas(path, fmt="asc")
    if profile==4:
        # Do not hand out an "editable exchange" whose own strict intake
        # would alter the topology or the exact dimensions it advertises.
        from dxf_import import parse_dxf
        expected={k:model[k] for k in ("length","depth","thickness","height","slab")}
        expected["openings"]=sorted(model["openings"],key=lambda item:item["id"])
        expected["partitions"]=sorted(parts,key=lambda item:item["id"])
        message="The normalized V4 DXF cannot preserve the exact authored graph at this precision."
        try:
            reimported,_,_=parse_dxf(Path(path).read_bytes())
        except InputError:
            raise InputError(message) from None
        if reimported!=expected:
            raise InputError(message)
