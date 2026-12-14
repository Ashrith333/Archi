"""Self-contained vector fixture. Raw group tags independently test the DXF writer."""
from io import BytesIO
import unittest
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import landscape, A3
from a101_layout import export_layout
from intake import InputError
from a101_layout_reader import entities

MODEL = dict(length=9000, depth=6500, thickness=200,
             openings=[dict(id="D01", wall="south", center=2750, width=900)])


def vector(ortho=False, altered=False, rotate=False, scale=50, bar=50, station=2750):
    out = BytesIO()
    c = Canvas(out, pagesize=landscape(A3), invariant=1)
    w,h = landscape(A3)
    mm = 72/25.4
    c.rect(28,28,w-56,h-56)
    c.drawString(52,h-83,"A101  Ground floor plan")
    c.drawString(52,81,"ARCHI  /  REV 5  /  A3")
    c.drawString(52,61,"1:50 at 100% print size")
    c.line(w-210,75,w-210+bar*mm,75)
    k = mm/scale
    for x,y,l,d in ((0,0,2300,200),(3200,0,5800,200),(0,6300,9000,200),
                    (0,200,200,6100),(8800,200,200,6100)):
        c.rect(125+x*k,200+y*k,l*k,d*k,fill=1)
    if altered:
        c.rect(135,234,200,50,fill=1)
    if rotate:
        c.rotate(12)
    c.drawString(260,182,"D01 / 900 clear")
    c.setDash(5,3)
    c.line(125+station*k,170,125+station*k,237+6500*k)
    if ortho:
        c.line(118,320,132+9000*k,320)
        c.drawString(52,h-118,"B–B / A302: dashed east–west cut")
    c.save()
    return out.getvalue()


class Layout(unittest.TestCase):
    def test_model_and_paper_separated(self):
        for ortho in (False,True):
            raw = export_layout(MODEL, 5, vector(ortho), orthogonal=ortho)
            rows = list(entities(raw))
            model = [(k,t) for k,t in rows if t.get(67,["0"]) == ["0"]]
            self.assertEqual(len(model),5)
            self.assertTrue(all(k=="LWPOLYLINE" and t[70]==["1"] for k,t in model))
            self.assertEqual(sorted([float(x) for x in t[10]] for _,t in model
                                    if t[8]==["ARCHI_WALL_SOUTH"]),
                             [[0,2300,2300,0],[3200,9000,9000,3200]])
            paper = [(k,t) for k,t in rows if t.get(67)==["1"]]
            vp, = [t for k,t in paper if k=="VIEWPORT" and t[69]!=["1"]]
            self.assertEqual(vp[8],["A101_VIEWPORT"])
            self.assertEqual((float(vp[12][0]),float(vp[22][0])),(4500,3250))
            self.assertAlmostEqual(float(vp[45][0])/float(vp[41][0]),50.)
            self.assertTrue(int(vp[90][0]) & 16384)
            self.assertEqual(sum(t[8]==["A101_CUT"] for k,t in paper),1+ortho)
            self.assertTrue(any(k=="TEXT" and t[1]==["D01 / 900 clear"] for k,t in paper))
            self.assertTrue(any(k=="LWPOLYLINE" and t[8]==["A101_BORDER"] for k,t in paper))

    def test_fail_closed(self):
        raw = vector()
        for m,r,pdf in [(MODEL,r,raw) for r in (None,True,0,4,6)] + [
                (dict(MODEL,window_assemblies=[{}]),5,raw),
                (dict(MODEL,schema="courtyard-ring-v1"),5,raw),
                (dict(MODEL,length=9001),5,raw),
                (dict(MODEL,openings=MODEL["openings"]*2),5,raw),
                (MODEL,5,vector(True)), (MODEL,5,vector(altered=True)),
                (MODEL,5,vector(scale=49)), (MODEL,5,vector(rotate=True)),
                (MODEL,5,vector(bar=49)), (MODEL,5,vector(station=2700)), (MODEL,5,b"invalid")]:
            with self.assertRaises(InputError):
                export_layout(m,r,pdf)
