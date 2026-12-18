"""Exact black/white bilevel PNG is an encoding change, not a new geometry profile."""
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import struct
import unittest
from zlib import crc32

from PIL import Image, ImageDraw

from intake import InputError
import raster_bim
import raster_bim_pair
from raster_bim_fixture import image_bytes, MEASURE
from raster_pair_fixture import img, M, G


def bilevel(raw):
    with Image.open(BytesIO(raw)) as im:
        assert {a for _,a in im.convert("L").getcolors(2)} == {0,255}
        f=BytesIO()
        im.convert("1",dither=Image.Dither.NONE).save(f,format="PNG")
    encoded=f.getvalue()
    assert tuple(encoded[24:26])==(1,0)
    return encoded


def encode(raw):
    return b64encode(raw).decode()


class RasterBilevelTests(unittest.TestCase):
    def test_single_and_pair_same_pixel_evidence_and_physical_graph(self):
        for profile,source,measure,confirmed in (
                (raster_bim,image_bytes(),MEASURE,True),
                (raster_bim_pair,b64decode(img()),M,G)):
            with self.subTest(profile=profile.__name__):
                packed=bilevel(source)
                original=profile.review(encode(source),measure,confirmed)
                nonbytes=profile.review(encode(packed),measure,confirmed)
                self.assertEqual(nonbytes[:2],original[:2])
                self.assertEqual(nonbytes[2],sha256(packed).hexdigest())
                self.assertNotEqual(nonbytes[2],original[2])
                with self.assertRaisesRegex(InputError,"scale"):
                    profile.review(encode(packed),{**measure,"depth_mm":measure["depth_mm"]+1},confirmed)
                with self.assertRaises(InputError):
                    profile.review(encode(packed),measure,False)

    def test_no_acceptance_of_palette_extra_marks_or_unproven_geometry(self):
        raw=bilevel(image_bytes())
        data=b"\0\0"
        chunk=struct.pack(">I",len(data))+b"tRNS"+data+struct.pack(">I",crc32(b"tRNS"+data))
        with self.assertRaises(InputError): raster_bim.inspect(encode(raw[:33]+chunk+raw[33:]))
        with self.assertRaises(InputError): raster_bim.inspect(encode(bilevel(image_bytes("ambiguous"))))
        with self.assertRaises(InputError): raster_bim_pair.inspect(encode(bilevel(b64decode(img("touches_shell")))))
        with Image.open(BytesIO(raw)) as im:
            f=BytesIO()
            im.convert("P").save(f,format="PNG",bits=1)
            with self.assertRaises(InputError): raster_bim.inspect(encode(f.getvalue()))
        with Image.open(BytesIO(raw)) as im:
            gray=im.convert("L")
            ImageDraw.Draw(gray).rectangle((40,40,44,44),128)
            f=BytesIO();gray.save(f,format="PNG")
            with self.assertRaises(InputError): raster_bim.inspect(encode(f.getvalue()))
