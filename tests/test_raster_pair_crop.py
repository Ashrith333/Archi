"""Explicit regions for the existing perpendicular two-partition profile."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import unittest

from PIL import Image
from intake import InputError
import raster_bim_pair as engine
import test_raster_bim as existing
from raster_pair_crop_fixture import C,G,M,encoded,fixture

class RasterPairCrop(unittest.TestCase):
    def test_asymmetric_annotated_sheet_keeps_original_and_both_gaps(self):
        png=fixture()
        layout,gaps,source,region=engine.inspect_crop(encoded(),C)
        self.assertEqual(gaps,G)
        self.assertEqual(source,sha256(png).hexdigest())
        with Image.open(BytesIO(png)) as im:
            crop=im.crop(tuple(C)).convert("L").tobytes()
        self.assertEqual(region,dict(crop_px=C,source_width_px=280,source_height_px=240,
                                     crop_pixels_sha256=sha256(crop).hexdigest()))
        model,evidence,digest=engine.review(encoded(),M,G,crop=C)
        self.assertEqual((layout,region,source),(evidence["layout"],evidence["reviewed_crop"],digest))
        self.assertEqual([(p["id"],p["doorway"]["id"]) for p in model["partitions"]],[("P01","D01"),("P02","D02")])
        self.assertEqual(engine.provenance(evidence,model,initial=True),evidence)
        forged=deepcopy(evidence);forged["reviewed_crop"]["crop_px"][2]-=1
        with self.assertRaises(InputError):engine.provenance(forged,model)
        with self.assertRaises(InputError):engine.inspect(encoded())

    def test_clipped_ambiguous_gray_or_incorrect_confirmation_refused(self):
        for case,crop in [("ok",[44,39,235,203]),("extra",C),("gray",C),("ok",None),("ok",[0,0,280,240])]:
            with self.subTest(case=case,crop=crop),self.assertRaises(InputError):
                engine.inspect_crop(encoded(case),crop)
        for wrong in [G[::-1],[G[0],G[0]],[[1,2,3,4],G[1]]]:
            with self.subTest(wrong=wrong),self.assertRaises(InputError):
                engine.review(encoded(),M,wrong,crop=C)

class RasterPairCropHttp(unittest.TestCase):
    for name in ("setUp","req","json_call","snapshot","invalid"):
        locals()[name]=getattr(existing.RasterBimIfc,name)

    def test_signed_review_refuses_changed_region_outside_note_and_gap(self):
        st=self.snapshot()
        url="/api/raster-bim-pair/"
        create="/api/projects/from-raster-bim-pair-review"
        draft=dict(png_base64=encoded(),crop_px=C,measurements=M,confirmed_gaps_px=G)
        self.invalid(url+"inspect",{"png_base64":encoded(),"crop_px":None})
        first=self.json_call(url+"review",draft)
        self.assertFalse(first["committed"])
        alt=[C[0],C[1],C[2]+1,C[3]]
        self.assertEqual(first["model"],self.json_call(url+"review",{**draft,"crop_px":alt})["model"])
        approved={**draft,"review_token":first["review_token"]}
        for changes in ({"crop_px":alt},{"png_base64":encoded("other_note")},{"confirmed_gaps_px":G[::-1]}):
            self.invalid(create,{**approved,**changes})
        self.assertEqual(st,self.snapshot())
        self.assertEqual(self.json_call(create,approved)["source"]["raster_bim"],first["evidence"])
