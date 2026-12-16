"""Independent west-wall fixture with six separated native glass panes."""
import json
import struct
import unittest
from itertools import combinations

import fitz
import test_courtyard_workflow as base
import test_courtyard_two_windows as pair
import test_courtyard_rhino as rhino
import test_framed_pdf as v
import test_ifc as q
from test_dxf import read_step

W73 = 'Add window W73 to the west wall, station 4480 mm, width 1010 mm, height 1040 mm, sill 1260 mm'
W44 = 'Add window W44 to the west wall, station 2300 mm, width 700 mm, height 900 mm, sill 1250 mm'
SCOPE = 'glazing_w73'
PROFILE = 'inset-clear-pane-6mm-v1'
SPECS = {f'{SCOPE}_p{r}{c}': (72, y, z, 78, y + 256, z + 416)
         for r, z in enumerate((1342, 1802), 1) for c, y in enumerate((4057, 4352, 4647), 1)}


class CourtyardGlazing(unittest.TestCase):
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
    reconstruct = rhino.CourtyardRhino.reconstruct
    rhino_download = rhino.CourtyardRhino.download
    glb_vertices = base.CourtyardWorkflow.glb_vertices
    parse = pair.CourtyardTwoWindows.parse

    def geometry(self, at, rev, old, shift=0):
        solids = read_step(self.call(at + f'/export/step?revision={rev}'), self.folder)
        self.assertEqual(len(solids), 27)
        glass = read_step(self.call(at + f'/export/step?revision={rev}&layers={SCOPE}'), self.folder)
        self.assertEqual(len(glass), 6)
        result = {}
        for mark, (x, y, z, x2, y2, z2) in SPECS.items():
            bounds = (x, y + shift, z, x2, y2 + shift, z2)
            item, = [x for x in glass if v.close(q.bounds(x), bounds, .01)]
            self.same(item, q.box(*bounds))
            self.assertTrue(q.BRepCheck_Analyzer(item, True).IsValid())
            self.assertAlmostEqual(q.volume(item), 638976, delta=1)
            result[mark] = item
        for a, b in combinations(glass, 2):
            self.assertAlmostEqual(q.common_volume(a, b), 0, delta=1)
        for original in old:
            same, = [x for x in solids if v.close(q.bounds(x), q.bounds(original), .01)]
            self.same(original, same)
            for pane in glass:
                self.assertAlmostEqual(q.common_volume(pane, same), 0, delta=1)
        payload = self.call(at + f'/export/glb?revision={rev}&layers={SCOPE}')
        json_length = struct.unpack_from('<I', payload, 12)[0]
        gltf = json.loads(payload[20:20 + json_length])
        materials = gltf['materials']
        for mesh in gltf['meshes']:
            for part in mesh['primitives']:
                material = materials[part['material']]
                self.assertEqual(material['alphaMode'], 'BLEND')
                self.assertLess(material['pbrMetallicRoughness']['baseColorFactor'][3], 1)
        glb = self.glb_vertices(payload)
        self.assertEqual(set(glb), set(SPECS))
        for mark, verts in glb.items():
            bounds = tuple(fn(p[i] for p in verts) for fn in (min, max) for i in range(3))
            self.assertTrue(v.close(bounds, q.bounds(result[mark]), .01))
        return result

    def ifc(self, at, rev, native):
        file = q.ifcopenshell.file.from_string(self.call(at + f'/export/ifc?revision={rev}').decode('ascii'))
        self.assertFalse(file.by_type('IfcWindow'))
        self.assertEqual(len(file.by_type('IfcRelVoidsElement')), 7)
        group, = [x for x in file.by_type('IfcElementAssembly') if x.Tag == SCOPE]
        rel, = [r for r in file.by_type('IfcRelAggregates') if r.RelatingObject.id() == group.id()]
        self.assertEqual({p.Tag for p in rel.RelatedObjects}, set(SPECS))
        fills = file.by_type('IfcRelFillsElement')
        self.assertEqual({(j.RelatingOpeningElement.Tag, j.RelatedBuildingElement.Tag) for j in fills},
                         {('W73', 'assembly_w73'), ('W73', SCOPE)})
        for plate in rel.RelatedObjects:
            self.assertTrue(plate.is_a('IfcPlate'))
            self.assertEqual(plate.PredefinedType, 'SHEET')
            self.same(native[plate.Tag], q.read_brep(plate, q.settings()))

        return {e.Tag: e.GlobalId for e in [group, *rel.RelatedObjects]}

    def drawings(self, at, rev):
        folder = self.call(at + f'/drawings?revision={rev}')
        ids = [s['id'] for s in folder['sheets']]
        with fitz.open(stream=self.call(folder['download_url']), filetype='pdf') as pdf:
            pt, k = 72 / 25.4, 72 / 25.4 / 50

            def outlines(page):
                return [v.bounds([((x - 45 * pt) / k, (page.rect.height - 52 * pt - y) / k - 166)
                                  for x, y in loop])
                        for p in page.get_drawings() if p['fill'] and v.close(p['fill'], (.23, .61, .72), .006)
                        for loop in v.contours(p)]

            self.assertEqual(outlines(pdf[ids.index('C101')]), [])
            sections = outlines(pdf[ids.index('C302')])
            self.assertEqual(len(sections), 2)
            for entry in ((72, 1342, 78, 1758), (72, 1802, 78, 2218)):
                self.assertEqual(sum(v.close(r, entry, .095) for r in sections), 1)
            panes = outlines(pdf[ids.index('C403')])
            self.assertEqual(len(panes), 6)
            for _, u, z, _, u2, z2 in SPECS.values():
                self.assertEqual(sum(v.close(r, (8180 - u2, z, 8180 - u, z2), .095) for r in panes), 1)
        dx = self.parse(self.call(at + f'/export/dxf?revision={rev}'))
        self.assertFalse(any(e.dxf.layer.startswith('ARCHI_COURT_CUT_GLAZING') for e in dx.modelspace()))

    def verify_rhino_materials(self, at, revision, scope, glazed):
        r = rhino.rh
        url = at + f'/export/3dm?revision={revision}' + (f'&layers={scope}' if scope else '')
        doc = r.File3dm.FromByteArray(self.call(url))
        self.assertEqual(doc.Strings.GetValue('archi:revision'), str(revision))
        self.assertIn('not finish specifications', doc.Strings.GetValue('archi:materials'))
        glass = ('Archi Preview - Glazing', (118, 173, 194, 255), .62)
        frame = ('Archi Preview - Window frame', (135, 103, 78, 255), 0.)
        wall = ('Archi Preview - Wall', (174, 182, 186, 255), 0.)
        floor = ('Archi Preview - Floor', (158, 157, 151, 255), 0.)
        canopy = ('Archi Preview - Roof and canopy', (126, 133, 140, 255), 0.)
        output = {}
        used = set()
        for obj in doc.Objects:
            self.assertEqual(obj.Attributes.MaterialSource, r.ObjectMaterialSource.MaterialFromLayer)
            self.assertTrue(obj.Geometry.IsValid and obj.Geometry.IsSolid)
            layer = doc.Layers[obj.Attributes.LayerIndex]
            self.assertNotIn(layer.Name, output)
            self.assertEqual(obj.Attributes.GetUserString('archi:layer'), layer.Name)
            used.add(layer.RenderMaterialIndex)
            m = doc.Materials[layer.RenderMaterialIndex]
            output[layer.Name] = (m.Name, m.DiffuseColor, round(m.Transparency, 8))
        self.assertEqual(used, set(range(len(doc.Materials))))
        self.assertEqual(set(output), {layer.Name for layer in doc.Layers})
        self.assertEqual({x for x in output if x.startswith('glazing_')},
                         set(SPECS) if glazed else set())
        if scope:
            self.assertEqual(output, dict.fromkeys(SPECS, glass))
            self.assertEqual(len(doc.Materials), 1)
        else:
            self.assertEqual(len(output), 27 if glazed else 21)
            self.assertEqual(output['assembly_w73'], frame)
            self.assertEqual(output['outside_west'], wall)
            self.assertEqual(output['floor_west'], floor)
            self.assertEqual(output['canopy_west'], canopy)
            self.assertEqual({x for x in output.values()}, {frame, wall, floor, canopy} | ({glass} if glazed else set()))
        return output

    def test_review_and_true_panes_do_not_modify_archives(self):
        self.launch()
        p = self.create(base.CASES[0][1])
        at = '/api/projects/' + p['id']
        chat = at + '/chat'
        self.apply(at, 1, W73)
        self.apply(at, 2, W44)
        self.apply(at, 3, 'Apply timber grid to W73')
        old_step = self.call(at + '/export/step?revision=4')
        old_pdf = self.call(at + '/export/drawing-set?revision=4')
        old = read_step(old_step, self.folder)
        self.assertEqual(len(old), 21)
        frozen = self.snapshot()
        for bad in ('Glaze W44', 'Glaze every window'):
            self.reject(chat + '/propose', {'revision': 4, 'instruction': bad}, 422)
        request = {'revision': 4, 'instruction': 'Glaze W73'}
        offer = self.call(chat + '/propose', request)
        self.assertFalse(offer['committed'])
        self.assertEqual((offer['operation']['type'], offer['operation']['profile']),
                         ('courtyard_window_glaze', PROFILE))
        self.assertEqual({m['layer'] for m in offer['preview']['meshes']}, set(SPECS))
        signed = {**request, 'proposal_token': offer['proposal_token']}
        self.reject(chat + '/apply', {**signed, 'instruction': 'Glaze W73.'}, 422)
        self.assertEqual(self.snapshot(), frozen)
        saved = self.call(chat + '/apply', signed)
        self.assertEqual((saved['id'], saved['revision']), (p['id'], 5))
        self.reject(chat + '/apply', signed, 409)
        self.reject(chat + '/propose', {'revision': 5, 'instruction': 'Glaze W73'}, 422)
        frozen = self.snapshot()
        current = self.geometry(at, 5, old)
        if rhino.rh is not None:
            self.verify_rhino_materials(at, 5, SCOPE, True)
            native = self.rhino_download(at, 5, set(SPECS))
            for mark in native:
                self.same(native[mark], current[mark])
        if q.ifcopenshell is not None:
            self.ifc(at, 5, current)
        self.drawings(at, 5)
        self.assertEqual(self.call(at + '/export/step?revision=4'), old_step)
        self.assertEqual(self.call(at + '/export/drawing-set?revision=4'), old_pdf)
        self.assertEqual(self.snapshot(), frozen)

        move = {'revision': 5, 'instruction': 'Move both windows on the west wall 165 mm north'}
        review = self.call(chat + '/propose', move)
        self.assertEqual({m['layer'] for m in review['preview']['meshes']},
                         {'outside_west', 'assembly_w73', *SPECS})
        self.assertEqual(self.snapshot(), frozen)
        group = self.call(chat + '/apply', {**move, 'proposal_token': review['proposal_token']})
        self.assertEqual(group['revision'], 6)
        stable = [solid for solid in old
                  if not v.close(q.bounds(solid), (0, 182, 0, 182, 7998, 2920), .01)
                  and not (q.bounds(solid)[3] <= 180 and 3950 < q.bounds(solid)[1] < 4010)]
        self.assertEqual(len(stable), 19)
        shifted = self.geometry(at, 6, stable, shift=165)
        if rhino.rh is not None:
            # Both archive reads use the newer head without borrowing its layers.
            self.verify_rhino_materials(at, 4, None, False)
            self.assertEqual(self.verify_rhino_materials(at, 5, None, True),
                             self.verify_rhino_materials(at, 6, None, True))
        if q.ifcopenshell is not None:
            self.assertEqual(self.ifc(at, 5, current), self.ifc(at, 6, shifted))
        self.call(at + '/rules', {'revision': 6, 'exterior_locked': True})
        frozen = self.snapshot()
        self.reject(chat + '/propose', {'revision': 7, 'instruction': 'Move both windows on the west wall 165 mm north'}, 422)
        self.assertEqual(self.snapshot(), frozen)
