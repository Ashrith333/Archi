"""Editable cut contours, not paper layouts, for two bounded courtyard sections."""
from io import StringIO
import re

import ezdxf

from courtyard_ring import section_stations, solids, validate_graph
from model import InputError
from section_view import cut_section


AXIS = {"C301": "x", "C302": "y"}
UNSUPPORTED = {"windows", "window_assemblies", "glazing", "room_roof",
               "interior_screen", "room_link"}


def _contours(model, sheet, revision):
    if sheet not in AXIS:
        raise InputError("Select courtyard section C301 or C302.")
    g = validate_graph(model)
    if "court_center_mm" in g["input"] or UNSUPPORTED.intersection(g):
        raise InputError("Section linework supports the centered courtyard without windows or other assemblies.")
    axis = AXIS[sheet]
    cut = cut_section(solids(g), axis=axis, coordinate_mm=section_stations(g)[axis], revision=revision)
    expected = []
    for path in cut["paths"]:
        source = path["layer"]
        ring = path["points_mm"]
        if (path["role"] != "outer" or path["closed"] is not True or ring[0] != ring[-1]
                or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", source)):
            raise InputError("Only supported outer cut contours can be exported; no holes are flattened.")
        name = f"ARCHI_{sheet}_CUT_{source.upper()}"
        expected.append((name, [tuple(xy) for xy in ring[:-1]]))
    if not expected:
        raise InputError("No editable cut contours were found.")
    return expected


def supported_sheets(model, revision):
    available = []
    for sheet in AXIS:
        try:
            _contours(model, sheet, revision)
        except (InputError, ValueError):
            continue
        available.append(sheet)
    return available


def linework(model, sheet, revision):
    expected = _contours(model, sheet, revision)
    doc = ezdxf.new("R2010", units=ezdxf.units.MM)
    doc.header["$MEASUREMENT"] = 1
    doc.header["$TILEMODE"] = 1
    msp = doc.modelspace()
    for name, points in expected:
        if name not in doc.layers:
            doc.layers.new(name)
        msp.add_lwpolyline(points, format="xy", close=True, dxfattribs={"layer": name})
    stream = StringIO()
    doc.write(stream)
    try:
        reopened = ezdxf.read(StringIO(stream.getvalue()))
        audit = reopened.audit()
        if (audit.errors or audit.fixes or reopened.units != ezdxf.units.MM
                or any(len(layout) for layout in reopened.layouts if layout.name != "Model")
                or [e.dxftype() for e in reopened.modelspace()] != ["LWPOLYLINE"] * len(expected)
                or any(not e.closed for e in reopened.modelspace())
                or [(e.dxf.layer, list(e.get_points("xy"))) for e in reopened.modelspace()] != expected):
            raise InputError("Could not reopen the exact section contours.")
    except (ezdxf.DXFError, ValueError, TypeError) as exc:
        raise InputError("Section linework could not be verified as editable DXF.") from exc
    return stream.getvalue().encode("ascii")
