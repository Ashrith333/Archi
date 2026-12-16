"""Image-only input to source-derived native IFC4 and a persisted editable doorway."""
from base64 import b64encode
from hashlib import sha256
from urllib.error import HTTPError
import unittest
import http.client
import json

from intake import InputError
import raster_bim
from raster_bim_fixture import MEASURE,image_bytes
import test_ifc_partition_import as ifc
import test_ifc_partition_pair_import as pair

def enc(raw):return b64encode(raw).decode()


class RasterBimEvidence(unittest.TestCase):
    def test_exact_binary_mask_calibration_and_orthogonal_rotation(self):
        raw=image_bytes()
        layout,digest=raster_bim.inspect(enc(raw))
        self.assertEqual(layout,{"width_px":480,"height_px":350,"outer_px":[24,20,424,300],
                                 "inner_px":[32,28,416,292],"traces_px":[[112,135,206,141],[244,135,336,141]]})
        self.assertEqual(digest,sha256(raw).hexdigest())
        model,evidence,_=raster_bim.review(enc(raw),MEASURE,True)
        self.assertEqual(evidence["scale"],{"numerator":25,"denominator":1})
        self.assertEqual(evidence["dimension_basis"]["plan"],"user_confirmed_independent_dimensions")
        self.assertEqual({k:model[k] for k in ("length","depth","thickness")},{"length":10000,"depth":7000,"thickness":200})
        self.assertEqual(model["partitions"],[{"id":"P01","axis":"x","start":2200,"end":7800,"centerline":4050,
            "thickness":150,"height":2800,"doorway":{"id":"D01","width":950,"height":2100,"center":5025}}])
        flipped,_,_=raster_bim.review(enc(image_bytes("rotated")),{**MEASURE,"width_mm":5600,"depth_mm":8000},True)
        self.assertEqual(flipped["partitions"][0]["axis"],"y")
        self.assertEqual(flipped["partitions"][0]["doorway"]["center"],4020)
        for mode in ("ambiguous","skew","irregular"):
            with self.subTest(mode=mode),self.assertRaises(InputError):
                raster_bim.inspect(enc(image_bytes(mode)))
        for measure,confirmed in (({**MEASURE,"depth_mm":7001},True),({},True),(MEASURE,False)):
            with self.assertRaises(InputError):raster_bim.review(enc(raw),measure,confirmed)


