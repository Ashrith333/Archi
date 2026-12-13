"""Original concept-only four-wing room roof: no engineering/drainage promises."""
import math

import cadquery as cq

from courtyard_ring import validate_graph
from intake import InputError

SIDES = ('south', 'east', 'north', 'west')
PROFILE="room-wing-roof-v1"
SCOPE="room_roof"
PRESET = {'overhang_mm': 240.0, 'inner_rise_mm': 1050.0, 'vertical_thickness_mm': 140.0}
ROOF_LAYERS = tuple('roof_'+side for side in SIDES)


def validate_roof(record):
    expected={"profile":PROFILE,**PRESET}
    if (not isinstance(record,dict) or record!=expected
            or any(type(record[k]) not in (int,float) for k in PRESET)):
        raise InputError("Use the verified four-wing concept room roof preset.")
    return expected


def apply_roof(model):
    base=validate_graph(model)
    if base.get("room_roof"):
        raise InputError("This courtyard already has its supported concept room roof.")
    draft=validate_graph({**base,"room_roof":{"profile":PROFILE,**PRESET}})
    return draft,{"type":"courtyard_room_roof_apply","profile":PROFILE,"scope":SCOPE,"layers":list(ROOF_LAYERS)}


def layer_groups(model):
    if not model.get("room_roof"):
        return []
    return [{"id":SCOPE,"label":"Room roof","layer_ids":list(ROOF_LAYERS)}]


def add_roof_solids(model,shapes):
    if model.get("room_roof"):
        for name,spec in roof_specs(model).items():
            shapes[name]=solid_from_spec(spec)
    return shapes



def roof_specs(raw, options=None):
    graph = validate_graph(raw)
    options = graph.get("room_roof",PRESET) if options is None else options
    d = graph['input']['dimensions_mm']
    length, depth, wall_height = d['length'], d['depth'], d['wall_height']
    x1, y1, x2, y2 = graph['court']['rect_mm']
    walk = d['walk']
    x1, y1, x2, y2 = x1 - walk, y1 - walk, x2 + walk, y2 + walk
    overhang, rise, t = (options[k] for k in ('overhang_mm', 'inner_rise_mm', 'vertical_thickness_mm'))
    if not (0 < overhang <= 1200 and 0 < rise <= 3000 and 0 < t <= 400):
        raise InputError('Concept roof dimensions must be positive and bounded.')
    a, b, A, B = -overhang, -overhang, length + overhang, depth + overhang
    outlines = (((a, b), (A, b), (x2, y1), (x1, y1)),
                ((A, b), (A, B), (x2, y2), (x2, y1)),
                ((A, B), (a, B), (x1, y2), (x2, y2)),
                ((a, B), (a, b), (x1, y1), (x1, y2)))
    runs = (y1 - b, A - x2, B - y2, x1 - a)
    slopes = ((0, rise / runs[0]), (-rise / runs[1], 0),
              (0, -rise / runs[2]), (rise / runs[3], 0))
    result = {}
    for side, outline, run, (dx, dy) in zip(SIDES, outlines, runs, slopes):
        xx, yy = outline[0]
        offset = wall_height - dx * xx - dy * yy
        bottom = [(x, y, wall_height if i < 2 else wall_height + rise) for i, (x, y) in enumerate(outline)]
        key = 'roof_' + side
        result[key] = {'id': key, 'xy': outline, 'bottom': bottom, 'plane': (dx, dy, offset),
                       'pitch_deg': math.degrees(math.atan(rise / run)), 'run_mm': run, 'thickness_mm': t}
    return result


def solid_from_spec(spec):
    bottom = spec['bottom']
    wire = cq.Wire.makePolygon([cq.Vector(*v) for v in (*bottom, bottom[0])])
    part = cq.Solid.extrudeLinear(wire, [], cq.Vector(0, 0, spec['thickness_mm']))
    if not part.isValid() or len(part.Solids()) != 1 or part.Volume() <= 0:
        raise InputError('Could not make the closed concept roof solid.')
    return part


def native_rhino(rhino, spec):
    ox, oy, oz = spec['bottom'][0]
    local = [(x - ox, y - oy) for x, y in spec['xy']]
    curve = rhino.PolylineCurve([rhino.Point3d(x, y, 0) for x, y in (*local, local[0])])
    extrusion = rhino.Extrusion()
    if not extrusion.SetPathAndUp(rhino.Point3d(ox, oy, oz), rhino.Point3d(ox, oy, oz + spec['thickness_mm']),
                                  rhino.Vector3d(0, 1, 0)) or not extrusion.SetOuterProfile(curve, True):
        raise InputError('Could not make the native Rhino room roof path.')
    a, b, _ = spec['plane']
    normal = rhino.Vector3d(-a, -b, 1)
    normal.Unitize()
    extrusion.MiterPlaneNormalAtStart = normal
    extrusion.MiterPlaneNormalAtEnd = normal
    body = extrusion.ToBrep(True)
    if body is None or not body.IsValid or not body.IsSolid or body.SolidOrientation != rhino.BrepSolidOrientation.Outward:
        raise InputError('Could not make an outward native Rhino room roof B-rep.')
    return body
