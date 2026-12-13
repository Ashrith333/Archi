"""An in-room screen and unfilled passage do not change the protected enclosure."""
import unittest

import fitz
import test_courtyard_workflow as base
import test_courtyard_glazing as glass
import test_courtyard_two_windows as pair
import test_courtyard_layer_locks as locks
import test_courtyard_rhino as rhino
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

ADD = ('Add an interior screen in the north room, axis x, from 1800 mm to 4350 mm, centerline 7250 mm, '
       'thickness 110 mm, height 2470 mm, with passage at 3060 mm, width 850 mm, height 2040 mm')
MOVE = 'Move passage D01 to station 3305 mm'
LAYER = 'partition_p01'
WALL = (1800, 7195, 0, 4350, 7305, 2470)


class CourtyardInteriorScreen(unittest.TestCase):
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
    lock = locks.CourtyardLayerLocks.lock
    parse = pair.CourtyardTwoWindows.parse
    reconstruct = rhino.CourtyardRhino.reconstruct
    rhino_download = rhino.CourtyardRhino.download

    def exact(self, at, rev, station, baseline):
        start, end = station - 425, station + 425
        opening = q.box(start, 7195, 0, end, 7305, 2040)
        truth = q.cut(q.box(*WALL), opening)
        screen, = read_step(self.call(at + f'/export/step?revision={rev}&layers={LAYER}'), self.folder)
        self.same(truth, screen)
        self.assertAlmostEqual(q.volume(screen), 502095000, delta=1)
        now = read_step(self.call(at + f'/export/step?revision={rev}'), self.folder)
        self.assertEqual((len(baseline), len(now)), (31, 32))
        for old in baseline:
            same, = [x for x in now if v.close(q.bounds(x), q.bounds(old), .01)]
            self.same(same, old)
            self.assertAlmostEqual(q.common_volume(screen, same), 0, delta=1)
        for x, area in ((station, 47300), (2000, 271700)):
            cut = self.call(at + f'/section?axis=x&coordinate_mm={x}&revision={rev}')
            self.assertAlmostEqual(cut['layer_area_mm2'][LAYER], area, delta=.001)
        doc = self.parse(self.call(at + f'/export/dxf?revision={rev}'))
        parts = [e for e in doc.modelspace().query('LWPOLYLINE') if e.dxf.layer == 'ARCHI_COURT_CUT_PARTITION_P01']
        self.assertTrue(all(e.closed for e in parts))
        self.assertCountEqual([v.bounds(list(e.get_points('xy'))) for e in parts],
                              [(1800, 7195, start, 7305), (end, 7195, 4350, 7305)])
        dim, = [e for e in doc.modelspace().query('DIMENSION') if e.dxf.layer == 'ARCHI_COURT_DIM_INTERIOR']
        self.assertAlmostEqual(dim.get_measurement(), 850)
        with fitz.open(stream=self.call(at + f'/export/drawing-set?revision={rev}'), filetype='pdf') as pdf:
            self.assertIn('D01 unfilled passage', pdf[0].get_text())
            for i in range(len(pdf)):
                expected = 2 if i == 0 else 0  # fixed sections miss this independent screen
                self.assertEqual(sum(bool(p['fill']) and v.close(p['fill'], (.65,.49,.37), .006)
                                     for p in pdf[i].get_drawings()), expected)
        if rhino.rh is not None:
            self.same(screen, self.rhino_download(at, rev, {LAYER})[LAYER])
        if q.ifcopenshell is not None:
            file = q.ifcopenshell.file.from_string(self.call(at + f'/export/ifc?revision={rev}').decode('ascii'))
            wall, = [w for w in file.by_type('IfcWall') if w.Tag == LAYER]
            edge, = [r for r in file.by_type('IfcRelVoidsElement') if r.RelatedOpeningElement.Tag == 'D01']
            self.assertEqual(edge.RelatingBuildingElement.id(), wall.id())
            self.assertFalse(edge.RelatedOpeningElement.HasFillings)
            self.assertFalse(file.by_type('IfcDoor'))
            self.same(q.read_brep(wall, q.settings()), screen)
            self.same(q.read_brep(edge.RelatedOpeningElement, q.settings()), opening)

    def test_edit_interior_under_external_lock_and_honor_direct_lock(self):
        self.launch()
        p = self.create(base.CASES[0][1])
        at = '/api/projects/' + p['id']
        chat = at + '/chat'
        commands = (glass.W73, 'Apply timber grid to W73', 'Glaze W73', 'Apply the concept room roof')
        for rev, text in enumerate(commands, 1):
            self.assertEqual(self.apply(at, rev, text)['revision'], rev + 1)
        locked = self.call(at + '/rules', {'revision': 5, 'exterior_locked': True})
        original = self.call(at + '/export/step?revision=6')
        old_pdf = self.call(at + '/export/drawing-set?revision=6')
        stable = self.snapshot()
        near = ADD.replace('from 1800 mm to 4350 mm', 'from 5700 mm to 7600 mm').replace('at 3060 mm', 'at 6400 mm')
        for text in (near, ADD.replace('7250 mm','7100 mm'), ADD.replace('2470 mm','3200 mm'),
                     ADD.replace('width 850 mm','width 3200 mm')):
            self.reject(chat + '/propose', {'revision': 6, 'instruction': text}, 422)
        request = {'revision': 6, 'instruction': ADD}
        proposed = self.call(chat + '/propose', request)
        self.assertFalse(proposed['committed'])
        self.assertEqual((proposed['operation']['type'], proposed['preview']['layer_id']),
                         ('courtyard_interior_screen_add', LAYER))
        self.assertAlmostEqual(proposed['preview']['change']['added_mm3'], 502095000, delta=1)
        self.assertEqual({m['layer'] for m in proposed['preview']['meshes']}, {LAYER})
        signed = {**request, 'proposal_token': proposed['proposal_token']}
        self.reject(chat + '/apply', {**signed, 'instruction': ADD + ' '}, 422)
        self.assertEqual(self.snapshot(), stable)
        saved = self.call(chat + '/apply', signed)
        self.assertEqual((saved['id'], saved['revision']), (p['id'], 7))
        self.assertTrue(saved['policy']['exterior_locked'])
        self.assertEqual({k: v for k, v in saved['model'].items() if k != 'interior_screen'}, locked['model'])
        self.reject(chat + '/apply', signed, 409)
        move = {'revision': 7, 'instruction': MOVE}
        offer = self.call(chat + '/propose', move)
        self.assertEqual(offer['operation']['type'], 'courtyard_interior_passage_move')
        for key in ('added_mm3', 'removed_mm3'):
            self.assertAlmostEqual(offer['preview']['change'][key], 54978000, delta=1)
        self.lock(at, 7, LAYER)
        stable = self.snapshot()
        self.reject(chat + '/propose', {**move, 'revision': 8}, 422)
        self.reject(chat + '/apply', {**move, 'proposal_token': offer['proposal_token']}, 409)
        self.assertEqual(self.snapshot(), stable)
        self.lock(at, 8, LAYER, False)
        final = self.apply(at, 9, MOVE)
        self.assertEqual(final['revision'], 10)
        self.assertTrue(final['policy']['exterior_locked'])
        self.assertEqual(final['model']['interior_screen']['passage']['station_mm'], 3305)
        stable = self.snapshot()
        previous = read_step(original, self.folder)
        self.exact(at, 7, 3060, previous)
        self.exact(at, 10, 3305, previous)
        self.assertEqual(self.call(at + '/export/step?revision=6'), original)
        self.assertEqual(self.call(at + '/export/drawing-set?revision=6'), old_pdf)
        self.assertEqual(self.snapshot(), stable)
