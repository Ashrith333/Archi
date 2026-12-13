"""A pinned portable snapshot can become a separate reviewed project, not overwrite one."""
import json
import unittest
from urllib.request import urlopen

import test_courtyard_glazing as glass
import test_courtyard_interior_screen as screen
import test_courtyard_layer_locks as locks
import test_courtyard_two_windows as pair
import test_short_courtyard_http as short
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

PREVIEW = '/api/snapshot/preview'
CREATE = '/api/projects/from-snapshot'
ADD = screen.ADD.replace('7250 mm', '7660 mm')


class CourtyardPortable(unittest.TestCase):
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

    def raw(self, path):
        with urlopen(self.origin + path, timeout=40) as stream:
            return stream.read(), stream.headers

    def native(self, a, b):
        left, right = [read_step(raw, self.folder) for raw in (a, b)]
        self.assertEqual((len(left), len(right)), (31, 31))
        for shape in left:
            match, = [x for x in right if v.close(q.bounds(x), q.bounds(shape), .01)]
            self.same(shape, match)

    def test_transfer_selected_revision_preserves_geometry_rules_and_original(self):
        self.launch()
        source_origin, source_dir = self.origin, self.store
        p = self.create(short.EXPLICIT)
        at = '/api/projects/' + p['id']
        for rev, text in enumerate((glass.W73, 'Apply timber grid to W73', 'Glaze W73',
                                    'Apply the concept room roof'), 1):
            self.assertEqual(self.apply(at, rev, text)['revision'], rev + 1)
        context = {'approach_side': 'north', 'approach_basis': 'user_confirmed', 'occupants': 7,
                   'measurement_basis': 'user_reference'}
        self.assertEqual(self.call(at + '/context', {'revision': 5, 'context': context})['revision'], 6)
        self.assertEqual(self.call(at + '/rules', {'revision': 6, 'exterior_locked': True})['revision'], 7)
        selected = self.lock(at, 7, 'walk', kind='group')
        self.assertEqual(selected['revision'], 8)
        export = at + '/export/archi-snapshot?revision=8'
        raw, headers = self.raw(export)
        self.assertEqual(headers['Content-Disposition'], 'attachment; filename="archi-courtyard-r8.archi.json"')
        self.assertLessEqual(len(raw), 48*1024)
        doc = json.loads(raw)
        self.assertEqual(set(doc), {'format', 'version', 'model', 'policy', 'design_context',
                                    'provenance', 'reserved_window_marks'})
        self.assertEqual((doc['format'], doc['version']), ('archi-courtyard-snapshot', 1))
        self.assertEqual(doc['provenance'], {'basis': 'transferred_unverified', 'declared_plot_bound_mm': [16200, 13250]})
        self.assertIn('W73', doc['reserved_window_marks'])
        self.assertEqual(doc['model'], selected['model'])
        self.assertEqual(doc['policy'], selected['policy'])
        self.assertEqual(doc['design_context'], context)
        for private in (p['id'], short.EXPLICIT, str(source_dir), 'review_token', 'source_revision'):
            self.assertNotIn(private, raw.decode())
        self.assertEqual(self.apply(at, 8, ADD)['revision'], 9)
        self.assertIn('interior_screen', json.loads(self.raw(at + '/export/archi-snapshot')[0])['model'])
        self.assertNotIn('interior_screen', doc['model'])
        original = self.call(at + '/export/step?revision=8')
        old_pdf = self.call(at + '/export/drawing-set?revision=8')
        source_files = self.snapshot()
        serial = raw.decode('utf-8')
        token_a = self.call(PREVIEW, {'snapshot': serial})['review_token']
        self.assertEqual(self.snapshot(), source_files)
        self.store = self.folder / 'destination'
        self.store.mkdir(mode=0o700)
        self.launch()
        dest_origin, dest_dir = self.origin, self.store
        self.assertNotEqual(source_origin, dest_origin)
        frozen = self.snapshot()
        self.assertEqual(self.call('/api/projects')['projects'], [])
        self.reject(at, None, 404)
        self.reject(CREATE, {'snapshot': serial, 'review_token': token_a}, 422)
        self.reject(CREATE, {'snapshot': serial}, 422)
        malformed = [
            {**doc, 'relative_path': '../unowned.json'},
            {**doc, 'policy': {**doc['policy'], 'permit_everything': True}},
            {**doc, 'policy': {**doc['policy'], 'layer_locks': [{'kind': 'layer', 'id': 'not_a_layer'}]}},
            {**doc, 'provenance': {**doc['provenance'], 'survey_verified': True}},
            {**doc, 'provenance': {**doc['provenance'], 'declared_plot_bound_mm': [12000, 8000]}},
            {**doc, 'reserved_window_marks': ['W73', 'W73']},
            '{"version":1,' + json.dumps(doc)[1:],
            serial.replace('"basis":"transferred_unverified"', '"basis":"transferred_unverified","basis":"transferred_unverified"')
                  if '"basis":"transferred_unverified"' in serial else
            json.dumps(doc).replace('"basis": "transferred_unverified"', '"basis": "transferred_unverified", "basis": "transferred_unverified"'),
            json.dumps({**doc,'model':{**doc['model'],'input':{**doc['model']['input'],
                       'dimensions_mm':{**doc['model']['input']['dimensions_mm'],'wall':float('nan')}}}}),
            serial + ' '*49153,
        ]
        for item in malformed:
            self.reject(PREVIEW, {'snapshot': item if isinstance(item, str) else json.dumps(item)}, 422)
        review = self.call(PREVIEW, {'snapshot': serial})
        self.assertEqual((review['kind'], review['committed']), ('courtyard_snapshot_review', False))
        for key in ('model', 'policy', 'design_context', 'provenance'):
            self.assertEqual(review[key], doc[key])
        self.assertNotEqual(review['review_token'], token_a)
        tampered = {**doc, 'design_context': {**context, 'occupants': 8}}
        self.reject(CREATE, {'snapshot': json.dumps(tampered), 'review_token': review['review_token']}, 422)
        self.assertEqual(self.snapshot(), frozen)
        accepted = self.call(CREATE, {'snapshot': serial, 'review_token': review['review_token']})
        dst = '/api/projects/' + accepted['id']
        self.assertNotEqual(accepted['id'], p['id'])
        self.assertEqual((accepted['revision'], accepted['model']), (1, doc['model']))
        self.assertEqual(accepted['policy'], doc['policy'])
        self.assertEqual(accepted['design_context'], context)
        self.assertEqual(accepted['snapshot_provenance'], doc['provenance'])
        self.assertEqual(len(self.call(dst + '/history')['revisions']), 1)
        self.native(original, self.call(dst + '/export/step?revision=1'))
        self.assertEqual(self.apply(dst, 1, ADD)['revision'], 2)
        self.assertTrue(self.call(dst)['policy']['exterior_locked'])
        screen_solid, = read_step(self.call(dst + '/export/step?layers=partition_p01'), self.folder)
        truth = q.cut(q.box(1800, 7605, 0, 4350, 7715, 2470), q.box(2635, 7605, 0, 3485, 7715, 2040))
        self.same(screen_solid, truth)
        self.origin, self.store = source_origin, source_dir
        self.assertEqual(self.raw(export)[0], raw)
        self.assertEqual(self.call(at + '/export/step?revision=8'), original)
        self.assertEqual(self.call(at + '/export/drawing-set?revision=8'), old_pdf)
        self.assertEqual(self.call(at)['revision'], 9)
        self.assertEqual(self.snapshot(), source_files)
        self.origin, self.store = dest_origin, dest_dir
