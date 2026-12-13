"""Revision-pinned sheet previews reproduce genuine drawings without writes."""
import math
import unittest
import fitz
import test_dimensioned_drawing_set as drawings
import test_project_chat as chat_tests


class SheetGallery(unittest.TestCase):
    request=chat_tests.ProjectChatWorkflow.request
    setUp=chat_tests.ProjectChatWorkflow.setUp
    launch=chat_tests.ProjectChatWorkflow.launch
    stop=staticmethod(chat_tests.ProjectChatWorkflow.stop)
    call=chat_tests.ProjectChatWorkflow.call
    reject=chat_tests.ProjectChatWorkflow.reject
    snapshot=chat_tests.ProjectChatWorkflow.snapshot

    def gallery(self,path,at,pid,revision,side):
        doc=self.call(path)
        self.assertEqual({k:doc[k] for k in ('id','revision','paper','scale','dpi')},
                         {'id':pid,'revision':revision,'paper':'A3','scale':'1:50','dpi':144})
        self.assertEqual(doc['download_url'],at+f'/export/drawing-set?revision={revision}')
        ids=('A101','A301','A401')
        titles=('Ground floor plan','North–south section',side+' elevation')
        self.assertEqual(doc['sheets'],[{'id':code,'title':title,
                         'preview_url':at+f'/drawings/{code}?revision={revision}'}
                        for code,title in zip(ids,titles)])
        return doc

    def images(self,doc):
        pdf=self.call(doc['download_url'])
        self.assertTrue(pdf.startswith(b'%PDF-'))
        encoded=[];elevation=None
        with fitz.open(stream=pdf,filetype='pdf') as source:
            self.assertEqual(len(source),3)
            for i,info in enumerate(doc['sheets']):
                raw,headers=self.request(info['preview_url'])
                self.assertEqual(headers.get_content_type(),'image/png')
                self.assertEqual(headers['Cache-Control'],'no-store')
                self.assertTrue(raw.startswith(b'\x89PNG\r\n\x1a\n'))
                bitmap=fitz.Pixmap(raw)
                self.assertEqual((bitmap.n,bitmap.alpha),(3,0))
                self.assertEqual((bitmap.width,bitmap.height),tuple(math.ceil(x*144/25.4) for x in (420,297)))
                expected=source[i].get_pixmap(matrix=fitz.Matrix(2,2),colorspace=fitz.csRGB,alpha=False)
                self.assertEqual(bitmap.samples,expected.samples)
                encoded.append(raw)
                if info['id']=='A401':
                    elevation=(bitmap,source[i].rect.height)
        return tuple(encoded),elevation

    def check_color(self,elevation,u,z,wanted):
        bitmap,page_height=elevation
        x=round((112+u*drawings.K)*2);y=round((page_height-230-z*drawings.K)*2)
        self.assertTrue(all(abs(a-b)<=2 for a,b in zip(bitmap.pixel(x,y),wanted)))

    def test_real_sheet_pixels_revision_bounds_and_no_side_effects(self):
        self.launch()
        project=self.call('/api/projects/from-brief',{'brief':drawings.BRIEF})
        pid=project['id'];at='/api/projects/'+pid;route=at+'/drawings'
        before=self.snapshot()
        self.gallery(route,at,pid,1,'South')
        self.assertEqual(self.snapshot(),before)
        context=dict(approach_side='north',approach_basis='user_confirmed',occupants=4,measurement_basis='concept')
        self.assertEqual(self.call(at+'/context',{'revision':1,'context':context})['revision'],2)
        before=self.snapshot()
        step_before=self.call(at+'/export/step')
        legacy_before=self.call(at+'/export/pdf')
        history=self.call(at+'/history')
        gallery=self.gallery(route,at,pid,2,'North')
        old_bytes,old_elevation=self.images(gallery)
        for suffix,code in (('?revision=3',404),('/A104?revision=2',404),('/a101?revision=2',404),
                            ('/A101?revision=3',404),('/A301?revision=02',422),
                            ('?revision=2&revision=2',422),('/A401?revision=2&layers=north',422),
                            ('/A401?revision=',422)):
            with self.subTest(suffix=suffix): self.reject(route+suffix,None,code)
        self.assertEqual(self.call(at+'/history'),history)
        self.assertEqual(self.call(at+'/export/step'),step_before)
        self.assertEqual(self.call(at+'/export/pdf'),legacy_before)
        self.assertEqual(self.snapshot(),before)
        edit={'revision':2,'instruction':'Move W49 286.5 mm east'}
        proposed=self.call(at+'/chat/propose',edit)
        updated=self.call(at+'/chat/apply',{**edit,'proposal_token':proposed['proposal_token']})
        self.assertEqual((updated['id'],updated['revision']),(pid,3))
        before=self.snapshot()
        fresh=self.gallery(route,at,pid,3,'North')
        self.assertEqual(self.gallery(route+'?revision=2',at,pid,2,'North'),gallery)
        new_bytes,new_elevation=self.images(fresh)
        self.assertNotEqual(new_bytes[2],old_bytes[2])
        wall,void=(201,214,214),(255,255,255)
        for u,old,new in ((4440,wall,void),(5585,void,wall)):
            self.check_color(old_elevation,u,1250,old)
            self.check_color(new_elevation,u,1250,new)
        for i,sheet in enumerate(gallery['sheets']):
            self.assertEqual(self.call(sheet['preview_url']),old_bytes[i])
        self.assertEqual(self.call(route+'/A401'),new_bytes[2])
        self.assertEqual(self.call(at+'/export/step?revision=2'),step_before)
        self.assertEqual(self.call(at+'/export/pdf?revision=2'),legacy_before)
        self.assertEqual(self.call(at)['revision'],3)
        self.assertEqual(self.snapshot(),before)
