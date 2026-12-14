"""Independently authored ordinary U DXF and exact sealed native handoff."""
from base64 import b64encode
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import ezdxf
from intake import InputError
from u_dxf_picker import inspect_drawing
from test_dxf import read_step
import test_ifc as occ
from test_measured_l_experimental import call
import test_measured_l_v2_experimental as lv
import test_measured_u_patio_experimental as u

P,Q=u.OUTER,u.INNER

COMMENT=b"Independent U drawing witness only"

def source(kind="normal"):
    doc=ezdxf.new("R2018");doc.units=0 if kind=="no-unit" else 5
    names=("Independent outside","Independent inside","Reference only","Other outside","Other inside","Duplicate")
    for name in names:doc.layers.new(name)
    s=doc.modelspace()
    outer=P if kind!="cross" else [(0,0),(9000,0),(9000,9000),(4000,9000),(4000,-1000),(2500,-1000),(2500,9000),(0,9000)]
    def add(p,layer,closed=True):
        s.add_lwpolyline([(x/10,y/10) for x,y in p],close=closed,dxfattribs={"layer":layer})
    add(outer,names[0],kind!="open")
    s.add_line((2500,3),(2510,5),dxfattribs={"layer":names[2]})
    add(Q[::-1],names[1])
    add([(x+32000,y) for x,y in P],names[3])
    add([(x+32000,y) for x,y in Q],names[4])
    if kind=="duplicate":add(P[::-1],names[5])
    if kind=="hidden":doc.layers.get(names[2]).off()
    if kind=="frozen":doc.layers.get(names[2]).freeze()
    if kind=="block":
        b=doc.blocks.new("Denied custom block")
        b.add_line((0,0),(1,1))
        s.add_blockref(b.name,(0,0))
    text=StringIO();doc.write(text)
    raw=text.getvalue().replace("  0\nEOF","999\n"+COMMENT.decode()+"\n  0\nEOF").encode()
    if kind=="sub-float":
        assert raw.count(b"\n1442.5\n")==2
        raw=raw.replace(b"\n1442.5\n",b"\n1442.50000000000000000000001\n")
    return raw

def independent(raw):
    d=ezdxf.read(StringIO(raw.decode("ascii")))
    assert d.units==5
    free={p.dxf.layer:p for p in d.modelspace().query("LWPOLYLINE")}
    xyz=lambda n:{(int(Decimal(str(x))*10),int(Decimal(str(y))*10)) for x,y in free[n].get_points("xy")}
    return xyz("Independent outside"),xyz("Independent inside")


class MeasuredUDxfPicker(unittest.TestCase):
    process=lv.MeasuredLV2.process
    stop=staticmethod(lv.MeasuredLV2.stop)

    def test_selected_centimetre_contours_seal_exact_geometry_and_keep_existing_edit_scope(self):
        raw=source()
        parsed=inspect_drawing(raw)
        self.assertEqual(parsed["source_length_unit"],"cm")
        self.assertEqual([r["index"] for r in parsed["contours"]],[1,3,4,5])
        self.assertEqual(tuple(set(map(tuple,r["points_mm"])) for r in parsed["contours"][:2]),independent(raw))
        for kind in ("hidden","frozen","block","no-unit"):
            with self.assertRaises(InputError):
                inspect_drawing(source(kind))
        for kind in ("duplicate","cross","open","sub-float"):
            self.assertEqual([r["index"] for r in inspect_drawing(source(kind))["contours"]],[3,4,5])
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=root/"owned"
            proc,origin=self.process(store)
            def get(route,body=None,expected=200):
                code,data,headers=call(origin,route,body)
                self.assertEqual(code,expected,data[:220])
                return data
            def doc(route,body=None,expected=200):return json.loads(get(route,body,expected))
            old=doc(u.U+"/review",u.MEASURED)
            old=doc(u.U+"/create",{"measurements":u.MEASURED,"ticket":old["ticket"]},201)
            legacy=u.U+"/p/"+old["id"]
            old_step=get(legacy+"/r/1/step")
            before=lv.snapshot(store)
            chosen={"dxf_base64":b64encode(raw).decode(),"outer_index":1,"inner_index":3,"height":3050,"slab":190}
            review=doc(u.U+"/review-dxf",chosen)
            tx={"dxf":chosen,"ticket":review["ticket"]}
            changed=raw.replace(COMMENT,b"Independent U drawing metadata only")
            self.assertNotEqual(changed,raw)
            for updates in ({"dxf_base64":b64encode(changed).decode()},{"outer_index":4,"inner_index":5},{"height":3051}):
                doc(u.U+"/create",{"dxf":{**chosen,**updates},"ticket":review["ticket"]},422)
            doc(u.U+"/cancel",tx)
            doc(u.U+"/create",tx,422)
            self.assertEqual(lv.snapshot(store),before)
            review=doc(u.U+"/review-dxf",chosen)
            save=doc(u.U+"/create",{"dxf":chosen,"ticket":review["ticket"]},201)
            at=u.U+"/p/"+save["id"]
            self.assertEqual(save["dxf_source"]["source_sha256"],sha256(raw).hexdigest())
            stored=(store/(save["id"]+".r1.json")).read_bytes()
            self.assertNotIn(COMMENT,stored)
            self.assertNotIn(b64encode(raw),stored)
            r1=get(at+"/r/1/step"); dxf=get(at+"/r/1/plan-dxf")
            self.assertEqual(get(legacy+"/r/1/step"),old_step)
            solids=sorted(read_step(r1,root),key=occ.volume)
            self.assertEqual(len(solids),2)
            self.assertAlmostEqual(occ.volume(solids[0]),20492678000,delta=.05)
            self.assertAlmostEqual(occ.volume(solids[1]),36459700000,delta=.05)
            plan=ezdxf.read(StringIO(dxf.decode()))
            self.assertEqual((plan.units,len(plan.modelspace())),(4,2))
            for e,points in zip(plan.modelspace(),(P,Q)):
                self.assertTrue(e.closed)
                self.assertEqual(set(e.get_points("xy")),{(x-365,y+780) for x,y in points})
            part={"axis":"x","start_mm":9300,"end_mm":13000,"centerline_mm":7000,
                  "thickness_mm":181,"height_mm":2350}
            pending={"revision":1,"partition":part}
            proposal=doc(at+"/interior/propose",pending)
            self.assertEqual(proposal["review"]["dxf_source"],save["dxf_source"])
            new=doc(at+"/interior/apply",{**pending,"ticket":proposal["ticket"]},201)
            self.assertEqual((new["id"],new["revision"],new["exterior_locked"]),(save["id"],2,True))
            self.assertEqual(new["dxf_source"],save["dxf_source"])
            r2=get(at+"/r/2/step")
            self.assertEqual(len(read_step(r2,root)),3)
            after=lv.snapshot(store)
            self.assertTrue(all(after[k]==v for k,v in before.items()))
            self.stop(proc)
            _,origin=self.process(store)
            self.assertEqual((get(at+"/r/1/step"),get(at+"/r/1/plan-dxf"),get(at+"/r/2/step")),(r1,dxf,r2))
            self.assertEqual(lv.snapshot(store),after)
