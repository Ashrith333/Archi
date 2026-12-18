"""Reviewed raster crop: original sheet and exact pixel transform stay bound to the saved draft."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import unittest

from PIL import Image, ImageDraw

from intake import InputError
import raster_bim
from raster_bim_fixture import MEASURE, image_bytes
import test_raster_bim as existing
from test_raster_bim import enc
import test_ifc_partition_pair_import as typed_ifc

CROP = [43, 32, 523, 382]

def sheet(mode="original"):
    original=Image.open(BytesIO(image_bytes()))
    im=Image.new("L",(570,430),255)
    im.paste(original,tuple(CROP[:2]))
    d=ImageDraw.Draw(im)
    d.line((67,22,466,22), fill=0)
    for a in (67,466):
        d.line((a-3,25,a+3,19),fill=0)
    d.rectangle((50,400,200,402),fill=94)
    if mode=="outside_changed":
        d.line((400,402,420,402),fill=0)
    if mode=="annotation_inside":
        d.rectangle((145,256,170,257),fill=0)
    elif mode=="gray_inside":
        d.rectangle((145,256,170,257),fill=94)
    out=BytesIO()
    im.save(out,"PNG")
    return out.getvalue(),im.crop(tuple(CROP)).tobytes()

class RasterCropEvidence(unittest.TestCase):
    def test_explicit_crop_matches_unmodified_control_and_original_hash(self):
        raw,pixels=sheet()
        base,_,_=raster_bim.review(enc(image_bytes()),MEASURE,True)
        geometry,record,digest=raster_bim.review(enc(raw),MEASURE,True,crop=CROP)
        self.assertEqual(geometry,base)
        self.assertEqual(digest,sha256(raw).hexdigest())
        self.assertEqual(record["reviewed_crop"],{
            "crop_px":CROP,"source_width_px":570,"source_height_px":430,
            "crop_pixels_sha256":sha256(pixels).hexdigest()})
        self.assertEqual(raster_bim.provenance(record,geometry,initial=True),record)
        altered=deepcopy(record)
        altered["reviewed_crop"]["crop_px"][2]-=1
        with self.assertRaises(InputError):
            raster_bim.provenance(altered,geometry,initial=True)
        with self.assertRaises(InputError):raster_bim.inspect(enc(raw))
        with self.assertRaises(InputError):raster_bim.review(enc(raw),dict(MEASURE,depth_mm=7001),True,crop=CROP)
        with self.assertRaises(InputError):raster_bim.review(enc(raw),MEASURE,False,crop=CROP)

    def test_refuses_invalid_bounds_clipped_shell_and_in_region_marks(self):
        raw=enc(sheet()[0])
        for crop in (None,"43,32,523,382",[-1,0,500,400],
                     [False,0,500,400],[43.0,32,523,382],[0,0,570,430],
                     [43,32,523,431],[43,32,43,382],[67,52,523,382],
                     [68,53,523,382],[42,19,523,382]):
            with self.subTest(crop=crop),self.assertRaises(InputError):
                raster_bim.inspect_crop(raw,crop)
        for mode in ("annotation_inside","gray_inside"):
            with self.subTest(mode=mode),self.assertRaises(InputError):
                raster_bim.inspect_crop(enc(sheet(mode)[0]),CROP)

@unittest.skipIf(existing.ifc.q.ifcopenshell is None,"Optional IfcOpenShell unavailable")
class RasterCropHttp(unittest.TestCase):
    for name in ("setUp","req","upload","json_call","snapshot","equal_graph","invalid"):
        locals()[name]=getattr(existing.RasterBimIfc,name)

    def test_crop_is_bound_to_review_exact_source_and_saved_ifc_revision(self):
        raw,pixels=sheet()
        src=enc(raw)
        inspect="/api/raster-bim/inspect"
        review="/api/raster-bim/review"
        create="/api/projects/from-raster-bim-review"
        select={"png_base64":src,"crop_px":CROP}
        draft={**select,"measurements":MEASURE,"confirmed_hosted_doorway":True}
        before=self.snapshot()
        self.invalid("/api/raster-bim-pair/inspect", {**select,"crop_px":None})
        self.invalid(inspect,{**select,"crop_px":None})
        evidence=self.json_call(inspect,select)
        self.assertFalse(evidence["measured"])
        self.assertNotIn("model",evidence)
        offer=self.json_call(review,draft)
        self.assertEqual(offer["source_sha256"],sha256(raw).hexdigest())
        self.assertEqual(offer["evidence"]["reviewed_crop"],evidence["reviewed_crop"])
        approval={**draft,"review_token":offer["review_token"]}
        # An alternate crop independently recognizes the same millimetre model.
        other=[CROP[0]-1,*CROP[1:]]
        second=self.json_call(review,{**draft,"crop_px":other})
        self.assertEqual(second["model"],offer["model"])
        self.invalid(create,{**approval,"crop_px":other})
        self.invalid(create,{**approval,"crop_px":[67,52,523,382]})
        changed,changed_pixels=sheet("outside_changed")
        self.assertEqual(changed_pixels,pixels)
        self.invalid(create,{**approval,"png_base64":enc(changed)})
        self.invalid(create,{**approval,"reviewed_crop":evidence["reviewed_crop"]})
        self.assertEqual(before,self.snapshot())
        one=self.json_call(create,approval)
        records=one["source"]
        self.assertEqual(records["sha256"],sha256(raw).hexdigest())
        self.assertEqual(records["raster_bim"]["reviewed_crop"],evidence["reviewed_crop"])
        self.assertEqual(self.json_call(create,approval)["id"],one["id"])
        at="/api/projects/"+one["id"]
        old=self.req(at+"/export/ifc?revision=1")
        two=self.json_call(at+"/partitions/P01/doorway",{"revision":1,"delta_mm":125})
        self.assertTrue(two["policy"]["exterior_locked"])
        self.assertEqual(two["source"],records)
        self.assertEqual(self.req(at)["source"],records)
        new=self.req(at+"/export/ifc?revision=2")
        _,walls,openings=typed_ifc.IfcPartitionPairImport.readback(new)
        self.assertEqual(openings["D01"].RelatingBuildingElement.GlobalId,walls["P01"].GlobalId)
        self.assertEqual(self.upload(new)["model"]["partitions"],two["model"]["partitions"])
        self.assertEqual(self.req(at+"/export/ifc?revision=1").split(b"DATA;")[1],old.split(b"DATA;")[1])
