"""Read actual saved rectangular V4 and courtyard sheets through the public route."""
from urllib.request import urlopen
import unittest

import fitz
from a101_layout_reader import entities
import test_dxf_tee_divider as tee
import test_courtyard_workflow as courtyard


class SheetDownload(unittest.TestCase):
    setUp=tee.TeeDividerQA.setUp
    req=tee.TeeDividerQA.req
    upload=tee.TeeDividerQA.upload
    snapshot=tee.TeeDividerQA.snapshot
    rejected=tee.TeeDividerQA.rejected

    def verify(self, at, sheet, revision, orthogonal=False):
        prefix="/drawings/orthogonal/" if orthogonal else "/drawings/"
        query="?revision="+str(revision)
        gallery=self.req(at+prefix[:-1]+query)[1]
        idx=[s["id"] for s in gallery["sheets"]].index(sheet)
        raw=self.req(gallery["download_url"])[1]
        with urlopen(self.origin+at+prefix+sheet+".pdf"+query,timeout=120) as r:
            self.assertEqual(r.headers.get_content_type(),"application/pdf")
            self.assertEqual(r.headers["Content-Disposition"],f'attachment; filename="archi-{sheet}-r{revision}.pdf"')
            self.assertEqual(r.headers["Cache-Control"],"no-store")
            data=r.read()
        with fitz.open(stream=raw,filetype="pdf") as src, fitz.open(stream=data,filetype="pdf") as doc:
            self.assertEqual(len(doc),1)
            self.assertEqual(doc[0].get_images(),[])
            self.assertEqual(doc[0].get_text(),src[idx].get_text())
            self.assertEqual(doc[0].get_pixmap().samples,src[idx].get_pixmap().samples)
            self.assertIn("REV "+str(revision),doc[0].get_text())
            self.assertAlmostEqual(doc[0].rect.width*25.4/72,420,delta=.01)
            self.assertAlmostEqual(doc[0].rect.height*25.4/72,297,delta=.01)
            return doc[0].get_pixmap().digest

    def test_pinned_villa(self):
        at="/api/projects/"+self.upload(tee.original_tee())["id"]
        ask=dict(instruction=tee.MOVE,revision=1)
        review=self.req(at+"/chat/propose",ask)[1]
        status,_=self.req(at+"/chat/apply",dict(ask,proposal_token=review["proposal_token"]))
        self.assertEqual(status,201)
        before=self.snapshot()
        self.assertNotEqual(self.verify(at,"A101",1),self.verify(at,"A101",2))
        self.verify(at,"A302",2,True)
        for n,center,variant in ((1,4450,""),(2,4750,""),(2,4750,"orthogonal/")):
            url=self.origin+at+f"/drawings/{variant}A101.dxf?revision={n}"
            with urlopen(url,timeout=120) as r:
                self.assertEqual(r.headers.get_content_type(),"application/dxf")
                suffix="-orthogonal" if variant else ""
                filename=f"archi-A101-r{n}{suffix}-a3-layout.dxf"
                self.assertEqual(r.headers["Content-Disposition"],f'attachment; filename="{filename}"')
                self.assertEqual(r.headers["Cache-Control"],"no-store")
                rows=list(entities(r.read()))
            spans=sorted((min(map(float,t[20])),max(map(float,t[20]))) for kind,t in rows
                         if t[8]==["ARCHI_PARTITION_P18"] and kind=="LWPOLYLINE")
            self.assertEqual(spans,[(2660,center-400),(center+400,5800)])
            self.assertEqual(sum(t[8]==["A101_CUT"] for _,t in rows),2 if variant else 1)
            self.assertIn(f"ARCHI / REV {n} / A3",[" ".join(t[1][0].split()) for k,t in rows if k=="TEXT"])
        for suffix,status in (("A101.dxf",422),("A101.dxf?revision=3",404),
                              ("A101.dxf?revision=1&revision=2",422),("A101.dxf?revision=2&layers=west",422),
                              ("orthogonal/A302.dxf?revision=2",404),("A101.pdf.dxf?revision=1",404),
                              ("A101.pdf",422),("A101.pdf?revision=1&revision=2",422),
                              ("A101.pdf?revision=2&layers=west",422),("A101.pdf?revision=3",404),
                              ("A302.pdf?revision=2",404),("A402.pdf?revision=2",404),
                              ("A101.pdf.pdf?revision=1",404),("C101.pdf?revision=1",404)):
            self.rejected(at+"/drawings/"+suffix,None,status)
        self.assertEqual(before,self.snapshot())

    def test_court(self):
        brief=courtyard.CASES[0][1]
        initial=self.snapshot()
        self.rejected("/api/projects/from-brief",dict(brief=brief),422)
        status,review=self.req("/api/brief/preview",dict(brief=brief))
        self.assertEqual(status,200)
        self.assertEqual(review["kind"],"courtyard_review")
        self.assertEqual(review["model"]["schema"],"courtyard-ring-v1")
        self.assertEqual(initial,self.snapshot())
        approval=dict(brief=brief,review_token=review["review_token"])
        status,project=self.req("/api/projects/from-brief",approval)
        self.assertEqual(status,201)
        self.assertEqual(project["revision"],1)
        self.assertEqual(project["model"],review["model"])
        before=self.snapshot()
        self.verify("/api/projects/"+project["id"],"C101",1)
        for sid in ("C101","A101"):
            self.rejected("/api/projects/"+project["id"]+"/drawings/"+sid+".dxf?revision=1",None,404)
        self.assertEqual(before,self.snapshot())
