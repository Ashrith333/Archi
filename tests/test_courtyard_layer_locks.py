"""Versioned locks protect actual changes on the chosen layer and its children."""
import unittest

import test_courtyard_workflow as base
import test_courtyard_two_windows as helpers
import test_ifc as q
from test_dxf import read_step


class CourtyardLayerLocks(unittest.TestCase):
    request = helpers.CourtyardTwoWindows.request
    setUp = helpers.CourtyardTwoWindows.setUp
    launch = helpers.CourtyardTwoWindows.launch
    stop = staticmethod(helpers.CourtyardTwoWindows.stop)
    call = helpers.CourtyardTwoWindows.call
    reject = helpers.CourtyardTwoWindows.reject
    snapshot = helpers.CourtyardTwoWindows.snapshot
    create = helpers.CourtyardTwoWindows.create
    apply = helpers.CourtyardTwoWindows.apply

    def lock(self, at, revision, ident, flag=True, kind='layer'):
        return self.call(at + '/layer-locks', {'revision': revision, 'target': {'kind': kind, 'id': ident},
                                               'locked': flag})

    def refuses(self, at, rev, instruction):
        self.reject(at + '/chat/propose', {'revision': rev, 'instruction': instruction}, 422)

    def targets(self, obj):
        return {(x['kind'], x['id']) for x in obj['policy']['layer_locks']}

    def test_direct_old_or_new_host_denied_but_unrelated_edit_and_roof_pass(self):
        runner = self.launch()
        a, b = [self.create(base.CASES[1][1]) for _ in range(2)]
        at, other = ('/api/projects/' + p['id'] for p in (a, b))
        south = 'Move the entrance to the south side'
        north = 'Move the entrance to the north side'
        body = {'revision': 1, 'instruction': south}
        preview = self.call(at + '/chat/propose', body)
        original = self.call(at + '/export/step?revision=1')
        row = self.lock(at, 1, 'outside_west')
        self.assertEqual((row['id'], row['revision']), (a['id'], 2))
        self.assertEqual(self.targets(row), {('layer', 'outside_west')})
        self.assertEqual(row['model'], a['model'])
        self.assertEqual(self.call(at + '/compare?from_revision=1&to_revision=2')['totals']['added_mm3'], 0)
        frozen = self.snapshot()
        self.reject(at + '/chat/apply', {**body, 'proposal_token': preview['proposal_token']}, 409)
        self.refuses(at, 2, south)
        self.refuses(at, 2, north)
        self.reject(at + '/layer-locks', {'revision': 2, 'target': {'kind': 'layer', 'id': 'outside_west'},
                                          'locked': True}, 422)
        self.reject(at + '/layer-locks', {'revision': 2, 'target': {'kind': 'group', 'id': 'outside_west'},
                                          'locked': False}, 422)
        self.assertEqual(self.snapshot(), frozen)
        self.assertEqual(self.lock(at, 2, 'outside_west', False)['revision'], 3)
        self.assertEqual(self.lock(at, 3, 'outside_north')['revision'], 4)
        frozen = self.snapshot()
        self.refuses(at, 4, north)
        clarify = self.call(at + '/chat/propose', {'revision': 4, 'instruction': 'Could we relocate the entrance?'})
        self.assertNotIn('north', {r['side'] for r in clarify['choices']})
        self.assertEqual(self.snapshot(), frozen)
        self.assertEqual(self.lock(at, 4, 'walk', kind='group')['revision'], 5)
        saved = self.apply(at, 5, south)
        self.assertEqual(saved['revision'], 6)
        self.assertEqual(self.targets(saved), {('layer', 'outside_north'), ('group', 'walk')})
        diff = self.call(at + '/compare?from_revision=5&to_revision=6')
        self.assertEqual({m['layer'] for m in diff['layers'] if m['status'] == 'modified'},
                         {'outside_west', 'outside_south'})
        for field in ('added_mm3', 'removed_mm3'):
            self.assertAlmostEqual(diff['totals'][field], 267575400, delta=1)
        opening = q.box(5232, 0, 0, 6028, 166, 2025)
        closed = q.box(0, 3662, 0, 166, 4458, 2025)
        step = read_step(self.call(at + '/export/step?revision=6&layers=outside_south,outside_west'), self.folder)
        self.assertAlmostEqual(sum(q.common_volume(solid, opening) for solid in step), 0, delta=1)
        self.assertAlmostEqual(sum(q.common_volume(solid, closed) for solid in step), 267575400, delta=1)
        self.assertEqual(self.lock(at, 6, 'enclosure', kind='group')['revision'], 7)
        self.refuses(at, 7, 'Move the entrance to the east side')
        roof = self.apply(at, 7, 'Apply the concept room roof')
        self.assertEqual(roof['revision'], 8)
        self.assertIn(('group', 'enclosure'), self.targets(roof))
        diff = self.call(at + '/compare?from_revision=7&to_revision=8')
        self.assertEqual({m['layer'] for m in diff['layers'] if m['status'] == 'added'},
                         {'roof_north', 'roof_east', 'roof_south', 'roof_west'})
        self.call(other + '/rules', {'revision': 1, 'exterior_locked': True})
        frozen = self.snapshot()
        self.refuses(other, 2, 'Apply the concept room roof')
        self.assertEqual(self.snapshot(), frozen)
        self.stop(runner)
        self.launch()
        self.assertEqual(self.targets(self.call(at)), self.targets(roof))
        self.assertEqual(self.targets(self.call(at + '?revision=2')), {('layer', 'outside_west')})
        self.assertEqual(self.call(at + '/export/step?revision=1'), original)

    def test_host_also_protects_frame_and_six_future_panes(self):
        self.launch()
        p = self.create(base.CASES[0][1])
        at = '/api/projects/' + p['id']
        self.apply(at, 1, 'Add window W73 to the west wall, station 4480 mm, width 1010 mm, height 1040 mm, sill 1260 mm')
        for rev, instruction in ((2, 'Apply timber grid to W73'), (5, 'Glaze W73')):
            locked = self.lock(at, rev, 'outside_west')
            self.assertEqual(self.targets(locked), {('layer', 'outside_west')})
            saved = self.snapshot()
            self.refuses(at, rev + 1, instruction)
            self.assertEqual(self.snapshot(), saved)
            self.lock(at, rev + 1, 'outside_west', False)
            self.assertEqual(self.apply(at, rev + 2, instruction)['revision'], rev + 3)
        locked = self.lock(at, 8, 'outside_west')
        children = {f'glazing_w73_p{a}{b}' for a in (1, 2) for b in (1, 2, 3)} | {'assembly_w73'}
        protection = {layer['id']: layer['protection'] for layer in locked['layers']}
        self.assertTrue(protection['outside_west']['direct'])
        for key in children:
            self.assertFalse(protection[key]['direct'])
            self.assertIn(('layer', 'outside_west'), {(p['kind'], p['id']) for p in protection[key]['inherited']})
        self.assertEqual(self.call(at + '?revision=8')['policy']['layer_locks'], [])
        self.assertEqual(self.targets(self.call(at)), {('layer', 'outside_west')})