@unittest.skipIf(ifc.q.ifcopenshell is None,"Optional IfcOpenShell unavailable")
class RasterBimIfc(unittest.TestCase):
    for name in ("setUp","req","upload","json_call","snapshot","equal_graph"):
        locals()[name]=getattr(ifc.IfcPartitionImport,name)

    def invalid(self,path,body,status=422):
        with self.assertRaises(HTTPError) as rejected:
            self.json_call(path,body)
        self.assertEqual(rejected.exception.code,status,rejected.exception.read())

    def test_local_raster_wire_rejects_ambiguous_envelopes_without_writes(self):
        raw=json.dumps({"png_base64":enc(image_bytes())}).encode()
        port=int(self.origin.rsplit(":",1)[1])
        before=self.snapshot()
        common=[("Content-Type","application/json"),("Content-Length",str(len(raw)))]
        for extra in ((("Content-Type","application/json"),),(("Content-Length",str(len(raw))),),
                      (("Transfer-Encoding","identity"),),(("Content-Encoding","identity"),),
                      (("Origin","https://example.invalid"),)):
            with self.subTest(extra=extra):
                conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                try:
                    conn.putrequest("POST","/api/raster-bim/inspect")
                    for k,v in [*common,*extra]:conn.putheader(k,v)
                    conn.endheaders(raw)
                    response=conn.getresponse()
                    expected=403 if any(name=="Origin" for name,value in extra) else 422
                    self.assertEqual(response.status,expected,response.read())
                finally:conn.close()
        self.assertEqual(self.snapshot(),before)

    def test_typed_native_opening_stable_across_edit_reopen_and_independent_ifc_import(self):
        raw=image_bytes();body={"png_base64":enc(raw),"measurements":MEASURE,"confirmed_hosted_doorway":True}
        inspect="/api/raster-bim/inspect"; review="/api/raster-bim/review"; create="/api/projects/from-raster-bim-review"
        before=self.snapshot()
        pixels=self.json_call(inspect,{"png_base64":body["png_base64"]})
        self.assertFalse(pixels["measured"])
        self.assertNotIn("model",pixels)
        self.assertNotIn("review_token",pixels)
        self.assertEqual(pixels["source_sha256"],sha256(raw).hexdigest())
        self.invalid(review,{**body,"measurements":{}})
        self.invalid(review,{**body,"measurements":{**MEASURE,"depth_mm":7001}})
        self.invalid(inspect,{"png_base64":enc(image_bytes("skew"))})
        self.invalid(inspect,{"png_base64":enc(image_bytes("ambiguous"))})
        offer=self.json_call(review,body)
        self.assertFalse(offer["committed"])
        self.assertEqual(self.snapshot(),before)
        token=offer["review_token"]
        self.invalid(create,{**body,"measurements":{**MEASURE,"doorway_height_mm":2125},"review_token":token})
        self.invalid(create,{**body,"png_base64":enc(image_bytes("irregular")),"review_token":token})
        self.assertEqual(self.snapshot(),before)
        one=self.json_call(create,{**body,"review_token":token})
        self.assertEqual(one["revision"],1)
        self.assertIs(one["policy"]["exterior_locked"],True)
        self.assertEqual(one["source"]["kind"],"raster")
        self.assertEqual(one["source"]["sha256"],sha256(raw).hexdigest())
        self.assertEqual(one["source"]["raster_bim"]["layout"],pixels["layout"])
        self.assertEqual(self.json_call(create,{**body,"review_token":token})["id"],one["id"])
        at="/api/projects/"+one["id"]
        pinned={v:self.req(at+v) for v in ("/export/step?revision=1","/drawings/orthogonal/A101.pdf?revision=1",
                                         "/export/ifc?revision=1")}
        readback=pair.IfcPartitionPairImport.readback
        f,walls,rels=readback(pinned["/export/ifc?revision=1"])
        self.assertEqual(f.schema,"IFC4"); self.assertEqual(len(f.by_type("IfcWall")),5)
        self.assertEqual(set(walls),{"P01"}); self.assertEqual(set(rels),{"D01"})
        self.assertEqual(rels["D01"].RelatingBuildingElement.GlobalId,walls["P01"].GlobalId)
        self.assertEqual(rels["D01"].RelatedOpeningElement.is_a(),"IfcOpeningElement")
        two=self.json_call(at+"/partitions/P01/doorway",{"revision":1,"delta_mm":125})
        self.assertEqual(two["revision"],2)
        self.assertTrue(two["policy"]["exterior_locked"])
        self.assertEqual(two["source"],one["source"])
        self.assertEqual(two["model"]["partitions"][0]["doorway"]["center"],5150)
        self.assertEqual(self.req(at)["id"],one["id"]); self.assertEqual(self.req(at)["revision"],2)
        edited=self.req(at+"/export/ifc?revision=2")
        _,moved_walls,moved_rels=readback(edited)
        self.assertEqual(moved_walls["P01"].GlobalId,walls["P01"].GlobalId)
        self.assertEqual(moved_rels["D01"].RelatedOpeningElement.GlobalId,rels["D01"].RelatedOpeningElement.GlobalId)
        reopened=self.upload(edited)
        self.assertEqual(reopened["source"]["kind"],"ifc")
        self.assertTrue(reopened["policy"]["exterior_locked"])
        self.equal_graph(reopened["model"]["partitions"],two["model"]["partitions"])
        self.assertEqual(reopened["source"]["ifc"]["partition_global_ids"],{"P01":walls["P01"].GlobalId})
        self.assertEqual(reopened["source"]["ifc"]["partition_opening_global_ids"],
                         {"D01":rels["D01"].RelatedOpeningElement.GlobalId})
        for key,original in pinned.items():
            restored=self.req(at+key)
            if "ifc" in key:
                # Existing IFC writer changes only export-time header metadata.
                self.assertEqual(restored.split(b"DATA;\n",1)[1],original.split(b"DATA;\n",1)[1])
            else:self.assertEqual(restored,original)
        self.invalid(at+"/partitions/P01/doorway",{"revision":1,"delta_mm":125},409)
