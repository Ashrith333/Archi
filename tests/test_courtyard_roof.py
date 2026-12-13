"""Native physical roof: West-entry mixed-unit project, original history, exact scope."""
from itertools import combinations
from urllib.error import HTTPError
import unittest

import cadquery as cq
import fitz
import test_courtyard_workflow as base
import test_courtyard_rhino as rhino
import test_courtyard_two_windows as shared
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

COMMAND = 'Apply the concept room roof'
WINGS = {
    'roof_south': (((-240, -240), (11500, -240), (8090, 1690), (3170, 1690)), 1, -240, 1690, 2250766000),
    'roof_north': (((-240, 8360), (3170, 6430), (8090, 6430), (11500, 8360)), 1, 8360, 6430, 2250766000),
    'roof_east': (((11500, -240), (11500, 8360), (8090, 6430), (8090, 1690)), 0, 11500, 8090, 3184258000),
    'roof_west': (((-240, -240), (3170, 1690), (3170, 6430), (-240, 8360)), 0, -240, 3170, 3184258000),
}


class CourtyardRoof(unittest.TestCase):
    request = shared.CourtyardTwoWindows.request
    setUp = shared.CourtyardTwoWindows.setUp
    launch = shared.CourtyardTwoWindows.launch
    stop = staticmethod(shared.CourtyardTwoWindows.stop)
    call = shared.CourtyardTwoWindows.call
    reject = shared.CourtyardTwoWindows.reject
    snapshot = shared.CourtyardTwoWindows.snapshot
    create = shared.CourtyardTwoWindows.create
    same = shared.CourtyardTwoWindows.same
    reconstruct = rhino.CourtyardRhino.reconstruct
    rhino_download = rhino.CourtyardRhino.download
    parse = shared.CourtyardTwoWindows.parse
    glb_vertices = base.CourtyardWorkflow.glb_vertices

    def wedge(self, key):
        polygon, direction, start, end, volume = WINGS[key]

        def prism(points, vector):
            wire = cq.Wire.makePolygon([cq.Vector(*pt) for pt in points], close=True)
            return cq.Solid.extrudeLinear(wire, [], vector)

        vertical = prism([(x, y, 2700) for x, y in polygon], (0, 0, 1500))
        profile = ((start, 2810), (end, 3860), (end, 4000), (start, 2950))
        sloped = prism([(-500, u, z) if direction else (u, -500, z) for u, z in profile],
                       (12500, 0, 0) if direction else (0, 9500, 0))
        result = vertical.intersect(sloped).wrapped
        self.assertAlmostEqual(q.volume(result), volume, delta=1)
        return result

    def sheets(self, at):
        catalog = self.call(at + '/drawings?revision=2')
        self.assertEqual(catalog['scale'], '1:50')
        factor = 72 / 25.4 / 50
        with fitz.open(stream=self.call(catalog['download_url']), filetype='pdf') as pdf:
            def polygons(page):
                return [ring for d in page.get_drawings() if d['fill'] and v.close(d['fill'], (.58, .38, .30), .004)
                        for ring in v.contours(d)]
            self.assertFalse(polygons(pdf[0]))
            for index, area in ((1, 540400), (2, 954800)):
                self.assertAlmostEqual(sum(map(v.area, polygons(pdf[index]))) / factor**2, area, delta=40)
            silhouette = polygons(pdf[3])
            x0, y0, x1, y1 = v.bounds([pt for ring in silhouette for pt in ring])
            self.assertAlmostEqual((x1 - x0) / factor, 11740, delta=.085)
            self.assertAlmostEqual((y1 - y0) / factor, 1190, delta=.085)
        dx = self.parse(self.call(at + '/export/dxf?revision=2'))
        roof = [e for e in dx.modelspace().query('LWPOLYLINE') if e.dxf.layer == 'ARCHI_COURT_ROOM_ROOF_ABOVE']
        self.assertCountEqual([v.bounds(list(e.get_points('xy'))) for e in roof],
                              [(-240, -240, 11500, 8360), (3170, 1690, 8090, 6430)])
        self.assertTrue(all(e.closed for e in roof))
        self.assertEqual(dx.layers.get('ARCHI_COURT_ROOM_ROOF_ABOVE').dxf.linetype.upper(), 'DASHED')
        self.assertFalse(any(e.dxf.layer.startswith('ARCHI_COURT_CUT_ROOF') for e in dx.modelspace()))

    def test_exact_roof_and_history(self):
        self.launch()
        brief = base.CASES[1][1]
        a, b = self.create(brief), self.create(brief)
        at, other = ('/api/projects/' + p['id'] for p in (a, b))
        chat = at + '/chat'
        step1 = self.call(at + '/export/step?revision=1')
        pdf1 = self.call(at + '/export/drawing-set?revision=1')
        before = self.snapshot()
        self.reject(chat + '/propose', {'revision': 1, 'instruction': 'Design a drainage-certified roof'}, 422)
        body = {'revision': 1, 'instruction': COMMAND}
        offer = self.call(chat + '/propose', body)
        self.assertFalse(offer['committed'])
        self.assertEqual((offer['operation']['type'], offer['operation']['profile']),
                         ('courtyard_room_roof_apply', 'room-wing-roof-v1'))
        self.assertEqual({m['layer'] for m in offer['preview']['meshes']}, set(WINGS))
        self.assertEqual({m['layer']: round(m['added_mm3']) for m in offer['preview']['changes']},
                         {key: row[-1] for key, row in WINGS.items()})
        signed = {**body, 'proposal_token': offer['proposal_token']}
        self.reject(other + '/chat/apply', signed, 422)
        self.assertEqual(self.snapshot(), before)
        saved = self.call(chat + '/apply', signed)
        self.assertEqual((saved['id'], saved['revision']), (a['id'], 2))
        self.assertEqual({k: val for k, val in saved['model'].items() if k != 'room_roof'}, a['model'])
        self.reject(chat + '/apply', signed, 409)
        frozen = self.snapshot()
        previous = read_step(step1, self.folder)
        full = read_step(self.call(at + '/export/step?revision=2'), self.folder)
        roof = read_step(self.call(at + '/export/step?revision=2&layers=room_roof'), self.folder)
        self.assertEqual((len(previous), len(full), len(roof)), (20, 24, 4))
        clear = q.box(3170, 1690, 2700, 8090, 6430, 4100)
        for piece in roof:
            self.assertAlmostEqual(q.common_volume(piece, clear), 0, delta=1)
        for x, y in combinations(roof, 2):
            self.assertAlmostEqual(q.common_volume(x, y), 0, delta=1)
        for old in previous:
            same, = [x for x in full if v.close(q.bounds(x), q.bounds(old), .01)]
            self.same(old, same)
        for key in WINGS:
            truth = self.wedge(key)
            actual, = [x for x in roof if v.close(q.bounds(x), q.bounds(truth), .01)]
            self.same(actual, truth)
        self.assertEqual(set(self.glb_vertices(self.call(at + '/export/glb?revision=2&layers=room_roof'))), set(WINGS))
        if rhino.rh is not None:
            for name, body in self.rhino_download(at, 2, set(WINGS)).items():
                self.same(body, self.wedge(name))
        if q.ifcopenshell is not None:
            file = q.ifcopenshell.file.from_string(self.call(at + '/export/ifc?revision=2').decode('ascii'))
            parent, = file.by_type('IfcRoof')
            group, = parent.IsDecomposedBy
            native = {item.Tag: item for item in group.RelatedObjects}
            self.assertIsNone(parent.Representation)
            self.assertEqual(set(native), set(WINGS))
            for name, child in native.items():
                self.assertTrue(child.is_a('IfcSlab'))
                self.assertEqual(child.PredefinedType, 'ROOF')
                self.same(q.read_brep(child, q.settings()), self.wedge(name))
        for axis, pos, area, count in (('x', 5630, 270200, 2), ('y', 4060, 477400, 2), ('z', 1000, 0, 0)):
            cut = self.call(at + f'/section?axis={axis}&coordinate_mm={pos}&revision=2')
            pieces = [n for key, n in cut['layer_area_mm2'].items() if key in WINGS]
            self.assertEqual(len(pieces), count)
            for value in pieces:
                self.assertAlmostEqual(value, area, delta=.001)
        self.sheets(at)
        self.assertEqual(self.call(at + '/export/step?revision=1'), step1)
        self.assertEqual(self.call(at + '/export/drawing-set?revision=1'), pdf1)
        self.assertEqual(self.snapshot(), frozen)
        self.call(other + '/rules', {'revision': 1, 'exterior_locked': True})
        frozen = self.snapshot()
        self.reject(other + '/chat/propose', {'revision': 2, 'instruction': COMMAND}, 422)
        self.assertEqual(self.snapshot(), frozen)

    def test_eave_envelope_respects_recorded_plot_cap_without_writes(self):
        self.launch()
        text = ('Design a single-storey courtyard house with four rooms and covered walk; '
                'plot 12.5 m by 8.55 m; footprint 12.5 m by 8.55 m')
        preview = self.call('/api/brief/preview', {'brief': text})
        self.assertEqual(preview['plot_bound_mm'], [12500, 8550])
        p = self.call('/api/projects/from-brief', {'brief': text, 'review_token': preview['review_token']})
        at = '/api/projects/' + p['id']
        saved = self.snapshot()
        with self.assertRaises(HTTPError) as err:
            self.call(at + '/chat/propose', {'revision': 1, 'instruction': COMMAND})
        self.assertEqual(err.exception.code, 422)
        self.assertIn('stated plot dimensions', err.exception.read().decode())
        self.assertEqual(self.snapshot(), saved)
        self.assertEqual(self.call(at)['revision'], 1)
