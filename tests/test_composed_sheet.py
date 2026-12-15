"""The custom sheet is a read-only, revision-pinned vector derivative."""
import unittest

import fitz

import test_orthogonal_sheet_set as baseline
RECT = baseline.RECT
from test_courtyard_workflow import CASES


def verify_pdf(raw, *, title, revision, views, stacked=False):
    with fitz.open(stream=raw, filetype="pdf") as pdf:
        assert len(pdf) == 1 and pdf.embfile_count() == 0
        page = pdf[0]
        w,h = (420,594) if stacked else (594,420)
        assert abs(page.rect.width*25.4/72-w)<.015
        assert abs(page.rect.height*25.4/72-h)<.015
        text=page.get_text()
        assert text.splitlines()[0] == title
        assert f"Saved revision R{revision} / A2 composition / Fit to sheet - not to scale" in text
        assert "source drawings refer to the original A3 sheets only" in text
        assert " ".join(text.split()).count(f"ARCHI / REV {revision} / A3") >= len(views),text
        # Ignore the title when locating repeated slot text; it is free form.
        slots="\n".join(text.splitlines()[1:])
        labels=[slots.index(f"{n+1:02d}   {key}") for n,key in enumerate(views)]
        assert labels == sorted(labels) and len(set(labels)) == len(views)
        assert len(page.get_drawings()) > 20 and not page.get_images()
        pixels=page.get_pixmap(dpi=48,alpha=False)
        assert pixels.width > 700 and pixels.height > 700
        assert min(pixels.samples) < 60


class ComposedSheet(unittest.TestCase):
    request=baseline.OrthogonalSheetSet.request
    setUp=baseline.OrthogonalSheetSet.setUp
    launch=baseline.OrthogonalSheetSet.launch
    stop=staticmethod(baseline.OrthogonalSheetSet.stop)
    call=baseline.OrthogonalSheetSet.call
    reject=baseline.OrthogonalSheetSet.reject
    snapshot=baseline.OrthogonalSheetSet.snapshot

    def test_prepared_old_revision_remains_available_and_is_read_only(self):
        self.launch()
        route="/api/projects/"+self.call("/api/projects/from-brief",{"brief":RECT})["id"]
        cat=self.call(route+"/compose-sheet?revision=1")
        self.assertEqual([v["id"] for v in cat["views"]],["A101","A301","A302","A401"])
        edit={"revision":1,"instruction":"Move D38 800 mm north"}
        proposal=self.call(route+"/chat/propose",edit)
        self.call(route+"/chat/apply",{**edit,"proposal_token":proposal["proposal_token"]})
        fixed=self.call(route+"/drawings/orthogonal/A302.pdf?revision=1")
        frozen=self.snapshot()
        params={"revision":1,"pin":cat["pin"],"title":"Combined review","views":["A302","A101","A401"],"layout":"grid"}
        path=route+"/compose-sheet.pdf"
        raw,headers=self.request(path,params)
        self.assertEqual(headers.get_content_type(),"application/pdf")
        self.assertEqual(headers["Content-Disposition"],'attachment; filename="archi-custom-sheet-r1.pdf"')
        verify_pdf(raw,title=params["title"],revision=1,views=params["views"])
        stacked={**params,"views":["A301","A101"],"title":"Stacked review","layout":"stacked"}
        verify_pdf(self.call(path,stacked),title=stacked["title"],revision=1,views=stacked["views"],stacked=True)
        for grid, title in (("grid","01   A101"),("stacked","02   A301")):
            collision={**params,"views":["A101","A301"],"title":title,"layout":grid}
            collision_pdf=self.call(path,collision)
            verify_pdf(collision_pdf,title=title,revision=1,views=collision["views"],stacked=grid=="stacked")
            with fitz.open(stream=collision_pdf,filetype="pdf") as doc:
                self.assertEqual(doc[0].get_text().splitlines().count(title),2)
        self.reject(path,{**params,"revision":2},409)
        self.reject(path,{**params,"views":["A101","A101"]},422)
        self.reject(path,{**params,"views":["A999","A101"]},422)
        self.reject(path,{**params,"title":"<svg>bad"},422)
        self.reject(path,{**params,"layout":"stacked"},422)
        self.reject(path,{**params,"revision":99},404)
        self.reject(route+"/compose-sheet",None,422)
        self.assertEqual(self.call(route+"/compose-sheet?revision=1"),{**cat,"current_revision":2})
        self.assertEqual(self.call(route+"/drawings/orthogonal/A302.pdf?revision=1"),fixed)
        self.assertEqual(self.snapshot(),frozen)

    def test_refuses_unsupported_profile_and_foreign_project_pin(self):
        self.launch()
        path="/api/projects/from-brief"
        one="/api/projects/"+self.call(path,{"brief":RECT})["id"]
        two="/api/projects/"+self.call(path,{"brief":RECT})["id"]
        cat=self.call(one+"/compose-sheet?revision=1")
        self.reject(two+"/compose-sheet.pdf",{"revision":1,"pin":cat["pin"],"title":"Other",
                    "views":["A101","A302"],"layout":"grid"},409)
        brief={"brief":CASES[0][1]}
        preview=self.call("/api/brief/preview",brief)
        pid=self.call(path,{**brief,"review_token":preview["review_token"]})["id"]
        self.reject("/api/projects/"+pid+"/compose-sheet?revision=1",None,422)
