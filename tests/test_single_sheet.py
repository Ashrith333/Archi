"""Copy real vector pages without printing to raster or retaining sibling content."""
from io import BytesIO
import unittest

import fitz
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A3, landscape

from single_sheet import extract_sheet
from intake import InputError


def drawing_set(ids, size=landscape(A3)):
    stream=BytesIO()
    c=Canvas(stream,pagesize=size,invariant=1)
    for sid in ids:
        c.drawString(52,755,sid+"  Sheet title")
        c.drawString(52,81,"ARCHI  /  REV 5  /  A3  /  1:50")
        c.drawString(52,65,"Unique content "+sid)
        c.rect(125,200,9000*72/25.4/50,6500*72/25.4/50,fill=1)
        c.showPage()
    c.save()
    return stream.getvalue()


class SingleSheet(unittest.TestCase):
    def test_single_vector_page_same_pixels_and_scale(self):
        for ids in (["A101","A301","A401","A302"],["C101","C301","C302","C401"]):
            raw=drawing_set(ids)
            with fitz.open(stream=raw,filetype="pdf") as src:
                for i,sid in enumerate(ids):
                    with self.subTest(sid=sid):
                        selected=extract_sheet(raw,sid,list(zip(ids,ids)),5)
                        with fitz.open(stream=selected,filetype="pdf") as result:
                            self.assertEqual(len(result),1)
                            self.assertEqual(result[0].get_images(),[])
                            self.assertEqual(result[0].get_text(),src[i].get_text())
                            self.assertEqual(result[0].get_pixmap().samples,src[i].get_pixmap().samples)
                            shape,=result[0].get_drawings()
                            self.assertAlmostEqual(shape["rect"].width*25.4/72*50,9000,delta=.1)
                            self.assertAlmostEqual(shape["rect"].height*25.4/72*50,6500,delta=.1)
                            sibling=ids[(i+1)%len(ids)].encode()
                            for ref in range(1,result.xref_length()):
                                if result.xref_is_stream(ref):
                                    self.assertNotIn(sibling,result.xref_stream(ref))

    def test_reject_mismatch(self):
        raw=drawing_set(["A101","A301"])
        items=[("A101","Plan"),("A301","Section")]
        for pdf,sid,rows,n in ((raw,"A101",items,4),(raw,"A101",items,True),
                (raw,"A101",items[::-1],5),(raw,"A101",items[:1],5),
                (raw,"A302",items,5),(raw,"A101",items[:1]*2,5),
                (drawing_set(["A101","A301"],A3),"A101",items,5),
                (b"not a pdf","A101",items,5)):
            with self.assertRaises(InputError):
                extract_sheet(pdf,sid,rows,n)
