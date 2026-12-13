"""Signed transformed control outline is independent of the CAD model."""
import base64
import hashlib
import io
import unittest
import json
from urllib.request import urlopen

import ezdxf
import test_courtyard_workflow as base
import test_courtyard_two_windows as pair
import test_courtyard_layer_locks as locks
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

LOCAL = ((110,-75),(420,-75),(420,230),(285,230),(285,120),(110,120))
WORLD = ((4950,2050),(4950,5150),(1900,5150),(1900,3800),(3000,3800),(3000,2050))
TRANSFORM = {'rotation_deg':90,'translation_mm':[4200,950]}
AUTHOR = 'SYNTHETIC-PRIVATE-ORIGINAL-AUTHOR'
LAYER = 'ARCHI_CONTROL_OUTLINE'


def fixture(*, points=LOCAL, units=5, closed=True, damage=None):
    file = ezdxf.new('R2010')
    file.units = units
    file.header['$LASTSAVEDBY'] = AUTHOR
    file.layers.new(LAYER)
    model = file.modelspace()
    poly = model.add_lwpolyline(points, close=closed, dxfattribs={'layer': LAYER})
    if damage == 'bulge':
        poly[0] = (*LOCAL[0],0,0,.25)
    if damage == 'elevation':
        poly.dxf.elevation = 12
    if damage == 'extra':
        model.add_line((0,0),(2,3),dxfattribs={'layer': LAYER})
    if damage == 'block':
        symbolic = file.blocks.new('DRAWING_SYMBOL')
        symbolic.add_line((0,0),(1,1))
        model.add_blockref('DRAWING_SYMBOL',(0,0))
    if damage == 'off':
        file.layers.get(LAYER).off()
    if damage == 'frozen':
        file.layers.get(LAYER).freeze()
    stream = io.StringIO()
    file.write(stream)
    return stream.getvalue().encode('utf-8')


def encoded(data):
    return base64.b64encode(data).decode('ascii')


def edges(seq):
    points = [tuple(x) for x in seq]
    if points and points[0] == points[-1]:
        points.pop()
    return {tuple(sorted([a,b])) for a,b in zip(points,points[1:]+points[:1])}


class CourtyardUnderlay(unittest.TestCase):
    request = pair.CourtyardTwoWindows.request
    setUp = pair.CourtyardTwoWindows.setUp
    launch = pair.CourtyardTwoWindows.launch
    stop = staticmethod(pair.CourtyardTwoWindows.stop)
    call = pair.CourtyardTwoWindows.call
    reject = pair.CourtyardTwoWindows.reject
    snapshot = pair.CourtyardTwoWindows.snapshot
    create = pair.CourtyardTwoWindows.create
    apply = pair.CourtyardTwoWindows.apply
    lock = locks.CourtyardLayerLocks.lock
    same = pair.CourtyardTwoWindows.same
    parse = pair.CourtyardTwoWindows.parse

    def test_signed_cross_project_isolation_preserves_solids_and_locks(self):
        runner = self.launch()
        a, b = [self.create(base.CASES[0][1]) for _ in range(2)]
        at, other = ['/api/projects/'+p['id'] for p in (a,b)]
        context = {'approach_side':'north','approach_basis':'assumed','occupants':3,'measurement_basis':'concept'}
        for path in (at,other):
            self.apply(path,1,'Apply the concept room roof')
            self.call(path+'/context',{'revision':2,'context':context})
            self.call(path+'/rules',{'revision':3,'exterior_locked':True})
            self.lock(path,4,'walk',kind='group')
        previous = self.call(at)
        old_step = self.call(at+'/export/step?revision=5')
        old_pdf = self.call(at+'/export/drawing-set?revision=5')
        content = fixture()
        self.assertIn(AUTHOR.encode(),content)
        body = {'revision':5,'dxf_base64':encoded(content),'transform':TRANSFORM}
        before = self.snapshot()
        invalid = (fixture(units=0),fixture(closed=False),fixture(damage='bulge'),fixture(damage='elevation'),
                   fixture(damage='extra'),fixture(damage='block'),fixture(damage='off'),fixture(damage='frozen'),
                   fixture(points=((100,-70),(410,210),(105,210),(410,-70))))
        for raw in invalid:
            self.reject(at+'/underlay/propose',{**body,'dxf_base64':encoded(raw)},422)
        for t in (dict(TRANSFORM,rotation_deg=45),dict(TRANSFORM,rotation_deg=True),
                  dict(TRANSFORM,translation_mm=[50000,50000])):
            self.reject(at+'/underlay/propose',{**body,'transform':t},422)
        self.reject(at+'/underlay/propose',{**body,'dxf_base64':'not base64!'},422)
        proposal = self.call(at+'/underlay/propose',body)
        self.assertFalse(proposal['committed'])
        outline = proposal['underlay']
        self.assertEqual((outline['profile'],outline['source_unit'],outline['mm_per_source_unit']),
                         ('courtyard-control-outline-v1','cm',10))
        self.assertEqual(outline['source_sha256'],hashlib.sha256(content).hexdigest())
        self.assertEqual(outline['transform'],TRANSFORM)
        self.assertEqual(outline['bounds_mm'],[1900,2050,4950,5150])
        self.assertEqual(edges(outline['points_mm']),edges(WORLD))
        token = {**body,'proposal_token':proposal['proposal_token']}
        self.reject(other+'/underlay/apply',token,422)
        self.reject(at+'/underlay/apply',{**token,'transform':dict(TRANSFORM,rotation_deg=180)},422)
        self.assertEqual(self.snapshot(),before)
        saved = self.call(at+'/underlay/apply',token)
        self.assertEqual((saved['id'],saved['revision'],saved['underlay']),(a['id'],6,outline))
        self.assertEqual(saved['operation']['type'],'courtyard_underlay_add')
        self.assertEqual(saved['model'],previous['model'])
        self.assertEqual(saved['policy'],previous['policy'])
        self.assertEqual(saved['design_context'],context)
        self.assertNotIn('underlay',self.call(at+'?revision=5'))
        self.assertNotIn('underlay',self.call(other))
        self.reject(at+'/underlay/apply',token,409)
        old, new = [read_step(d,self.folder) for d in (old_step,self.call(at+'/export/step?revision=6'))]
        self.assertEqual((len(old),len(new)),(24,24))
        for solid in old:
            same, = [s for s in new if v.close(q.bounds(s),q.bounds(solid),.01)]
            self.same(solid,same)
        editable = self.parse(self.call(at+'/export/dxf?revision=6'))
        self.assertNotIn(LAYER, {e.dxf.layer for e in editable.modelspace()})
        with urlopen(self.origin+at+'/export/archi-snapshot?revision=6',timeout=40) as stream:
            self.assertNotIn('underlay',json.load(stream))
        disk = ''.join(f.read_text() for f in self.store.rglob('revision.json'))
        self.assertNotIn(AUTHOR,disk)
        self.assertNotIn(encoded(content),disk)
        self.assertNotIn(proposal['proposal_token'],disk)
        self.stop(runner)
        self.launch()
        self.assertEqual(self.call(at)['underlay'],outline)
        self.assertEqual(self.call(at+'/export/step?revision=5'),old_step)
        self.assertEqual(self.call(at+'/export/drawing-set?revision=5'),old_pdf)
        self.assertEqual(self.call(at+'/history')['current_revision'],6)
