"""Independent localhost consumed-ticket and native CAD checks for one hosted preview."""
from base64 import b64encode
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

import ezdxf
from OCP.BRepCheck import BRepCheck_Analyzer
from test_dxf import read_step, cad_box, intersections, mm3
from test_measured_l_experimental import call
import test_measured_l_v2_experimental as existing
from test_measured_l_v2_experimental import V2, snapshot

OUT=[(0,0),(10800,0),(10800,5500),(6700,5500),(6700,8500),(0,8500)]
INNER=[(200,200),(10600,200),(10600,5300),(6500,5300),(6500,8300),(200,8300)]

def source(case="ok"):
    doc=ezdxf.new("R2018")
    doc.units=4
    for layer in ("FACE_OUT","FACE_IN","PARTITIONS"):doc.layers.new(layer)
    model=doc.modelspace()
    for loop,layer in ((OUT,"FACE_OUT"),(INNER,"FACE_IN")):
        model.add_lwpolyline(loop,close=True,dxfattribs={"layer":layer})
    def box(x,y,X,Y):
        model.add_lwpolyline([(x,y),(X,y),(X,Y),(x,Y)],close=True,dxfattribs={"layer":"PARTITIONS"})
    box(200+{"miss":1,"overshoot":-1}.get(case,0),3525,7200,3675)
    box(8150,3525,10600,3675)
    box(1700,6000,2800,6150)
    if case=="junction":box(4990,3675,5140,6200)
    if case=="overlap":box(7425,3525,7550,3675)
    if case=="label":model.add_text("PLAN DIMENSION")
    if case=="unclassified":model.add_line((1200,6400),(1500,6400))
    if case=="duplicate":box(1700,6000,2800,6150)
    stream=StringIO();doc.write(stream)
    return stream.getvalue().encode("ascii")

def enc(raw):return b64encode(raw).decode("ascii")


class MeasuredLHostedReview(unittest.TestCase):
    process=existing.MeasuredLV2.process
    stop=staticmethod(existing.MeasuredLV2.stop)

    def test_exact_native_opening_and_source_bound_one_use_no_archive_changes(self):
        with TemporaryDirectory() as root:
            d=Path(root)
            p,url=self.process(d/"vault")
            def send(path,data,status=200):
                code,buf,_=call(url,V2+path,data)
                self.assertEqual(code,status,buf)
                return json.loads(buf)
            def seed(data):
                exact={"dxf_base64":enc(data),"outer_index":1,"inner_index":2,"height":2800,"slab":175}
                r=send("/review-dxf",exact)
                return send("/create",{"dxf":exact,"ticket":r["ticket"]},201)["id"]
            raw=source()
            try:
                pid=seed(raw)
                path="/p/"+pid
                q={"revision":1,"dxf_base64":enc(raw)}
                pre=snapshot(d/"vault")
                g=send(path+"/hosted-partial/inspect",q)
                self.assertEqual(g["source_sha256"],sha256(raw).hexdigest())
                self.assertEqual([x["index"] for x in g["rectangles"]],[3,4,5])
                fields=dict(q,piece_indices=[3,4],height_mm=2700,door_height_mm=2100)
                offer=send(path+"/hosted-partial/review",fields)
                self.assertFalse(offer["committed"])
                e=offer["evidence"]
                self.assertTrue(e["partial"])
                self.assertEqual(e["unresolved_rectangle_indices"],[5])
                self.assertEqual(e["native_partition"]["doorway"],{"id":"D01","center":7675,"width":950,"height":2100})
                self.assertEqual(e["expected_partition_volume_mm3"],(10400*2700-950*2100)*150)
                self.assertEqual(snapshot(d/"vault"),pre)
                apply=dict(fields,ticket=offer["ticket"])
                for variant in ({"height_mm":2701},{"piece_indices":[4,3]},{"door_height_mm":2101},
                                {"dxf_base64":enc(source("junction"))},{"revision":2}):
                    send(path+"/hosted-partial/step",{**apply,**variant},422)
                same_source=seed(raw)
                foreign_snapshot=snapshot(d/"vault")
                send("/p/"+same_source+"/hosted-partial/step",apply,422)
                self.assertEqual(snapshot(d/"vault"),foreign_snapshot)
                code,rawstep,_=call(url,V2+path+"/hosted-partial/step",apply)
                self.assertEqual(code,200,rawstep[:300])
                send(path+"/hosted-partial/step",apply,422)
                self.assertEqual(snapshot(d/"vault"),foreign_snapshot)
                self.assertEqual(send(path+"/history",None)["revisions"],[1])
                old=call(url,V2+path+"/r/1/step")[1]
                solids=read_step(rawstep,d)
                parent=read_step(old,d)
                self.assertEqual((len(solids),len(parent)),(3,2))
                self.assertTrue(all(BRepCheck_Analyzer(x,True).IsValid() for x in solids))
                for existing in parent:
                    self.assertEqual(sum(abs(intersections(s,existing)-mm3(existing))<1 for s in solids),1)
                low=cad_box(7250,3530,100,8100,3670,2000)
                above=cad_box(7250,3530,2200,8100,3670,2650)
                jamb=cad_box(7000,3530,100,7100,3670,2000)
                for sample,occupied in ((low,False),(above,True),(jamb,True)):
                    self.assertAlmostEqual(sum(intersections(x,sample) for x in solids),mm3(sample) if occupied else 0,delta=1)
                self.assertTrue(any(abs(mm3(s)-e["expected_partition_volume_mm3"])<1 for s in solids))
                errors={"miss":"Both complete wall endpoints","overshoot":"flush end faces",
                        "junction":"touches or crosses","overlap":"touches or crosses",
                        "unclassified":"Unclassified source evidence","duplicate":"Duplicate source rectangles"}
                for reason,fragment in errors.items():
                    with self.subTest(reason=reason):
                        invalid=source(reason)
                        another=seed(invalid)
                        only_r1=snapshot(d/"vault")
                        res=send("/p/"+another+"/hosted-partial/review",{**fields,"dxf_base64":enc(invalid)},422)
                        self.assertIn(fragment,res["error"])
                        self.assertEqual(snapshot(d/"vault"),only_r1)
                late=send(path+"/hosted-partial/review",fields)["ticket"]
                move={"revision":1,"partition":{"axis":"x","start_mm":430,"end_mm":1980,
                        "centerline_mm":500,"thickness_mm":120,"height_mm":2300}}
                add=send(path+"/interior/propose",move)
                send(path+"/interior/apply",{**move,"ticket":add["ticket"]},201)
                changed_head=snapshot(d/"vault")
                send(path+"/hosted-partial/step",dict(fields,ticket=late),409)
                self.assertEqual(snapshot(d/"vault"),changed_head)
                self.assertEqual(call(url,V2+path+"/r/1/step")[1],old)
                label=source("label")
                send("/inspect-dxf",{"dxf_base64":enc(label)},422)
            finally:
                self.stop(p)
