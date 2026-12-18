"""Loopback tests: an annotation inventory never authorizes model creation."""
from base64 import b64encode
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

import ezdxf

from test_measured_l_hosted_review import source
from test_measured_l_experimental import call
import test_measured_l_v2_experimental as existing
from test_measured_l_v2_experimental import V2, snapshot


def drawing(case="plain"):
    doc=ezdxf.read(StringIO(source().decode("ascii")))
    # Exact centimetres instead of changing effective scale.
    doc.units=0 if case=="units" else 5
    from ezdxf.math import Matrix44
    for e in doc.modelspace():
        e.transform(Matrix44.scale(.1,.1,1))
    notes=doc.layers.new("ANNOT-FIELD")
    m=doc.modelspace()
    if case=="hidden":
        notes.off()
    if case=="mixed":
        m.add_line((20,20),(50,50),dxfattribs={"layer":notes.dxf.name})
    if case=="mtext":
        m.add_mtext("ROOM A",dxfattribs={"layer":notes.dxf.name})
    if case=="block":
        b=doc.blocks.new("MARK")
        b.add_line((0,0),(1,0))
        m.add_blockref("MARK",(1,1),dxfattribs={"layer":notes.dxf.name})
    if case=="separate":
        m.add_text("ANOTHER",dxfattribs={"layer":"0"})
    if case=="dims":
        m.new_entity("DIMENSION",dxfattribs={"layer":notes.dxf.name})
    if case=="missing":
        notes.dxf.name="OTHER"
    else:
        m.add_text("ROOM A" if case!="markup" else r"ROOM %%d A",dxfattribs={"layer":notes.dxf.name,"insert":(200000,30,0) if case=="far" else (25,30,0),"height":2.5})
    f=StringIO();doc.write(f)
    return f.getvalue().encode("ascii")


class LAnnotationEvidence(unittest.TestCase):
    process=existing.MeasuredLV2.process
    stop=staticmethod(existing.MeasuredLV2.stop)

    def test_original_is_diagnosed_not_authorized_and_other_sources_are_refused(self):
        with TemporaryDirectory() as root:
            path=Path(root)/"vault"
            p,url=self.process(path)
            initial=snapshot(path)
            try:
                def post(route,raw,**extra):
                    return call(url,V2+route,{"dxf_base64":b64encode(raw).decode(),**extra})
                def annotate(raw,layer="ANNOT-FIELD"):
                    return post("/check-dxf-annotation-layer",raw,annotation_layer=layer)
                original=drawing()
                status,buf,_=annotate(original)
                self.assertEqual(status,200,buf)
                a=json.loads(buf)
                self.assertEqual(a["original_sha256"],sha256(original).hexdigest())
                self.assertEqual(a["source_length_unit"],"cm")
                self.assertEqual(a["linework_count"],5)
                self.assertEqual(a["annotation_count"],1)
                self.assertEqual(a["inventory"]["entities"][0]["index"],6)
                self.assertFalse(a["committed"])
                self.assertFalse(a["geometry_review_available"])
                self.assertNotIn(b"ROOM A",buf)
                self.assertEqual(annotate(original)[1],buf)
                self.assertEqual(post("/inspect-dxf",original)[0],422)
                self.assertEqual(post("/review-dxf",original,outer_index=1,inner_index=2,height=2800,slab=175)[0],422)
                derivative=source()
                self.assertEqual(post("/inspect-dxf",derivative)[0],200)
                for case in ("hidden","mixed","mtext","block","separate","dims","units","missing","markup","far"):
                    with self.subTest(case=case):
                        self.assertEqual(annotate(drawing(case))[0],422)
                self.assertEqual(annotate(original,"annot-field")[0],422)
                changed=original.replace(b"ROOM A",b"ROOM B")
                b=json.loads(annotate(changed)[1])
                self.assertNotEqual(a["original_sha256"],b["original_sha256"])
                self.assertNotEqual(a["inventory_sha256"],b["inventory_sha256"])
                self.assertEqual(snapshot(path),initial)
            finally:
                self.stop(p)
