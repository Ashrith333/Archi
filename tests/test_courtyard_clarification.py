"""Independent holdouts: clarify a bounded entrance change without redesign or writes."""
import unittest

import test_courtyard_workflow as base
import test_courtyard_two_windows as pair


class CourtyardClarification(unittest.TestCase):
    request = base.CourtyardWorkflow.request
    setUp = base.CourtyardWorkflow.setUp
    launch = base.CourtyardWorkflow.launch
    stop = staticmethod(base.CourtyardWorkflow.stop)
    call = base.CourtyardWorkflow.call
    reject = base.CourtyardWorkflow.reject
    snapshot = base.CourtyardWorkflow.snapshot
    create = pair.CourtyardTwoWindows.create
    apply = pair.CourtyardTwoWindows.apply

    def two_projects(self):
        self.launch()
        brief = base.CASES[1][1]
        a, b = [self.create(brief) for _ in range(2)]
        at, other = ['/api/projects/' + p['id'] for p in (a, b)]
        win = 'Add window W58 to the north wall, station 5480 mm, width 1240 mm, height 1100 mm, sill 1225 mm'
        self.assertEqual(self.apply(at, 1, win)['revision'], 2)
        context = {'approach_side': 'west', 'approach_basis': 'assumed', 'occupants': 4,
                   'measurement_basis': 'concept'}
        self.assertEqual(self.call(other + '/context', {'revision': 1, 'context': context})['revision'], 2)
        return a, b, at, other

    def clarification(self, at, pid, text, legal):
        response = self.call(at + '/chat/propose', {'revision': 2, 'instruction': text})
        self.assertEqual((response['kind'], response['id'], response['revision'], response['current_side']),
                         ('courtyard_entry_clarification', pid, 2, 'west'))
        self.assertEqual(response['scope']['changes'], 'exterior_entrance_only')
        self.assertFalse(response['committed'])
        for disallowed in ('proposal_token', 'preview', 'operation'):
            self.assertNotIn(disallowed, response)
        self.assertCountEqual([c['side'] for c in response['choices']], legal)
        self.assertTrue(all(c['label'] and c['instruction'] for c in response['choices']))
        return response

    def test_choices_are_legal_have_no_approval_power_and_keep_history(self):
        a, b, at, other = self.two_projects()
        initial = self.snapshot()
        original = self.call(at)
        old_step = self.call(at + '/export/step?revision=2')
        ask = 'Could we relocate the entrance?'
        answer = self.clarification(at, a['id'], ask, ('east', 'south'))
        self.clarification(other, b['id'], 'Put the entrance door on a different side.', ('east', 'south', 'north'))
        self.reject(at + '/chat/apply', {'revision': 2, 'instruction': ask, 'proposal_token': '0' * 64}, 422)
        for bad in ('Swap the west entry room with the dining room',
                    'Move the entrance to the south and exchange the north and west rooms',
                    'Move the entrance east but add a second storey',
                    'Move the kitchen entrance to the north wall',
                    "Don't move the entrance to the east"):
            with self.subTest(bad=bad):
                self.reject(at + '/chat/propose', {'revision': 2, 'instruction': bad}, 422)
        south, = [c for c in answer['choices'] if c['side'] == 'south']
        payload = {'revision': 2, 'instruction': south['instruction']}
        p = self.call(at + '/chat/propose', payload)
        b_offer = self.call(other + '/chat/propose', payload)
        self.assertNotEqual(p['proposal_token'], b_offer['proposal_token'])
        self.assertFalse(p['committed'])
        self.assertEqual((p['operation']['type'], p['operation']['to_side']), ('courtyard_entry_relocate', 'south'))
        self.assertEqual({row['layer'] for row in p['preview']['meshes']}, {'outside_west', 'outside_south'})
        signed = {**payload, 'proposal_token': p['proposal_token']}
        self.reject(other + '/chat/apply', signed, 422)
        self.reject(at + '/chat/apply', {**signed, 'instruction': ask}, 422)
        self.reject(at + '/chat/apply', {**signed, 'instruction': signed['instruction'] + ' and swap rooms'}, 422)
        self.assertEqual(self.snapshot(), initial)
        self.assertEqual(self.call(at + '/export/step'), old_step)
        changed = self.call(at + '/chat/apply', signed)
        self.assertEqual((changed['id'], changed['revision']), (a['id'], 3))
        for key in ('rooms', 'windows', 'court', 'panels', 'walls', 'circulation'):
            self.assertEqual(changed['model'][key], original['model'][key])
        self.assertEqual(changed['model']['input']['room_names'], original['model']['input']['room_names'])
        self.assertEqual(changed['design_context'], original['design_context'])
        self.assertEqual(self.call(at + '/export/step?revision=2'), old_step)
        self.assertEqual(self.call(other)['revision'], 2)
        self.reject(at + '/chat/apply', signed, 409)
        self.reject(at + '/chat/propose', {'revision': 2, 'instruction': ask}, 409)
        self.call(at + '/rules', {'revision': 3, 'exterior_locked': True})
        frozen = self.snapshot()
        self.reject(at + '/chat/propose', {'revision': 4, 'instruction': ask}, 422)
        self.reject(at + '/chat/propose', {'revision': 4, 'instruction': 'Move the entrance to the east side'}, 422)
        self.assertEqual(self.snapshot(), frozen)

    def test_directional_holdouts_are_one_target_and_never_written(self):
        a, _, at, _ = self.two_projects()
        frozen = self.snapshot()
        prompts = (('Could we put the entrance door on the south side?', 'south'),
                   ('Please relocate the external entrance to the east wall.', 'east'),
                   ('I want the front door on the southern side.', 'south'))
        for instruction, expected in prompts:
            with self.subTest(instruction=instruction):
                response = self.call(at + '/chat/propose', {'revision': 2, 'instruction': instruction})
                self.assertEqual((response['id'], response['revision'], response['committed']),
                                 (a['id'], 2, False))
                self.assertEqual(response['operation']['to_side'], expected)
                self.assertTrue(response['proposal_token'])
        self.assertEqual(self.snapshot(), frozen)
