"""Exact cardinal section projection helpers for the fixed four-wing roof."""
from intake import InputError

ROOF_FILL = (.58, .38, .30)
ROOF_STROKE = (.43, .25, .20)
ROOF_LAYER = 'ARCHI_COURT_ROOM_ROOF_ABOVE'


def plan_rings(graph):
    """Two real boundary loops of the room roof's XY projection; never cut material."""
    roof = graph.get('room_roof')
    if roof is None:
        return ()
    dim = graph['input']['dimensions_mm']
    overhang = roof['overhang_mm']
    x, y, X, Y = graph['court']['rect_mm']
    walk = dim['walk']
    return ((-overhang, -overhang, dim['length'] + overhang, dim['depth'] + overhang),
            (x - walk, y - walk, X + walk, Y + walk))


def cardinal_outline(graph, dimension, reflected=False):
    """Six external points of the union of the four actual cardinal roof projections."""
    roof = graph.get('room_roof')
    if roof is None:
        return ()
    if dimension not in ('length', 'depth'):
        raise InputError('The room roof silhouette must be a cardinal view.')
    dim = graph['input']['dimensions_mm']
    H, width = dim['wall_height'], dim[dimension]
    t, rise, o = (roof[key] for key in ('vertical_thickness_mm', 'inner_rise_mm', 'overhang_mm'))
    _, inner = plan_rings(graph)
    a, b = (inner[0], inner[2]) if dimension == 'length' else (inner[1], inner[3])
    points = ((-o, H), (width + o, H), (width + o, H + t),
              (b, H + rise + t), (a, H + rise + t), (-o, H + t))
    return tuple((width - u, z) for u, z in points) if reflected else points


def draw_plan_edge(c, graph, x, y, k):
    rings = plan_rings(graph)
    if not rings:
        return
    # The inner edge is already shown by the coincident outer canopy trace.
    a, b, A, B = rings[0]
    c.saveState()
    c.setStrokeColorRGB(*ROOF_STROKE)
    c.setLineWidth(.9)
    c.setDash([7, 2, 1, 2], 0)
    c.rect(x + a*k, y + b*k, (A-a)*k, (B-b)*k, stroke=1, fill=0)
    c.restoreState()


def draw_elevation(c, graph, dimension, reflected, x, ffl, k):
    points = cardinal_outline(graph, dimension, reflected)
    if not points:
        return
    c.saveState()
    c.setStrokeColorRGB(*ROOF_STROKE)
    c.setFillColorRGB(*ROOF_FILL)
    c.setLineWidth(.45)
    path = c.beginPath()
    path.moveTo(x+points[0][0]*k, ffl+points[0][1]*k)
    for u, z in points[1:]:
        path.lineTo(x+u*k, ffl+z*k)
    path.close()
    c.drawPath(path, stroke=1, fill=1)
    c.restoreState()
