"""Verify one signed edit moves two named courtyard cuts and only their attached frame."""
import unittest

from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.gp import gp_Trsf, gp_Vec

import test_courtyard_workflow as base
import test_courtyard_two_windows as pair
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

MOVE = 'Move both windows on the east wall 175 mm north'
FOLLOW = 'Move them another 70 mm north'
HOST, FRAME = pair.HOST, pair.FRAME
WALL_BOX = (12158, 182, 0, 12340, 7998, 2920)


class CourtyardWindowGroup(unittest.TestCase):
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
    signature = pair.CourtyardTwoWindows.signature

    def preview(self, at, rev, instruction, old, delta):
        body = {'revision': rev, 'instruction': instruction}
        reviewed = self.call(at + '/chat/propose', body)
        self.assertFalse(reviewed['committed'])
        op = reviewed['operation']
        self.assertEqual((op['type'], op['host'], op['delta_mm'], op['origin']),
                         ('courtyard_window_group_move', HOST, delta, 'chat'))
        self.assertEqual(op['members'], [{'opening': mark, 'from_mm': x, 'to_mm': x + delta}
                                         for mark, x in zip(('W21', 'W64'), old)])
        proof = reviewed['preview']
        self.assertEqual((proof['base_revision'], proof['layer_id'], proof['units']), (rev, HOST, 'mm'))
        self.assertEqual({m['layer'] for m in proof['meshes']}, {HOST, FRAME})
        self.assertEqual({m['layer'] for m in proof['changes']}, {HOST, FRAME})
        for field in ('added_mm3', 'removed_mm3'):
            self.assertAlmostEqual(proof['change'][field], delta * 182 * (1075 + 1010), delta=1)
        return {**body, 'proposal_token': reviewed['proposal_token']}, proof

    def native(self, at, rev, shift, prior, initial_frame):
        bodies = read_step(self.call(at + f'/export/step?revision={rev}'), self.folder)
        self.assertEqual(len(bodies), 21)
        wall, = [x for x in bodies if v.close(q.bounds(x), WALL_BOX, .01)]
        expected = q.box(*WALL_BOX)
        cavities = ((2020 + shift, 3120 + shift, 840, 1915),
                    (4640 + shift, 5580 + shift, 1240, 2250), (3674, 4506, 0, 2070))
        for lo, hi, sill, head in cavities:
            expected = q.cut(expected, q.box(12158, lo, sill, 12340, hi, head))
        self.same(wall, expected)
        frame, = read_step(self.call(at + f'/export/step?revision={rev}&layers={FRAME}'), self.folder)
        transform = gp_Trsf()
        transform.SetTranslation(gp_Vec(0, shift, 0))
        self.same(frame, BRepBuilderAPI_Transform(initial_frame, transform, True).Shape())
        for old in prior:
            bounds = q.bounds(old)
            if v.close(bounds, WALL_BOX, .01) or v.close(bounds, q.bounds(initial_frame), .01):
                continue
            later, = [x for x in bodies if v.close(q.bounds(x), bounds, .01)]
            self.same(later, old)
        if q.ifcopenshell is None:
            return None
        file = q.ifcopenshell.file.from_string(self.call(at + f'/export/ifc?revision={rev}').decode('ascii'))
        fill, = file.by_type('IfcRelFillsElement')
        self.assertEqual((fill.RelatingOpeningElement.Tag, fill.RelatedBuildingElement.Tag), ('W64', FRAME))
        self.assertEqual(len(file.by_type('IfcRelVoidsElement')), 7)
        host, = [x for x in file.by_type('IfcWall') if x.Tag == HOST]
        self.same(wall, q.read_brep(host, q.settings()))
        self.same(frame, q.read_brep(fill.RelatedBuildingElement, q.settings()))
        return {e.GlobalId for e in file.by_type('IfcRoot')}

    def test_atomic_edit_restart_and_history(self):
        runner = self.launch()
        p = self.create(base.CASES[0][1])
        at = '/api/projects/' + p['id']
        chat = at + '/chat'
        self.apply(at, 1, pair.OLD)
        self.apply(at, 2, 'Apply timber grid to W64')
        self.apply(at, 3, pair.NEW.replace('567 cm', '511 cm'))
        old = self.call(at)['model']
        old_step = self.call(at + '/export/step?revision=4')
        old_pdf = self.call(at + '/export/drawing-set?revision=4')
        old_dxf = self.signature(self.parse(self.call(at + '/export/dxf?revision=4')))
        prior = read_step(old_step, self.folder)
        frame, = read_step(self.call(at + f'/export/step?revision=4&layers={FRAME}'), self.folder)
        frozen = self.snapshot()
        for instruction in ('Move both windows on the east wall 70 mm south',
                            'Move both windows on the east wall 175 mm east', FOLLOW):
            self.reject(chat + '/propose', {'revision': 4, 'instruction': instruction}, 422)
        offer, preview = self.preview(at, 4, MOVE, (5110, 2570), 175)
        self.reject(chat + '/apply', {**offer, 'proposal_token': '0' * 64}, 422)
        self.assertEqual(self.snapshot(), frozen)
        updated = self.call(chat + '/apply', offer)
        self.assertEqual((updated['id'], updated['revision'], updated['model']), (p['id'], 5, preview['model']))
        self.reject(chat + '/apply', offer, 409)
        self.stop(runner)
        self.launch()
        self.assertEqual(self.call(chat)['context'], {'kind': 'courtyard_window_group', 'wall': 'east',
                                                     'host': HOST, 'axis': 'y', 'openings': ['W21', 'W64'],
                                                     'source_revision': 5})
        continuation, _ = self.preview(at, 5, FOLLOW, (5285, 2745), 70)
        final = self.call(chat + '/apply', continuation)
        self.assertEqual((final['id'], final['revision']), (p['id'], 6))
        for key in ('portals', 'window_assemblies'):
            self.assertEqual(final['model'][key], old[key])
        self.assertEqual({x['id']: x['center_mm'] for x in final['model']['windows']},
                         {'W64': 2815, 'W21': 5355})
        frozen = self.snapshot()
        ids = [self.native(at, rev, shift, prior, frame) for rev, shift in ((4, 0), (5, 175), (6, 245))]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(ids[1], ids[2])
        self.assertEqual(self.call(at + '/export/step?revision=4'), old_step)
        self.assertEqual(self.call(at + '/export/drawing-set?revision=4'), old_pdf)
        self.assertEqual(self.signature(self.parse(self.call(at + '/export/dxf?revision=4'))), old_dxf)
        self.assertEqual(self.snapshot(), frozen)
        self.call(at + '/rules', {'revision': 6, 'exterior_locked': True})
        self.assertIsNone(self.call(chat)['context'])
        frozen = self.snapshot()
        self.reject(chat + '/propose', {'revision': 7, 'instruction': MOVE}, 422)
        self.reject(chat + '/apply', continuation, 409)
        self.assertEqual(self.snapshot(), frozen)
