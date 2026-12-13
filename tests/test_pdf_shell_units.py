"""Vector-PDF shell dimensions must not lose units or silently pick a value."""
import io
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import cadquery as cq
import fitz
from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfgen.canvas import Canvas

from test_dxf import read_step
import test_project_library as library

K = 72 / 25.4 / 50
METRIC = (8400, 5900, 185, 3010, 170)
IMPERIAL = (8382, 5994.4, 190.5, 3098.8, 152.4)
ROWS = {
    "declared": ("All dimensions in mm", "8,400 x 5,900", "185", "3,010", "170"),
    "explicit": ("All dimensions in mm", "8.4 x 5.9 m", "18.5 cm", "3.01 m", "17 cm"),
    "typical": ("All dimensions in mm", "8,400 x 5,900", "185 mm (typ.)", "3010 mm", "170 mm"),
    "imperial": ("All dimensions in inches", "27 ft 6 in x 19 ft 8 in", '7 1/2"', "10 ft 2 in", "6"),
}

def vector_fixture(row, exact=METRIC, *, extra=(), mark="A142 Plan"):
    """An authored vector figure and real written notes, never an Archi export."""
    units, extents, thickness, height, slab = row
    L, D, T, _, _ = exact
    raw = io.BytesIO()
    page = Canvas(raw, pagesize=landscape(A3), invariant=True)
    x,y=84,85
    page.rect(x, y, L*K, D*K)
    page.rect(x+T*K, y+T*K, (L-2*T)*K, (D-2*T)*K)
    for span, dx, dy in ((L,1,0),(D,0,1)):
        cx,cy=x-15*dy,y-15*dx
        page.line(cx,cy,cx+span*K*dx,cy+span*K*dy)
    lines=(
        mark, units, "Footprint: "+extents,
        "Exterior wall thickness = "+thickness,
        "Exterior wall height = "+height,
        "Slab thickness = "+slab,
        "Local origin: exterior southwest corner",
        "FFL = 0",
        "D17 on north wall; center 2.35 m; clear width 98 cm; clear height 2110 mm; threshold 0 mm",
        "W37 on east wall; center 3420 mm; clear width 1130 mm; clear height 1040 mm; sill 930 mm",
        *extra,
    )
    for i, line in enumerate(lines):
        page.drawString(70,785-19*i,line)
    page.save()
    payload=raw.getvalue()
    with fitz.open(stream=payload,filetype="pdf") as pdf:
        assert len(pdf)==1 and len(pdf[0].get_drawings())==4
        assert mark in pdf[0].get_text() and not pdf[0].get_images()
    return payload

class PdfShellUnits(unittest.TestCase):
    setUp=library.LocalLibraryWorkflow.setUp
    req=library.LocalLibraryWorkflow.req
    snapshot=library.LocalLibraryWorkflow.snapshot

    def upload(self, drawing):
        boundary="archi-vector-shell-unit-fixture"
        data=(f'--{boundary}\r\nContent-Disposition: form-data; name="pdf"; filename="synthetic-envelope.pdf"\r\n'
              "Content-Type: application/pdf\r\n\r\n").encode()+drawing+f"\r\n--{boundary}--\r\n".encode()
        with patch.dict(os.environ,{"STUDIO_ASTRA_VERIFY":"0"}):
            return self.req("/api/projects",data,f"multipart/form-data; boundary={boundary}")

    def verify_native(self, response, expect):
        self.assertEqual(response["revision"],1)
        model=response["model"]
        L,D,T,H,S=expect
        self.assertEqual(tuple(model[k] for k in ("length","depth","thickness","height","slab")),expect)
        self.assertEqual(model["openings"],[
            dict(id="D17",wall="north",center=2350,width=980,height=2110,base=0),
            dict(id="W37",wall="east",center=3420,width=1130,height=1040,base=930),
        ])
        def box(x,y,z,w,d,h):return cq.Solid.makeBox(w,d,h,cq.Vector(x,y,z))
        poses=[
            box(0,0,-S,L,D,S),
            box(0,0,0,L,T,H),
            box(0,D-T,0,L,T,H).cut(box(2350-490,D-T,0,980,T,2110)),
            box(0,T,0,T,D-2*T,H),
            box(L-T,T,0,T,D-2*T,H).cut(box(L-T,3420-565,930,T,1130,1040)),
        ]
        raw=self.req(f"/api/projects/{response['id']}/export/step?revision=1")
        self.assertTrue(raw.startswith(b"ISO-10303-21"))
        reopened=[cq.Shape.cast(o) for o in read_step(raw,self.folder)]
        self.assertEqual(len(reopened),5)
        def key(s):
            b=s.BoundingBox()
            return tuple(round(v,4) for v in (b.xmin,b.ymin,b.zmin,b.xmax,b.ymax,b.zmax))
        actual={key(s):s for s in reopened}
        self.assertEqual(actual.keys(),{key(s) for s in poses})
        for expected in poses:
            s=actual[key(expected)]
            self.assertTrue(s.isValid())
            self.assertAlmostEqual(s.Volume(),expected.Volume(),delta=.05)
            self.assertAlmostEqual(s.intersect(expected).Volume(),expected.Volume(),delta=.05)
        return raw

    def test_declared_metric_explicit_metric_and_imperial_reopen_exact_shell(self):
        for name in ("declared","explicit","typical","imperial"):
            with self.subTest(notation=name):
                exact=IMPERIAL if name=="imperial" else METRIC
                self.verify_native(self.upload(vector_fixture(ROWS[name],exact)),exact)

    def test_unsupported_grouped_or_conflicting_shell_quantities_never_write(self):
        baseline=self.upload(vector_fixture(ROWS["explicit"]))
        stored=self.verify_native(baseline,METRIC)
        existing=self.snapshot()
        projects=self.req("/api/projects")
        data=dict((
            ("spaced_unknown",(2,"185 cubits",())),
            ("attached_unknown",(2,"185xm",())),
            ("unicode_unknown",(2,"185 µm",())),
            ("unknown_parenthetical_unit",(2,"185 (cubits)",())),
            ("parenthetical_alternative",(2,"185 mm (or 200 mm)",())),
            ("typical_then_unlabeled_value",(2,"185 mm (typ.) and 200 mm",())),
            ("malformed_grouping",(2,"18,5 mm",())),
            ("malformed_despite_valid_duplicate",(2,"18,5 mm",("Exterior wall thickness = 185 mm",))),
            ("unsupported_despite_valid_duplicate",(2,"185xm",("Exterior wall thickness = 185 mm",))),
            ("range",(2,"185 mm to 190 mm",())),
            ("equal_unit_context_conflict",(2,"185 mm",("Exterior wall thickness = 19 cm",))),
            ("invalid_wall_height",(3,"3010 fathoms",())),
            ("invalid_slab_depth",(4,"170cmt",())),
            ("invalid_footprint",(1,"8,400 mm x 5.9 cubits",())),
        ))
        original=ROWS["explicit"]
        for name,(index,clause,extra) in data.items():
            with self.subTest(case=name):
                row=tuple(clause if i==index else text for i,text in enumerate(original))
                with self.assertRaises(HTTPError) as e:
                    self.upload(vector_fixture(row,extra=extra))
                self.assertEqual(e.exception.code,422)
                self.assertEqual(self.snapshot(),existing)
                self.assertEqual(self.req("/api/projects"),projects)
        self.assertEqual(self.req(f"/api/projects/{baseline['id']}/export/step?revision=1"),stored)
