"""Independent X-Z dimensions, kept revisions, and real vector drawing output."""
import unittest

import fitz
import test_dimensioned_drawing_set as drawings
import test_project_chat as chat_tests

RECT = ('Rectangular shell 8.32 m by 5.86 m; walls 208 mm thick and 3.125 m high; '
        'slab 176 mm thick; Door D38 on east wall, center 2.93 m, width 922 mm, '
        'height 2070 mm, sill 0 mm; Window W49 on west wall, center 2.93 m, '
        'width 1173 mm, height 1030 mm, sill 812 mm')
K=72/25.4/50


class OrthogonalSheetSet(unittest.TestCase):
    request=chat_tests.ProjectChatWorkflow.request
    setUp=chat_tests.ProjectChatWorkflow.setUp
    launch=chat_tests.ProjectChatWorkflow.launch
    stop=staticmethod(chat_tests.ProjectChatWorkflow.stop)
    call=chat_tests.ProjectChatWorkflow.call
    reject=chat_tests.ProjectChatWorkflow.reject
    snapshot=chat_tests.ProjectChatWorkflow.snapshot
    matching=drawings.DimensionedDrawingSet.matching
    material=drawings.DimensionedDrawingSet.material
    world_rect=drawings.DimensionedDrawingSet.world_rect

    def test_archived_vector_preview_keeps_native_cut_and_legacy_contract(self):
        self.launch()
        row=self.call('/api/projects/from-brief',{'brief':RECT})
        route='/api/projects/'+row['id']
        gallery_route=route+'/drawings/orthogonal'
        standard=self.call(route+'/drawings')
        self.assertEqual([s['id'] for s in standard['sheets']],['A101','A301','A401'])
        self.reject(route+'/drawings/A302',None,404)
        before=self.snapshot()
        prior_step=self.call(route+'/export/step')
        extended=self.call(gallery_route)
        self.assertEqual([s['id'] for s in extended['sheets']],['A101','A301','A401','A302'])
        self.assertEqual(extended['download_url'],route+'/export/drawing-set-orthogonal?revision=1')
        expanded_pdf,headers=self.request(extended['download_url'])
        self.assertEqual(headers['Content-Disposition'],
                         'attachment; filename="archi-drawing-set-orthogonal-r1.pdf"')
        image=extended['sheets'][-1]['preview_url']
        pixels=self.call(image)
        with fitz.open(stream=self.call(standard['download_url']),filetype='pdf') as std, \
             fitz.open(stream=expanded_pdf,filetype='pdf') as doc:
            self.assertEqual((len(std),len(doc)),(3,4))
            self.assertEqual(std[1].read_contents(),doc[1].read_contents())
            self.assertEqual(std[2].read_contents(),doc[2].read_contents())
            self.assertIn('B–B / A302',doc[0].get_text())
            self.assertTrue(any(k['dashes']!='[] 0' and any(
                i[0]=='l' and abs(i[1].x-118)<.01 and abs(i[2].x-(132+8320*K))<.01
                and abs(i[1].y-(doc[0].rect.height-200-2930*K))<.01 for i in k['items'])
                for k in doc[0].get_drawings()))
            p=doc[3]
            self.assertIn('Y = 2930 mm',p.get_text())
            self.assertIn('8320 E–W',p.get_text())
            self.assertEqual(p.get_images(),[])
            self.assertAlmostEqual(p.rect.width*25.4/72,420,delta=.01)
            self.assertAlmostEqual(p.rect.height*25.4/72,297,delta=.01)
            self.material(p,(125,250),[(0,-176,8320,0),(0,0,208,812),
                (0,1842,208,3125),(8112,2070,8320,3125)])
            self.assertEqual(fitz.Pixmap(pixels).samples,p.get_pixmap(dpi=144,alpha=False).samples)
        kernel=self.call(route+'/section?axis=y&coordinate_mm=2930&revision=1')
        expected={'west':435760.,'east':219440.,'slab':1464320.}
        self.assertEqual(kernel['layer_area_mm2'],expected)
        self.assertEqual(self.snapshot(),before)
        # Move only the east door away from the selected station; the old
        # sheet must still contain the opening and the new sheet a solid wall.
        edit={'revision':1,'instruction':'Move D38 800 mm north'}
        review=self.call(route+'/chat/propose',edit)
        self.call(route+'/chat/apply',{**edit,'proposal_token':review['proposal_token']})
        after=self.snapshot()
        self.assertEqual(self.call(extended['download_url']),expanded_pdf)
        self.assertEqual(self.call(image),pixels)
        fresh=self.call(gallery_route)
        self.assertEqual(fresh['revision'],2)
        with fitz.open(stream=self.call(fresh['download_url']),filetype='pdf') as pdf:
            self.material(pdf[-1],(125,250),[(0,-176,8320,0),(0,0,208,812),
                (0,1842,208,3125),(8112,0,8320,3125)])
        self.assertEqual(self.call(route+'/export/step?revision=1'),prior_step)
        self.reject(gallery_route+'/A302?revision=3',None,404)
        self.reject(gallery_route+'/A302?revision=1&layers=east',None,422)
        self.reject(fresh['download_url']+'&layers=west',None,422)
        self.assertEqual(self.snapshot(),after)

    def test_midpoint_coincident_with_partition_side_uses_stated_valid_plane(self):
        self.launch()
        row=self.call('/api/projects/from-brief',{'brief':RECT})
        route='/api/projects/'+row['id']
        request={'revision':1,'partition':{'id':'P01','axis':'x','start':1800,
            'end':5800,'centerline':2990,'thickness':120,'height':2600,
            'doorway':{'id':'D02','center':3300,'width':900,'height':2100}}}
        self.call(route+'/partitions',request)
        before=self.snapshot()
        self.reject(route+'/section?axis=y&coordinate_mm=2930',None,422)
        with fitz.open(stream=self.call(route+'/export/drawing-set-orthogonal'),filetype='pdf') as pdf:
            p=pdf[-1]
            self.assertIn('Y = 2990 mm',p.get_text())
            # X/Z polygon must follow the door's jambs and underside and not
            # fill the whole partition bounding box (a genuine native notch).
            shapes=[d for d in p.get_drawings() if d['fill'] and
                    all(abs(a-b)<.002 for a,b in zip(d['fill'],(.64,.75,.80)))]
            self.assertEqual(len(shapes),1)
            points={((pt.x-125)/K,(p.rect.height-250-pt.y)/K)
                    for i in shapes[0]['items'] if i[0]=='l' for pt in i[1:]}
            self.matching(points,[(1800,0),(2850,0),(2850,2100),(3750,2100),
                                  (3750,0),(5800,0),(5800,2600),(1800,2600)])
        cut=self.call(route+'/section?axis=y&coordinate_mm=2990')
        self.assertEqual(cut['layer_area_mm2']['partition_p01'],8510000.)
        self.assertEqual(self.snapshot(),before)

    def test_frame_cross_cut_keeps_pane_gaps_and_legacy_secondary_elevation_order(self):
        self.launch()
        row=self.call('/api/projects/from-brief',{'brief':RECT})
        route='/api/projects/'+row['id']
        edit={'revision':1,'instruction':'Apply timber grid to W49'}
        proposal=self.call(route+'/chat/propose',edit)
        self.call(route+'/chat/apply',{**edit,'proposal_token':proposal['proposal_token']})
        regular=self.call(route+'/drawings')
        orthogonal=self.call(route+'/drawings/orthogonal')
        self.assertEqual([s['id'] for s in regular['sheets']],['A101','A301','A401','A402'])
        self.assertEqual([s['id'] for s in orthogonal['sheets']],['A101','A301','A401','A402','A302'])
        with fitz.open(stream=self.call(regular['download_url']),filetype='pdf') as std, \
             fitz.open(stream=self.call(orthogonal['download_url']),filetype='pdf') as doc:
            self.assertEqual(doc[3].read_contents(),std[3].read_contents())
            p=doc[4]
            frames=[self.world_rect(p,d['rect'],(125,250)) for d in p.get_drawings() if d['fill']
                    and all(abs(a-b)<.002 for a,b in zip(d['fill'],(.78,.59,.40)))]
            self.matching(frames,[(45,832,105,892),(45,1307,105,1347),(45,1762,105,1822)])
        cut=self.call(route+'/section?axis=y&coordinate_mm=2930')
        self.assertEqual(cut['layer_area_mm2']['assembly_w49'],9600.)
