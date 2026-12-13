"""Read back real A3 vectors from a revision-bound dimensioned drawing request."""
import unittest

import fitz
import test_project_chat as chat_tests

BRIEF=('Rectangular shell 8.32 m by 5.86 m; walls 208 mm thick and 3.125 m high; '
       'slab 176 mm thick; Door D38 on south wall, center 2.23 m, width 922 mm, '
       'height 2070 mm, sill 0 mm; Window W49 on north wall, center 3.175 m, '
       'width 1173 mm, height 1030 mm, sill 812 mm')
K=72/25.4/50


class DimensionedDrawingSet(unittest.TestCase):
    request=chat_tests.ProjectChatWorkflow.request
    setUp=chat_tests.ProjectChatWorkflow.setUp
    launch=chat_tests.ProjectChatWorkflow.launch
    stop=staticmethod(chat_tests.ProjectChatWorkflow.stop)
    call=chat_tests.ProjectChatWorkflow.call
    reject=chat_tests.ProjectChatWorkflow.reject
    snapshot=chat_tests.ProjectChatWorkflow.snapshot

    def world_rect(self,page,rect,origin):
        x,y=origin
        return ((rect.x0-x)/K,(page.rect.height-y-rect.y1)/K,
                (rect.x1-x)/K,(page.rect.height-y-rect.y0)/K)

    def matching(self,actual,expected):
        self.assertEqual(len(actual),len(expected),actual)
        for target in expected:
            self.assertEqual(sum(all(abs(a-b)<.02 for a,b in zip(got,target)) for got in actual),1,
                             f'missing or duplicate geometry {target}: {actual}')

    def material(self,page,origin,expected):
        rectangles=[self.world_rect(page,d['rect'],origin) for d in page.get_drawings()
                    if d['fill'] and all(abs(a-b)<.002 for a,b in zip(d['fill'],(.79,.84,.84)))]
        self.matching(rectangles,expected)

    def check_pdf(self,raw,side,shift):
        with fitz.open(stream=raw,filetype='pdf') as pdf:
            self.assertEqual(len(pdf),3)
            for p,title in zip(pdf,('A101','A301','A401')):
                self.assertAlmostEqual(p.rect.width*25.4/72,420,delta=.01)
                self.assertAlmostEqual(p.rect.height*25.4/72,297,delta=.01)
                self.assertIn(title,p.get_text())
                self.assertIn('1:50',p.get_text())
                self.assertEqual(p.get_images(),[])
            plan,section,elevation=pdf[0],pdf[1],pdf[2]
            self.material(plan,(125,200),[(0,0,1769,208),(2691,0,8320,208),
                          (0,5652,2588.5+shift,5860),(3761.5+shift,5652,8320,5860),
                          (0,208,208,5652),(8112,208,8320,5652)])
            self.assertIn('X = 2230 mm',section.get_text())
            self.material(section,(125,250),[(0,-176,5860,0),(0,2070,208,3125),
                                             (5652,0,5860,3125)])
            if side=='north':
                a,b,base,head=4558.5-shift,5731.5-shift,812,1842
                self.assertIn('east to west',elevation.get_text().casefold())
                self.assertIn('approach confirmed by user',elevation.get_text())
            else:
                a,b,base,head=1769,2691,0,2070
                self.assertIn('west to east',elevation.get_text().casefold())
                self.assertIn('default south; approach not specified',elevation.get_text())
            self.assertIn(side.title()+' elevation',elevation.get_text())
            wanted=(a,base,b,head)
            self.material(elevation,(112,230),[(0,-176,8320,0),(0,0,a,3125),
                                              (b,0,8320,3125),(a,head,b,3125)]
                          + ([(a,0,b,base)] if base else []))
            voids=[self.world_rect(elevation,item[1],(112,230)) for d in elevation.get_drawings()
                   for item in d['items'] if d['fill'] is None and item[0]=='re']
            self.assertEqual(sum(all(abs(x-y)<.02 for x,y in zip(rect,wanted)) for rect in voids),1)

    def ask(self,at,pid,revision,instruction='Create dimensioned drawings'):
        issue={'revision':revision,'instruction':instruction}
        answer=self.call(at+'/chat/propose',issue)
        self.assertEqual((answer['kind'],answer['id'],answer['revision'],answer['committed']),
                         ('drawing_set',pid,revision,False))
        self.assertNotIn('proposal_token',answer)
        artifact=answer['artifact']
        self.assertEqual(artifact,{'format':'drawing-set','url':at+f'/export/drawing-set?revision={revision}',
                                   'sheet_count':3})
        self.reject(at+'/chat/apply',{**issue,'proposal_token':'0'*64},422)
        raw,headers=self.request(artifact['url'])
        self.assertEqual(headers.get_content_type(),'application/pdf')
        self.assertEqual(headers['Content-Disposition'],f'attachment; filename="archi-drawing-set-r{revision}.pdf"')
        return raw

    def test_through_chat_same_project_scaled_pdf_new_and_historical(self):
        self.launch()
        p=self.call('/api/projects/from-brief',{'brief':BRIEF})
        pid=p['id']
        at='/api/projects/'+pid
        self.assertIn('drawing-set',p['export_formats'])
        frozen=self.snapshot()
        self.check_pdf(self.ask(at,pid,1),'south',0)
        self.assertEqual(self.snapshot(),frozen)
        before=self.call(at+'/export/pdf?revision=1')
        with fitz.open(stream=before,filetype='pdf') as legacy:
            self.assertEqual(len(legacy),2)
        context=dict(approach_side='north',approach_basis='user_confirmed',occupants=4,measurement_basis='concept')
        self.assertEqual(self.call(at+'/context',{'revision':1,'context':context})['revision'],2)
        frozen=self.snapshot()
        original=self.ask(at,pid,2,'Can you create dimensioned drawings?')
        self.check_pdf(original,'north',0)
        self.reject(at+'/chat/propose',{'revision':2,'instruction':'Create a dimensioned DWG package'},422)
        self.reject(at+'/export/drawing-set?revision=2&layers=north',None,422)
        self.reject(at+'/export/drawing-set?revision=3',None,404)
        self.reject(at+'/export/drawing-set?revision=2&revision=1',None,422)
        self.assertEqual(self.snapshot(),frozen)
        edit={'revision':2,'instruction':'Move W49 286.5 mm east'}
        proposal=self.call(at+'/chat/propose',edit)
        edited=self.call(at+'/chat/apply',{**edit,'proposal_token':proposal['proposal_token']})
        self.assertEqual((edited['id'],edited['revision']),(pid,3))
        frozen=self.snapshot()
        history=self.call(at+'/history')
        self.check_pdf(self.ask(at,pid,3,'Make dimensioned drawings'),'north',286.5)
        self.assertEqual(self.call(at+'/export/drawing-set?revision=2'),original)
        self.assertEqual(self.call(at+'/export/pdf?revision=1'),before)
        self.assertEqual(self.call(at+'/history'),history)
        self.assertEqual(self.snapshot(),frozen)
        self.assertEqual(len(self.call('/api/projects')['projects']),1)
