"""Signed restore-as-new keeps current context and protections, plus earlier material."""
import unittest

import test_courtyard_workflow as base
import test_courtyard_glazing as glass
import test_courtyard_two_windows as pair
import test_courtyard_layer_locks as locks
import test_courtyard_interior_screen as screen
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step


class CourtyardRestore(unittest.TestCase):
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

    def preview(self, at, pid, rev, source, expected):
        payload = {'revision': rev, 'restore_from': source}
        offered = self.call(at + '/restore/propose', payload)
        self.assertEqual((offered['kind'], offered['id'], offered['revision'], offered['restore_from'], offered['committed']),
                         ('courtyard_restore', pid, rev, source, False))
        row, = offered['changed_layers']
        self.assertEqual((row['layer'], row['status']), ('partition_p01', expected))
        return {**payload, 'proposal_token': offered['proposal_token']}, row

    def occupied_match(self, current, earlier):
        new, old = [read_step(raw, self.folder) for raw in (current, earlier)]
        self.assertEqual(len(new), len(old))
        for solid in new:
            match, = [x for x in old if v.close(q.bounds(x), q.bounds(solid), .01)]
            self.same(solid, match)

    def test_signed_restore_keeps_original_layers_current_policies_and_design_context(self):
        runner = self.launch()
        pid = self.create(base.CASES[0][1])['id']
        at = '/api/projects/' + pid
        instructions = (glass.W73, 'Apply timber grid to W73', 'Glaze W73', 'Apply the concept room roof',
                        screen.ADD, screen.MOVE)
        for rev, text in enumerate(instructions, 1):
            self.assertEqual(self.apply(at, rev, text)['revision'], rev + 1)
        step = {r: self.call(at + f'/export/step?revision={r}') for r in (5, 6, 7)}
        pdf = {r: self.call(at + f'/export/drawing-set?revision={r}') for r in (5, 6, 7)}
        models = {r: self.call(at + f'?revision={r}')['model'] for r in (5, 6, 7)}
        design = {'approach_side': 'north', 'approach_basis': 'user_confirmed', 'occupants': 7,
                  'measurement_basis': 'user_reference'}
        self.assertEqual(self.call(at + '/context', {'revision': 7, 'context': design})['revision'], 8)
        self.assertEqual(self.call(at + '/rules', {'revision': 8, 'exterior_locked': True})['revision'], 9)
        self.assertEqual(self.lock(at, 9, 'walk', kind='group')['revision'], 10)
        pending, _ = self.preview(at, pid, 10, 6, 'modified')
        self.assertEqual(self.lock(at, 10, 'partition_p01')['revision'], 11)
        frozen = self.snapshot()
        self.reject(at + '/restore/apply', pending, 409)
        for r in (1, 5, 6, 11):
            self.reject(at + '/restore/propose', {'revision': 11, 'restore_from': r}, 422)
        self.reject(at + '/restore/propose', {'revision': 11, 'restore_from': 99}, 404)
        self.assertEqual(self.snapshot(), frozen)
        released = self.lock(at, 11, 'partition_p01', False)
        self.assertEqual(released['revision'], 12)
        policy = released['policy']
        self.assertTrue(policy['exterior_locked'])
        self.assertEqual(policy['layer_locks'], [{'kind': 'group', 'id': 'walk'}])
        frozen = self.snapshot()
        confirmed, change = self.preview(at, pid, 12, 6, 'modified')
        for name in ('removed_mm3', 'added_mm3'):
            self.assertAlmostEqual(change[name], 54978000, delta=1)
        self.reject(at + '/restore/apply', {**confirmed, 'restore_from': 5}, 422)
        self.assertEqual(self.snapshot(), frozen)
        restored = self.call(at + '/restore/apply', confirmed)
        self.assertEqual((restored['id'], restored['revision'], restored['model']), (pid, 13, models[6]))
        self.assertEqual(restored['policy'], policy)
        self.assertEqual(restored['design_context'], design)
        self.reject(at + '/restore/apply', confirmed, 409)
        self.occupied_match(self.call(at + '/export/step?revision=13'), step[6])
        if q.ifcopenshell is not None and 'ifc' in restored['export_formats']:
            def native(rev):
                f = q.ifcopenshell.file.from_string(self.call(at + f'/export/ifc?revision={rev}').decode('ascii'))
                rel, = [x for x in f.by_type('IfcRelVoidsElement') if x.RelatedOpeningElement.Tag == 'D01']
                return (rel.GlobalId, rel.RelatingBuildingElement.GlobalId, rel.RelatedOpeningElement.GlobalId,
                        q.bounds(q.read_brep(rel.RelatedOpeningElement, q.settings())))
            self.assertEqual(native(13), native(6))
        remove, change = self.preview(at, pid, 13, 5, 'removed')
        self.assertAlmostEqual(change['removed_mm3'], 502095000, delta=1)
        final = self.call(at + '/restore/apply', remove)
        self.assertEqual((final['id'], final['revision'], final['model']), (pid, 14, models[5]))
        self.assertEqual(final['policy'], policy)
        self.assertEqual(final['design_context'], design)
        self.occupied_match(self.call(at + '/export/step?revision=14'), step[5])
        self.stop(runner)
        self.launch()
        self.assertEqual(self.call(at)['policy'], policy)
        self.assertEqual(self.call(at)['design_context'], design)
        history = self.call(at + '/history')['revisions']
        self.assertEqual([(x['operation'], x['restored_from']) for x in history[:2]],
                         [('courtyard_restore', 5), ('courtyard_restore', 6)])
        frozen = self.snapshot()
        self.reject(at + '/restore/propose', {'revision': 14, 'restore_from': 5}, 422)
        self.reject(at + '/chat/propose', {'revision': 14, 'instruction': 'Move the entrance to the north side'}, 422)
        for r in step:
            self.assertEqual(self.call(at + f'/export/step?revision={r}'), step[r])
            self.assertEqual(self.call(at + f'/export/drawing-set?revision={r}'), pdf[r])
        self.assertEqual(self.snapshot(), frozen)

    def test_signed_restore_is_bound_to_the_project_even_at_same_revision(self):
        self.launch()
        a, b = [self.create(base.CASES[0][1]) for _ in range(2)]
        at, other = ['/api/projects/'+p['id'] for p in (a,b)]
        for path in (at, other):
            self.assertEqual(self.apply(path, 1, screen.ADD)['revision'], 2)
        frozen = self.snapshot()
        token, _ = self.preview(at, a['id'], 2, 1, 'removed')
        twin, _ = self.preview(other, b['id'], 2, 1, 'removed')
        self.assertNotEqual(token['proposal_token'], twin['proposal_token'])
        self.reject(other + '/restore/apply', token, 422)
        self.reject(at + '/restore/apply', {'revision': 2, 'restore_from': 1}, 422)
        self.assertEqual(self.snapshot(), frozen)
        self.assertEqual(self.call(at + '/restore/apply', token)['revision'], 3)
        self.assertEqual(self.call(other)['revision'], 2)
