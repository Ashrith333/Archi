"""Timber framing is actual CAD material, not a decorative change to the host wall."""
import unittest

import test_ifc as geom
import test_partitions as part_tests
import test_project_chat as chat_tests
from test_dxf import read_step

BRIEF = (
    'Rectangular shell 8.24 m by 5.55 m; walls 209 mm thick and 3.08 m high; slab 174 mm thick; '
    'Door D26 on south wall, center 2.14 m, width 910 mm, height 2110 mm, sill 0 mm; '
    'Window W37 on north wall, center 2.27 m, width 1260 mm, height 1180 mm, sill 845 mm; '
    'Window W48 on north wall, center 4.14 m, width 1094 mm, height 1112 mm, sill 900 mm; '
    'Window W59 on east wall, center 3.09 m, width 1120 mm, height 1045 mm, sill 901 mm'
)


class TimberGridWindows(unittest.TestCase):
    request = chat_tests.ProjectChatWorkflow.request
    setUp = chat_tests.ProjectChatWorkflow.setUp
    launch = chat_tests.ProjectChatWorkflow.launch
    stop = staticmethod(chat_tests.ProjectChatWorkflow.stop)
    call = chat_tests.ProjectChatWorkflow.call
    reject = chat_tests.ProjectChatWorkflow.reject
    snapshot = chat_tests.ProjectChatWorkflow.snapshot
    glb_vertices = part_tests.PartitionQA.glb_vertices

    def same_solid(self, a, b):
        shared = geom.common_volume(a, b)
        self.assertAlmostEqual(geom.volume(a), shared, delta=1)
        self.assertAlmostEqual(geom.volume(b), shared, delta=1)

    def by_bounds(self, shapes, expected):
        result, = [s for s in shapes if all(abs(a-b)<.01 for a,b in zip(geom.bounds(s), expected))]
        return result

    def analytic_frame(self, at, revision, shift):
        raw = self.call(at+f'/export/step?revision={revision}&layers=assembly_w37')
        frame, = read_step(raw, self.folder)
        self.assertTrue(geom.BRepCheck_Analyzer(frame, True).IsValid())
        expected = (1660+shift, 5445, 865, 2880+shift, 5505, 2005)
        for a,b in zip(geom.bounds(frame), expected):
            self.assertAlmostEqual(a, b, delta=.01)
        # Analytical geometry: a reveal prism with six completely open panes.
        expected_frame = geom.box(*expected)
        pane_w = 1030/3
        boundaries = []
        for z in (925, 1455):
            for i in range(3):
                x = 1720+shift+i*(pane_w+35)
                pane = geom.box(x,5445,z,x+pane_w,5505,z+490)
                expected_frame = geom.cut(expected_frame, pane)
                self.assertAlmostEqual(geom.common_volume(frame, pane), 0, delta=1)
                boundaries.extend(((x,z), (x+pane_w,z+490)))
        self.same_solid(frame, expected_frame)
        self.assertAlmostEqual(geom.volume(frame), (1220*1140-6*pane_w*490)*60, delta=1)
        glb = self.glb_vertices(self.call(at+f'/export/glb?revision={revision}'))
        self.assertIn('assembly_w37', glb)
        vertices = glb['assembly_w37']
        bounds = [func(v[i] for v in vertices) for func in (min,max) for i in range(3)]
        for a,b in zip(bounds, expected):
            self.assertAlmostEqual(a,b,delta=.01)
        for x,z in boundaries:
            self.assertTrue(any(abs(u-x)<.01 and abs(v-z)<.01 for u,_,v in vertices))
        return frame

    def test_reviewed_frame_true_solid_and_carried_by_its_real_host(self):
        self.launch()
        project = self.call('/api/projects/from-brief', {'brief':BRIEF})
        pid = project['id']
        at = '/api/projects/'+pid
        chat = at+'/chat'
        initial = self.snapshot()
        initial_step = self.call(at+'/export/step')
        initial_openings = project['model']['openings']
        self.reject(chat+'/propose', {'revision':1, 'instruction':'Make the windows traditional'}, 422)
        self.reject(chat+'/propose', {'revision':1, 'instruction':'Apply timber grid to D26'}, 422)
        req = {'revision':1, 'instruction':'Apply timber grid to W37'}
        proposal = self.call(chat+'/propose', req)
        op = proposal['operation']
        self.assertEqual((op['type'], op['profile'], op['wall'], op['openings']),
                         ('window_assembly_apply', 'timber-grid-3x2-v1', 'north', ['W37']))
        self.assertFalse(proposal['committed'])
        self.assertIn('assembly_w37',[m['layer'] for m in proposal['preview']['meshes']])
        self.assertEqual(self.call(at+'/export/step'), initial_step)
        self.assertEqual(self.call(at+'/history')['current_revision'], 1)
        self.assertEqual(self.snapshot(), initial)
        token = {**req, 'proposal_token':proposal['proposal_token']}
        approved = self.call(chat+'/apply', token)
        self.assertEqual((approved['id'], approved['revision']), (pid, 2))
        self.assertEqual(approved['model']['openings'], initial_openings)
        self.reject(chat+'/apply', token, 409)
        self.reject(chat+'/propose', {'revision':2, 'instruction':'Apply timber grid to W37'}, 422)
        self.reject(chat+'/propose', {'revision':2, 'instruction':'Move it another 50 mm east'}, 422)
        old = read_step(initial_step, self.folder)
        added = read_step(self.call(at+'/export/step'), self.folder)
        self.assertEqual((len(old),len(added)), (5,6))
        frame = self.analytic_frame(at,2,0)
        for exterior in old:
            paired = self.by_bounds(added,geom.bounds(exterior))
            self.same_solid(exterior,paired)
            self.assertAlmostEqual(geom.common_volume(frame,paired),0,delta=1)
        self.assertEqual(next(m for m in self.call(at+'/export/mesh') if m['layer']=='assembly_w37'),
                         next(m for m in proposal['preview']['meshes'] if m['layer']=='assembly_w37'))
        frozen = self.snapshot()
        for fmt in ('pdf','3dm','dxf','dxf-model','ifc'):
            self.assertNotIn(fmt,approved['export_formats'])
            self.reject(at+'/export/'+fmt+'?revision=2',None,422)
        self.assertIn('drawing-set',approved['export_formats'])
        self.assertEqual(self.call(at+'/drawings?revision=2')['revision'],2)
        self.assertTrue(self.call(at+'/export/pdf?revision=1').startswith(b'%PDF-'))
        self.assertEqual(self.snapshot(),frozen)
        move = {'revision':2, 'instruction':'Move W37 245 mm east'}
        moved = self.call(chat+'/propose',move)
        self.assertEqual({m['layer'] for m in moved['preview']['meshes']}, {'north','assembly_w37'})
        result = self.call(chat+'/apply', {**move,'proposal_token':moved['proposal_token']})
        self.assertEqual((result['id'], result['revision']), (pid,3))
        self.analytic_frame(at,3,245)
        latest = {o['id']:o for o in result['model']['openings']}
        for original in initial_openings:
            expected = {**original,'center':2515} if original['id']=='W37' else original
            self.assertEqual(latest[original['id']],expected)
        diff = self.call(at+'/compare?from_revision=2&to_revision=3')
        self.assertEqual({r['layer'] for r in diff['layers'] if r['status']=='modified'},
                         {'assembly_w37','north'})
        self.assertTrue(any(t['operation']['type']=='window_assembly_apply' for t in self.call(chat)['turns']))
        locked = self.call(at+'/rules', {'revision':3,'exterior_locked':True})
        self.assertEqual(locked['revision'],4)
        frozen = self.snapshot()
        self.reject(chat+'/propose',{'revision':4,'instruction':'Apply timber grid to W48'},422)
        self.reject(at+'/restore',{'revision':1},422)
        self.assertEqual(self.snapshot(),frozen)

    def test_same_wall_group_and_unapproved_group_never_exported(self):
        self.launch()
        p = self.call('/api/projects/from-brief', {'brief':BRIEF})
        at = '/api/projects/'+p['id']
        chat = at+'/chat'
        req = {'revision':1, 'instruction':'Apply timber grid to the windows on the north wall'}
        before = self.snapshot()
        proposal = self.call(chat+'/propose',req)
        self.assertEqual(proposal['operation']['openings'],['W37','W48'])
        self.assertEqual({m['layer'] for m in proposal['preview']['meshes']},{'assembly_w37','assembly_w48'})
        self.assertEqual(self.snapshot(),before)
        approved = self.call(chat+'/apply', {**req,'proposal_token':proposal['proposal_token']})
        self.assertEqual(approved['revision'],2)
        whole = read_step(self.call(at+'/export/step'),self.folder)
        self.assertEqual(len(whole),7)
        self.analytic_frame(at,2,0)
        frozen = self.snapshot()
        self.reject(chat+'/propose',{'revision':2,'instruction':'Apply timber grid to W59'},422)
        self.assertEqual(self.snapshot(),frozen)
