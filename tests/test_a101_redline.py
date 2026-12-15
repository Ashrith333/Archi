"""Read-only stamped A101 and passive note preview through actual local HTTP."""
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen
import json
import unittest

import fitz

import test_orthogonal_sheet_set as harness

RECT=harness.RECT


def annotate(raw,kind="text",count=1):
    with fitz.open(stream=raw,filetype="pdf") as doc:
        page=doc[0]
        if kind=="multiple":
            doc.new_page()
            return doc.tobytes(garbage=4,deflate=True)
        elif kind=="rotated":page.set_rotation(90)
        elif kind=="pasted":page.insert_text((200,210),"Edited base linework.")
        if kind=="square":page.add_rect_annot(fitz.Rect(180,190,210,222))
        elif kind=="freetext":page.add_freetext_annot(fitz.Rect(180,190,240,222),"Free text is not a sticky note")
        else:
            for i in range(count):
                page.add_text_annot((120+28*i,140+32*i),"Confirm <door> approach.\nCheck detail.").set_info(title="Synthetic author")
        return doc.tobytes(garbage=4,deflate=True)


class TestA101Redline(unittest.TestCase):
    for name in ("setUp","call","request","reject","snapshot","launch"):
        locals()[name]=getattr(harness.OrthogonalSheetSet,name)
    stop=staticmethod(harness.OrthogonalSheetSet.stop)

    def project(self):
        doc=self.call("/api/projects/from-brief",{"brief":RECT})
        return "/api/projects/"+doc["id"]

    def binary(self,path,data,content_type="application/pdf"):
        with urlopen(Request(self.origin+path,data,{"Content-Type":content_type}),timeout=25) as resp:
            return json.loads(resp.read())

    def reject_pdf(self,at,data,code=422,content_type="application/pdf"):
        with self.assertRaises(HTTPError) as e:
            self.binary(at,data,content_type)
        self.assertEqual(e.exception.code,code,e.exception.read())

    def test_two_verified_plain_notes_reopen_original_source_and_revision_bytes(self):
        server=self.launch()
        at=self.project()
        ready=self.call(at+"/a101-redline?revision=1")
        self.assertEqual(ready["paper_mm"],[420,297])
        self.assertEqual(ready["drawing_url"],at+"/drawings/orthogonal/A101.pdf?revision=1")
        native=self.call(ready["drawing_url"])
        old_model=self.call(at+"?revision=1")
        clean,headers=self.request(ready["download_url"])
        self.assertIn('filename="archi-A101-redline-ready-r1.pdf"',headers["Content-Disposition"])
        self.assertEqual(self.call(ready["download_url"]),clean)
        with fitz.open(stream=native,filetype="pdf") as source,fitz.open(stream=clean,filetype="pdf") as stamped:
            self.assertNotIn("REDLINE SOURCE",source[0].get_text())
            self.assertIn("REDLINE SOURCE "+ready["source_id"],stamped[0].get_text())
            self.assertEqual(tuple(source[0].mediabox),tuple(stamped[0].mediabox))
            self.assertEqual(source[0].get_drawings(),stamped[0].get_drawings())
        annotated=self.folder/"external-notes.pdf"
        annotated.write_bytes(clean)
        expected=[]
        with fitz.open(annotated) as doc:
            page=doc[0]
            for i,xy in enumerate(((120,140),(196,270))):
                text=("Check <door> outline.\nMeasure east jamb.","Confirm β detail.")[i]
                note=page.add_text_annot(xy,text)
                center=(note.rect.tl+note.rect.br)/2
                expected.append({"text":text,"x_mm":round(center.x*25.4/72,3),"y_mm":round(center.y*25.4/72,3)})
            doc.set_metadata({**doc.metadata,"producer":"Synthetic incremental external editor"})
            doc.saveIncr()
        raw=annotated.read_bytes()
        frozen=self.snapshot()
        result=self.binary(ready["review_url"],raw)
        self.assertEqual(result["notes"],expected)
        self.assertEqual(result["source_annotation_sha256"],sha256(raw).hexdigest())
        self.assertEqual({k:v for k,v in result.items() if k in ready},ready)
        self.assertEqual(self.snapshot(),frozen)
        self.stop(server)
        self.launch()
        self.assertEqual(self.call(at+"/a101-redline?revision=1"),ready)
        self.assertEqual(self.call(ready["download_url"]),clean)
        self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        later=self.call(at+"/a101-redline?revision=2")
        self.assertNotEqual(later["source_id"],ready["source_id"])
        self.reject_pdf(later["review_url"],raw)
        before=self.snapshot()
        self.assertEqual(self.binary(ready["review_url"],raw),result)
        self.assertEqual(self.call(ready["drawing_url"]),native)
        model_now=self.call(at+"?revision=1")
        self.assertEqual((old_model["model"],old_model["policy"]),(model_now["model"],model_now["policy"]))
        self.assertEqual(self.snapshot(),before)

    def test_foreign_identical_legacy_and_unsupported_pdfs_fail_closed(self):
        self.launch()
        a,b=self.project(),self.project()
        source=self.call(a+"/a101-redline?revision=1")
        twin=self.call(b+"/a101-redline?revision=1")
        native=self.call(source["drawing_url"])
        self.assertEqual(native,self.call(twin["drawing_url"]))
        one=self.call(source["download_url"]);two=self.call(twin["download_url"])
        self.assertNotEqual(one,two)
        before=self.snapshot()
        plain=annotate(one)
        self.assertEqual(self.binary(source["review_url"],plain)["notes"][0]["text"],"Confirm <door> approach.\nCheck detail.")
        self.reject_pdf(twin["review_url"],plain)
        self.reject_pdf(twin["review_url"].replace(twin["pin"],source["pin"]),plain,409)
        self.reject_pdf(source["review_url"],annotate(native))
        self.reject_pdf(source["review_url"],one)
        for kind in ("square","freetext","rotated","multiple","pasted"):
            with self.subTest(kind=kind):
                self.reject_pdf(source["review_url"],annotate(one,kind))
        self.reject_pdf(source["review_url"],annotate(one,count=9))
        self.reject_pdf(source["review_url"],b"%PDF-1.7\n not a readable document")
        self.reject_pdf(source["review_url"],plain,content_type="application/octet-stream")
        self.reject(source["download_url"]+"&revision=1",None,422)
        self.assertEqual(self.call(source["drawing_url"]),native)
        self.assertEqual(self.snapshot(),before)
