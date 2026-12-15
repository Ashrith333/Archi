"""Local HTTP handoff: selected archival pages remain identical at print scale."""
import unittest
import fitz

import test_orthogonal_sheet_set as orthogonal

RECT=orthogonal.RECT
from test_courtyard_workflow import CASES


class SheetRevisionPair(unittest.TestCase):
    request=orthogonal.OrthogonalSheetSet.request
    setUp=orthogonal.OrthogonalSheetSet.setUp
    launch=orthogonal.OrthogonalSheetSet.launch
    stop=staticmethod(orthogonal.OrthogonalSheetSet.stop)
    call=orthogonal.OrthogonalSheetSet.call
    reject=orthogonal.OrthogonalSheetSet.reject
    snapshot=orthogonal.OrthogonalSheetSet.snapshot

    def known_revisions(self):
        route="/api/projects/"+self.call("/api/projects/from-brief",{"brief":RECT})["id"]
        edit={"revision":1,"instruction":"Move D38 800 mm north"}
        propose=self.call(route+"/chat/propose",edit)
        self.assertEqual(self.call(route+"/chat/apply",{**edit,"proposal_token":propose["proposal_token"]})["revision"],2)
        context=dict(approach_side="north",approach_basis="user_confirmed",occupants=4,measurement_basis="concept")
        self.assertEqual(self.call(route+"/context",{"revision":2,"context":context})["revision"],3)
        return route

    def check_pair(self,route,sheet,before,after):
        query=f"?from_revision={before}&to_revision={after}"
        raw,headers=self.request(f"{route}/compare-sheet/{sheet}.pdf"+query)
        self.assertEqual(headers.get_content_type(),"application/pdf")
        self.assertEqual(headers["Content-Disposition"],
                         f'attachment; filename="archi-{sheet}-r{before}-to-r{after}.pdf"')
        ordinary=f"{route}/drawings"+("/orthogonal" if sheet=="A302" else "")
        with fitz.open(stream=raw,filetype="pdf") as merged:
            self.assertEqual(len(merged),2)
            self.assertEqual(merged.embfile_count(),0)
            self.assertEqual(merged.get_toc(),[[1,f"From · R{before} · {sheet}",1],
                                              [1,f"To · R{after} · {sheet}",2]])
            for index,rev in enumerate((before,after)):
                get=self.call(f"{ordinary}/{sheet}.pdf?revision={rev}")
                with fitz.open(stream=get,filetype="pdf") as original:
                    want,seen=original[0],merged[index]
                    self.assertEqual(seen.rect,want.rect)
                    self.assertAlmostEqual(seen.rect.width*25.4/72,420,delta=.01)
                    self.assertAlmostEqual(seen.rect.height*25.4/72,297,delta=.01)
                    self.assertEqual(seen.read_contents(),want.read_contents())
                    self.assertEqual(seen.get_text(),want.get_text())
                    self.assertFalse(seen.get_images())
                    self.assertTrue(seen.get_drawings())
                    self.assertIn(f"REV {rev} / A3"," ".join(seen.get_text().split()))
                    self.assertEqual(seen.get_pixmap(dpi=96).samples,want.get_pixmap(dpi=96).samples)
        return raw

    def test_archived_pair_in_both_orders_and_same_view_sheet_families(self):
        self.launch()
        route=self.known_revisions()
        before=self.snapshot()
        self.assertNotEqual(self.check_pair(route,"A101",1,2),self.check_pair(route,"A101",2,1))
        for sheet in ("A301","A302","A401"):
            self.check_pair(route,sheet,1,2)
        self.assertEqual(self.call(route)["revision"],3)
        self.assertEqual([r["revision"] for r in self.call(route+"/history")["revisions"]],[3,2,1])
        self.assertEqual(self.snapshot(),before)

    def test_refuse_same_missing_foreign_layers_unsupported_and_facade_changed(self):
        self.launch()
        route=self.known_revisions()
        a=route+"/compare-sheet"
        before=self.snapshot()
        for query,code in (("?from_revision=1&to_revision=1",422),
                           ("?from_revision=2&to_revision=99",404),
                           ("?from_revision=1&to_revision=2&layers=east",422),
                           ("?from_revision=1&from_revision=2",422),
                           ("?from_revision=1",422)):
            self.reject(a+"/A101.pdf"+query,None,code)
        self.reject(a+"/A201.pdf?from_revision=1&to_revision=2",None,404)
        self.reject(a+"/A401.pdf?from_revision=2&to_revision=3",None,422)
        self.check_pair(route,"A101",2,3)
        self.assertEqual(self.snapshot(),before)

        brief={"brief":CASES[0][1]}
        preview=self.call("/api/brief/preview",brief)
        project=self.call("/api/projects/from-brief",{**brief,"review_token":preview["review_token"]})
        court="/api/projects/"+project["id"]
        ctx=dict(approach_side=None,approach_basis="unknown",occupants=4,measurement_basis="concept")
        self.assertEqual(self.call(court+"/context",{"revision":1,"context":ctx})["revision"],2)
        snap=self.snapshot()
        self.reject(court+"/compare-sheet/A101.pdf?from_revision=1&to_revision=2",None,422)
        self.assertEqual(self.snapshot(),snap)
