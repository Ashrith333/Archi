"""A signed named width tweak changes only its wall and owning native assembly."""
import unittest

import test_courtyard_glazing as glass
import test_courtyard_layer_locks as locks
import test_courtyard_workflow as base
import test_courtyard_dxf as dx
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

COMMAND = 'Set the width of window W73 to 1.214 m'
HOST, FRAME, SCOPE = 'outside_west', 'assembly_w73', 'glazing_w73'
PANES = {f'{SCOPE}_p{r}{c}': (72, y, z, 78, y + 324, z + 416)
         for r, z in enumerate((1342, 1802), 1) for c, y in enumerate((3955, 4318, 4681), 1)}


class CourtyardWindowWidth(unittest.TestCase):
    request = glass.CourtyardGlazing.request
    setUp = glass.CourtyardGlazing.setUp
    launch = glass.CourtyardGlazing.launch
    stop = staticmethod(glass.CourtyardGlazing.stop)
    call = glass.CourtyardGlazing.call
    reject = glass.CourtyardGlazing.reject
    snapshot = glass.CourtyardGlazing.snapshot
    create = glass.CourtyardGlazing.create
    apply = glass.CourtyardGlazing.apply
    same = glass.CourtyardGlazing.same
    lock = locks.CourtyardLayerLocks.lock
    parse = dx.CourtyardDxf.parse
    signature = dx.CourtyardDxf.signature

    def native(self, at, old_bytes):
        previous = read_step(old_bytes, self.folder)
        latest = read_step(self.call(at + '/export/step?revision=11'), self.folder)
        self.assertEqual((len(previous), len(latest)), (31, 31))
        box = (0, 182, 0, 182, 7998, 2920)
        wall, = [x for x in latest if v.close(q.bounds(x), box, .01)]
        earlier, = [x for x in previous if v.close(q.bounds(x), box, .01)]
        expected = q.box(*box)
        for y, Y, z, Z in ((1950, 2650, 1250, 2150), (3873, 5087, 1260, 2300)):
            expected = q.cut(expected, q.box(0, y, z, 182, Y, Z))
        self.same(wall, expected)
        self.assertAlmostEqual(q.volume(earlier)-q.volume(wall), 38613120, delta=1)
        frame, = read_step(self.call(at + f'/export/step?revision=11&layers={FRAME}'), self.folder)
        old_frame, = read_step(self.call(at + f'/export/step?revision=6&layers={FRAME}'), self.folder)
        self.assertAlmostEqual(q.volume(frame), 20846400, delta=1)
        self.assertAlmostEqual(q.volume(old_frame), 18888000, delta=1)
        glass_solid = read_step(self.call(at + f'/export/step?revision=11&layers={SCOPE}'), self.folder)
        self.assertEqual(len(glass_solid), 6)
        for bounds in PANES.values():
            pane, = [x for x in glass_solid if v.close(q.bounds(x), bounds, .01)]
            self.same(pane, q.box(*bounds))
            self.assertAlmostEqual(q.volume(pane), 808704, delta=1)
            self.assertAlmostEqual(q.common_volume(pane, frame), 0, delta=1)
        excluded = [box, q.bounds(old_frame), *glass.SPECS.values()]
        for original in previous:
            bounds = q.bounds(original)
            if any(v.close(bounds, key, .01) for key in excluded):
                continue
            other, = [x for x in latest if v.close(q.bounds(x), bounds, .01)]
            self.same(original, other)
        if q.ifcopenshell is not None:
            original, latest = [q.ifcopenshell.file.from_string(self.call(at + f'/export/ifc?revision={i}').decode('ascii'))
                                for i in (6, 11)]
            self.assertEqual({e.GlobalId for e in original.by_type('IfcRoot')}, {e.GlobalId for e in latest.by_type('IfcRoot')})
            for plate in latest.by_type('IfcPlate'):
                self.same(q.read_brep(plate, q.settings()), q.box(*PANES[plate.Tag]))
        native_dxf = self.parse(self.call(at + '/export/dxf?revision=11'))
        self.assertCountEqual([round(e.get_measurement()) for e in native_dxf.modelspace().query('DIMENSION')
                               if e.dxf.layer.endswith('DIM_OPENINGS')], [832] * 5 + [700, 1214])

    def test_width_only_after_signed_approval(self):
        self.launch()
        p = self.create(base.CASES[0][1])
        at = '/api/projects/' + p['id']
        chat = at + '/chat'
        instructions = (glass.W73, glass.W44, 'Apply timber grid to W73', 'Glaze W73', 'Apply the concept room roof')
        for rev, text in enumerate(instructions, 1):
            self.assertEqual(self.apply(at, rev, text)['revision'], rev + 1)
        old = self.call(at)['model']
        old_step = self.call(at + '/export/step')
        old_pdf = self.call(at + '/export/drawing-set')
        old_dxf = self.signature(self.parse(self.call(at + '/export/dxf')))
        first = {'revision': 6, 'instruction': COMMAND}
        offer = self.call(chat + '/propose', first)
        self.lock(at, 6, 'glazing_w73_p11')
        before = self.snapshot()
        self.reject(chat + '/apply', {**first, 'proposal_token': offer['proposal_token']}, 409)
        self.reject(chat + '/propose', {**first, 'revision': 7}, 422)
        self.assertEqual(self.snapshot(), before)
        self.lock(at, 7, 'glazing_w73_p11', False)
        self.lock(at, 8, 'enclosure', kind='group')
        before = self.snapshot()
        self.reject(chat + '/propose', {**first, 'revision': 9}, 422)
        self.assertEqual(self.snapshot(), before)
        self.lock(at, 9, 'enclosure', False, kind='group')
        before = self.snapshot()
        for text in ('Make W73 3520 mm wide', 'Make W73 8000 mm wide', 'Make W73 101 cm wide',
                     'Make W73 1214 wide', 'Do not make W73 1214 mm wide'):
            self.reject(chat + '/propose', {'revision': 10, 'instruction': text}, 422)
        payload = {'revision': 10, 'instruction': COMMAND}
        offer = self.call(chat + '/propose', payload)
        self.assertFalse(offer['committed'])
        self.assertEqual(offer['operation'], {'type': 'courtyard_window_width', 'opening': 'W73', 'host': HOST,
                                             'from_width_mm': 1010, 'to_width_mm': 1214, 'origin': 'chat'})
        preview = offer['preview']
        self.assertEqual({m['layer'] for m in preview['meshes']}, {HOST, FRAME, *PANES})
        change = preview['change']
        self.assertEqual([change[k] for k in ('center_mm', 'sill_mm', 'head_mm')], [4480, 1260, 2300])
        self.assertEqual((change['from_station_mm'], change['to_station_mm']), ([3975, 4985], [3873, 5087]))
        self.assertAlmostEqual(change['removed_mm3'], 38613120, delta=1)
        self.assertEqual(change['added_mm3'], 0)
        signed = {**payload, 'proposal_token': offer['proposal_token']}
        self.reject(chat + '/apply', {**signed, 'instruction': COMMAND + ' '}, 422)
        self.assertEqual(self.snapshot(), before)
        saved = self.call(chat + '/apply', signed)
        self.assertEqual((saved['id'], saved['revision'], saved['model']), (p['id'], 11, preview['model']))
        self.assertEqual({k: x for k, x in saved['model'].items() if k != 'windows'},
                         {k: x for k, x in old.items() if k != 'windows'})
        old_w, new_w = ({row['id']: row for row in model['windows']} for model in (old, saved['model']))
        self.assertEqual(new_w['W44'], old_w['W44'])
        self.assertEqual(new_w['W73'], {**old_w['W73'], 'width_mm': 1214})
        self.reject(chat + '/apply', signed, 409)
        frozen = self.snapshot()
        self.native(at, old_step)
        self.assertEqual(self.call(at + '/export/step?revision=6'), old_step)
        self.assertEqual(self.call(at + '/export/drawing-set?revision=6'), old_pdf)
        self.assertEqual(self.signature(self.parse(self.call(at + '/export/dxf?revision=6'))), old_dxf)
        self.assertEqual(self.snapshot(), frozen)
