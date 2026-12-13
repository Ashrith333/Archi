"""Four marks cross exterior faces without changing unrelated native assemblies."""
import unittest

import fitz
import test_courtyard_glazing as glass
import test_courtyard_two_windows as pair
import test_courtyard_layer_locks as locks
import test_courtyard_workflow as base
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

MOVE = 'Move both windows on the east wall 175 mm north'
SOUTH = 'Add window W34 to the south wall, station 6920 mm, width 1060 mm, height 930 mm, sill 1300 mm'
NORTH = 'Add window W81 to the north wall, station 3560 mm, width 900 mm, height 900 mm, sill 1290 mm'


class CourtyardFacades(unittest.TestCase):
    request = pair.CourtyardTwoWindows.request
    setUp = pair.CourtyardTwoWindows.setUp
    launch = pair.CourtyardTwoWindows.launch
    stop = staticmethod(pair.CourtyardTwoWindows.stop)
    call = pair.CourtyardTwoWindows.call
    reject = pair.CourtyardTwoWindows.reject
    snapshot = pair.CourtyardTwoWindows.snapshot
    create = pair.CourtyardTwoWindows.create
    apply = pair.CourtyardTwoWindows.apply
    same = pair.CourtyardTwoWindows.same
    parse = pair.CourtyardTwoWindows.parse
    lock = locks.CourtyardLayerLocks.lock

    def pdf_holes(self, at, rev, holes):
        catalog = self.call(at + f'/drawings?revision={rev}')
        pages = {s['id']: i for i, s in enumerate(catalog['sheets'])}
        self.assertEqual(set(pages), {'C101', 'C301', 'C302', *holes})
        raw = self.call(catalog['download_url'])
        with fitz.open(stream=raw, filetype='pdf') as pdf:
            for code, expected in holes.items():
                page, pt = pdf[pages[code]], 72 / 25.4
                k = pt / 50
                cut = [v.bounds([((x - 45*pt)/k, (page.rect.height - 52*pt - y)/k - 166) for x, y in p])
                       for d in page.get_drawings() if d['fill'] and v.close(d['fill'], (.22, .34, .38), .004)
                       for p in v.contours(d)]
                for hole in expected:
                    self.assertEqual(sum(v.close(x, hole, .085) for x in cut), 1, (code, hole, cut))
        return raw

    def test_native_multi_facade_revisions(self):
        self.launch()
        p = self.create(base.CASES[0][1])
        at = '/api/projects/' + p['id']
        chat = at + '/chat'
        for rev, text in enumerate((pair.OLD, pair.NEW.replace('567 cm', '511 cm'), glass.W73), 1):
            self.assertEqual(self.apply(at, rev, text)['revision'], rev + 1)
        frozen = self.snapshot()
        for text in (NORTH.replace('W81', 'W64'),
                     'Add window W82 to the east wall, station 5980 mm, width 500 mm, height 900 mm, sill 1200 mm'):
            self.reject(chat + '/propose', {'revision': 4, 'instruction': text}, 422)
        self.assertEqual(self.snapshot(), frozen)
        self.apply(at, 4, 'Apply timber grid to W73')
        self.apply(at, 5, 'Glaze W73')
        saved = self.apply(at, 6, SOUTH)
        self.assertEqual([w['id'] for w in saved['model']['windows']], ['W21', 'W34', 'W64', 'W73'])
        self.assertEqual(saved['model']['glazing'][0]['opening'], 'W73')
        self.assertEqual(saved['model']['window_assemblies'][0]['opening'], 'W73')
        old_pdf = self.pdf_holes(at, 7, {'C401': [(6390, 1300, 7450, 2230)],
                                       'C402': [(2020, 840, 3120, 1915), (4640, 1240, 5580, 2250)],
                                       'C414': [(3195, 1260, 4205, 2300)]})
        self.reject(at + '/drawings/C414?revision=2', None, 404)
        self.reject(at + '/drawings/C403?revision=7', None, 404)
        self.assertEqual(self.lock(at, 7, 'outside_west')['revision'], 8)
        frozen = self.snapshot()
        for text in (NORTH, 'Move both windows on the west wall 100 mm north'):
            self.reject(chat + '/propose', {'revision': 8, 'instruction': text}, 422)
        payload = {'revision': 8, 'instruction': MOVE}
        draft = self.call(chat + '/propose', payload)
        self.assertEqual([m['opening'] for m in draft['operation']['members']], ['W21', 'W64'])
        self.assertEqual([m['layer'] for m in draft['preview']['meshes']], ['outside_east'])
        for key in ('removed_mm3', 'added_mm3'):
            self.assertAlmostEqual(draft['preview']['change'][key], 66407250, delta=1)
        self.assertEqual(self.snapshot(), frozen)
        changed = self.call(chat + '/apply', {**payload, 'proposal_token': draft['proposal_token']})
        self.assertEqual((changed['id'], changed['revision']), (p['id'], 9))
        old, now = [read_step(self.call(at + f'/export/step?revision={r}'), self.folder) for r in (8, 9)]
        self.assertEqual((len(old), len(now)), (27, 27))
        east = q.box(12158, 182, 0, 12340, 7998, 2920)
        for lo, hi, z, top in ((2195, 3295, 840, 1915), (4815, 5755, 1240, 2250), (3674, 4506, 0, 2070)):
            east = q.cut(east, q.box(12158, lo, z, 12340, hi, top))
        for prior in old:
            same, = [s for s in now if v.close(q.bounds(s), q.bounds(prior), .01)]
            self.same(same, east if v.close(q.bounds(prior), q.bounds(east), .01) else prior)
        if q.ifcopenshell is not None:
            before, after = [q.ifcopenshell.file.from_string(self.call(at + f'/export/ifc?revision={r}').decode('ascii'))
                             for r in (8, 9)]
            self.assertEqual({e.GlobalId for e in before.by_type('IfcRoot')}, {e.GlobalId for e in after.by_type('IfcRoot')})
            hosts = {r.RelatedOpeningElement.Tag: r.RelatingBuildingElement for r in after.by_type('IfcRelVoidsElement')}
            self.assertEqual(len(hosts), 9)
            self.assertEqual({i: hosts[i].Tag for i in ('W21', 'W34', 'W64', 'W73')},
                             {'W21': 'outside_east', 'W34': 'outside_south', 'W64': 'outside_east', 'W73': 'outside_west'})
            self.same(q.read_brep(hosts['W21'], q.settings()), east)
        context = {'approach_side': 'north', 'approach_basis': 'user_confirmed', 'occupants': 4,
                   'measurement_basis': 'concept'}
        self.assertEqual(self.call(at + '/context', {'revision': 9, 'context': context})['revision'], 10)
        self.assertEqual(self.apply(at, 10, 'Move the entrance to the north side')['revision'], 11)
        frozen = self.snapshot()
        self.pdf_holes(at, 11, {'C401': [], 'C412': [(2195, 840, 3295, 1915), (4815, 1240, 5755, 2250)],
                               'C413': [(6390, 1300, 7450, 2230)], 'C414': [(3195, 1260, 4205, 2300)]})
        native_dxf = self.parse(self.call(at + '/export/dxf?revision=11')).modelspace()
        self.assertEqual(len([e for e in native_dxf.query('LWPOLYLINE')
                              if e.dxf.layer == 'ARCHI_COURT_WINDOW_ABOVE']), 3)
        self.assertCountEqual([round(e.get_measurement()) for e in native_dxf.query('DIMENSION')
                               if e.dxf.layer.endswith('DIM_OPENINGS')], [832]*5 + [940, 1060, 1100, 1010])
        self.assertEqual(self.call(at + '/export/drawing-set?revision=7'), old_pdf)
        self.assertEqual(self.snapshot(), frozen)
