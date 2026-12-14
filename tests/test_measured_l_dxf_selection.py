"""Tests of explicit visible DXF selection in the separate measured L workspace."""
from base64 import b64encode
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import ezdxf
from intake import InputError
from l_dxf_picker import inspect_drawing, recover
from test_measured_l_experimental import APP, PREFIX, call

OUT = [(-64,23.5),(955,23.5),(955,414.5),(601,414.5),(601,741.5),(-64,741.5)]
INNER = [(-46,723.5),(583,723.5),(583,396.5),(937,396.5),(937,41.5),(-46,41.5)]
MARKER = b"Independent synthetic drafting source"

def source(*, hidden=False, unitless=False):
    doc=ezdxf.new("R2018")
    doc.units=0 if unitless else 5
    outer=doc.layers.new("Measured exterior")
    doc.layers.new("Measured interior")
    msp=doc.modelspace()
    msp.add_lwpolyline(OUT,close=True,dxfattribs={"layer":"Measured exterior"})
    msp.add_lwpolyline(INNER,close=True,dxfattribs={"layer":"Measured interior"})
    if hidden:
        outer.off()
    stream=StringIO()
    doc.write(stream)
    raw=stream.getvalue().encode("ascii")
    out=raw.replace(b"  0\nEOF", b"999\n"+MARKER+b"\n  0\nEOF")
    assert MARKER in out
    return out

def choose(raw):
    return {"dxf_base64":b64encode(raw).decode(),"outer_index":1,"inner_index":2,"height":2810,"slab":150}

class MeasuredLDxfSelection(unittest.TestCase):
    def test_visible_exact_unit_conversion_no_fractional_snap(self):
        raw=source()
        info=inspect_drawing(raw)
        self.assertEqual(info["source_length_unit"],"cm")
        self.assertEqual([c["index"] for c in info["contours"]],[1,2])
        normalized,receipt=recover(choose(raw))
        self.assertEqual(normalized["thickness"],180)
        self.assertEqual(set(map(tuple,normalized["outer"])),{(int(x*10),int(y*10)) for x,y in OUT})
        self.assertEqual(set(map(tuple,normalized["inner"])),{(int(x*10),int(y*10)) for x,y in INNER})
        self.assertEqual(receipt["source_sha256"],sha256(raw).hexdigest())
        with self.assertRaisesRegex(InputError,"Turn on and thaw"):
            inspect_drawing(source(hidden=True))
        with self.assertRaisesRegex(InputError,"units are not inferred"):
            inspect_drawing(source(unitless=True))
        fractional=raw.replace(b"\n955.0\n",b"\n955.0000000000000000000000000001\n")
        self.assertNotEqual(fractional,raw)
        with self.assertRaisesRegex(InputError,"eligible contours"):
            recover(choose(fractional))

    def test_signed_dxf_binding_and_no_raw_source_persistence(self):
        with TemporaryDirectory() as tmp:
            store=Path(tmp)/"measured"
            p=subprocess.Popen([sys.executable,str(APP),"--data",str(store)],stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL,text=True)
            try:
                origin=p.stdout.readline().strip()
                self.assertTrue(origin.startswith("http://127.0.0.1:"),origin)
                raw=source()
                selected=choose(raw)
                code,raw_review,_=call(origin,PREFIX+"/review-dxf",selected)
                self.assertEqual(code,200)
                review=json.loads(raw_review)
                self.assertEqual(len(list(store.iterdir())),1)
                ticket=review["ticket"]
                with_comment=raw.replace(MARKER,b"Changed comment same measured geometry")
                for edited in (choose(with_comment),{**selected,"height":2811},{**selected,"outer_index":2}):
                    self.assertEqual(call(origin,PREFIX+"/create",{"dxf":edited,"ticket":ticket})[0],422)
                self.assertEqual(len(list(store.iterdir())),1)
                code,raw_saved,_=call(origin,PREFIX+"/create",{"dxf":selected,"ticket":ticket})
                self.assertEqual(code,201)
                rec=json.loads(raw_saved)
                self.assertEqual(rec["dxf_source"]["source_sha256"],sha256(raw).hexdigest())
                self.assertEqual(rec["measurements"],review["review"]["measurements"])
                pid=rec["id"]
                stored=(store/(pid+".json")).read_bytes()
                self.assertNotIn(MARKER,stored)
                self.assertNotIn(b"dxf_base64",stored)
                self.assertEqual(json.loads(call(origin,PREFIX+"/p/"+pid+"/model")[1]),rec)
                self.assertEqual(len(list(store.iterdir())),2)
            finally:
                p.terminate();p.wait(timeout=15);p.stdout.close()
