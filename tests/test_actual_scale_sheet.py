"""One current calibrated source view, physically preserved as vector on an A2 board."""
import io
import unittest

import fitz

from composed_sheet import export
from drawing_set import sheet_index
from design_context import context_for
from intake import InputError
from model import sheets
import test_orthogonal_sheet_set as boundary
from test_orthogonal_sheet_set import RECT
from test_composed_sheet import verify_pdf

K=72/25.4
VIEWS=("A101","A301","A302","A401")
PRINT="Print Actual Size (100%); turn Fit off."


def line(page,start_mm,end_mm):
    """Measure an actual PDF path, not the printed number when testing a physical scale."""
    target=tuple(v*K for v in (*start_mm,*end_mm))
    found=[]
    for element in page.get_drawings():
        for shape in element["items"]:
            if shape[0]=="l" and all(abs(a-b)<.025 for a,b in zip((*shape[1],*shape[2]),target)):
                found.append(abs(shape[2].x-shape[1].x)/K)
    assert len(found)==1,(found,target)
    return found[0]


class ActualScaleSheet(unittest.TestCase):
    request=boundary.OrthogonalSheetSet.request
    setUp=boundary.OrthogonalSheetSet.setUp
    launch=boundary.OrthogonalSheetSet.launch
    stop=staticmethod(boundary.OrthogonalSheetSet.stop)
    call=boundary.OrthogonalSheetSet.call
    reject=boundary.OrthogonalSheetSet.reject
    snapshot=boundary.OrthogonalSheetSet.snapshot

    def test_all_current_views_keep_the_ruler_and_model_length_at_actual_size(self):
        self.launch()
        project=self.call("/api/projects/from-brief",{"brief":RECT})
        at="/api/projects/"+project["id"]
        info=self.call(at+"/compose-sheet?revision=1")
        export_url=at+"/compose-sheet.pdf"
        before=self.snapshot()
        for view in VIEWS:
            with self.subTest(view=view):
                title="W"*64 if view=="A101" else "Scale proof"
                body={"revision":1,"pin":info["pin"],"title":title,"views":[view],"layout":"single-1-50"}
                raw=self.call(export_url,body)
                original=self.call(at+f"/drawings/orthogonal/{view}.pdf?revision=1")
                with fitz.open(stream=raw,filetype="pdf") as doc, fitz.open(stream=original,filetype="pdf") as source:
                    self.assertEqual(len(doc),1)
                    page=doc[0]
                    self.assertAlmostEqual(page.rect.width/K,594,places=3)
                    self.assertAlmostEqual(page.rect.height/K,420,places=3)
                    self.assertEqual(len(page.get_drawings()),len(source[0].get_drawings()))
                    self.assertFalse(page.get_images())
                    self.assertIn(PRINT,page.get_text())
                    self.assertIn(title,page.get_text())  # No missing end glyph or clipped overflow.
                    self.assertNotIn("NOT TO SCALE",page.get_text())
                    dx,dy=87,61.5
                    ruler=(dx+420-210/K,dy+297-75/K)
                    self.assertAlmostEqual(line(page,ruler,(ruler[0]+50,ruler[1])),50,delta=.01)
                    span={"A301":5860}.get(view,8320)/50
                    x=(112 if view=="A401" else 125)/K
                    y=(297-130/K if view=="A401" else 297-195/K if view!="A101" else 297-248/K-5860/50)
                    self.assertAlmostEqual(line(page,(dx+x,dy+y),(dx+x+span,dy+y)),span,delta=.01)
        self.assertEqual(self.snapshot(),before)

    def test_save_reopen_stale_foreign_and_fit_continuity(self):
        server=self.launch()
        at="/api/projects/"+self.call("/api/projects/from-brief",{"brief":RECT})["id"]
        twin="/api/projects/"+self.call("/api/projects/from-brief",{"brief":RECT})["id"]
        info=self.call(at+"/compose-sheet?revision=1")
        pack={"revision":1,"pin":info["pin"],"title":"Scale proof","views":["A101"],"layout":"single-1-50"}
        def write(body,version=None): return {"layout":body,"current_revision":1,"layout_version":version}
        before=self.snapshot()
        self.reject(twin+"/compose-sheet/layout",write(pack),409)
        self.reject(twin+"/compose-sheet.pdf",pack,409)
        for views in ([],["A101","A101"],["A101","A302"],["A402"]):
            wrong={**pack,"views":views}
            self.reject(at+"/compose-sheet.pdf",wrong,422)
            self.reject(at+"/compose-sheet/layout",write(wrong),422)
        self.assertEqual(self.snapshot(),before)
        saved=self.call(at+"/compose-sheet/layout",write(pack))
        self.assertEqual(saved["saved_layout"],pack)
        published=self.snapshot()
        self.assertEqual(len(published)-len(before),1)
        for key,value in before.items():
            self.assertEqual(published[key],value)
        self.stop(server)
        self.launch()
        self.assertEqual(self.call(at+"/compose-sheet?revision=1")["saved_layout"],pack)
        fit={**pack,"views":["A301","A401"],"layout":"stacked"}
        verify_pdf(self.call(at+"/compose-sheet.pdf",fit),title=fit["title"],revision=1,views=fit["views"],stacked=True)
        move={"revision":1,"instruction":"Move D38 800 mm north"}
        proposal=self.call(at+"/chat/propose",move)
        self.call(at+"/chat/apply",{**move,"proposal_token":proposal["proposal_token"]})
        untouched=self.snapshot()
        self.reject(at+"/compose-sheet.pdf",pack,409)
        self.reject(at+"/compose-sheet/layout",{**write(pack,saved["layout_version"]),"current_revision":2},409)
        self.assertEqual(self.call(at+"/compose-sheet?revision=1")["saved_layout"],pack)
        verify_pdf(self.call(at+"/compose-sheet.pdf",fit),title=fit["title"],revision=1,views=fit["views"],stacked=True)
        self.assertEqual(self.snapshot(),untouched)

    def test_bad_source_scale_content_rotation_and_clip_fail_closed(self):
        self.launch()
        project=self.call("/api/projects/from-brief",{"brief":RECT})
        model=project["model"]; design=context_for(project)
        original=io.BytesIO()
        sheets(model,original,1,design_context=design,drawing_set=True,orthogonal=True)
        index=sheet_index(model,design,orthogonal=True)
        for mode in ("rotation","crop","ink-outside","bar","dimension","raster"):
            with self.subTest(mode=mode), fitz.open(stream=original.getvalue(),filetype="pdf") as doc:
                page=doc[0]
                if mode=="rotation": page.set_rotation(90)
                elif mode=="crop": page.set_cropbox(fitz.Rect(1,1,page.rect.width-1,page.rect.height-1))
                elif mode=="ink-outside":page.draw_line((-4,40),(75,40))
                elif mode=="raster":
                    pix=fitz.Pixmap(fitz.csRGB,fitz.IRect(0,0,5,5),False)
                    pix.clear_with(33)
                    page.insert_image(fitz.Rect(52,106,57,111),pixmap=pix)
                else:
                    ref,=page.get_contents()
                    # Change coordinates in source content instructions, not just the printed scale.
                    import re
                    text=doc.xref_stream(ref)
                    if mode=="bar":
                        # At original reportlab coordinates, the exact calibration stroke is at y=75.
                        pat=rb"(m )\d+(?:\.\d+)?( 75 l)"
                    else:
                        # Plan's dimension endpoints begin at x=125 and y=248+5860/50*K.
                        pat=rb"(125 [\d.]+ m )596\.685[\d]*( [\d.]+ l)"
                    changed,num=re.subn(pat,rb"\g<1>1000\2",text,count=1)
                    self.assertEqual(num,1,text.decode())
                    doc.update_stream(ref,changed)
                with self.assertRaisesRegex(InputError,"Actual-size sheet unavailable"):
                    export(doc.tobytes(),index,1,"Scale proof",["A101"],"single-1-50",model=model,design=design)
