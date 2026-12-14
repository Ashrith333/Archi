"""Loopback-only ruler checks. No project directory is even assigned to the server."""
from http.client import HTTPConnection
import json
import threading
import unittest
from unittest.mock import patch

import fitz
import app
import scan_http
from test_scan_preflight import source


class ScanHttp(unittest.TestCase):
    def setUp(self):
        self.server = app.Server(("127.0.0.1",0),app.Handler)
        self.server.scan_ruler_enabled = True
        self.origin = f"http://127.0.0.1:{self.server.server_port}"
        thread = threading.Thread(target=self.server.serve_forever,args=(0.02,),daemon=True)
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        thread.start()

    def request(self, path, data=None, *, status=200, extra=(), media="application/json"):
        conn = HTTPConnection("127.0.0.1",self.server.server_port,timeout=20)
        try:
            conn.putrequest("GET" if data is None else "POST",path)
            if data is not None:
                if isinstance(data,dict):
                    data=json.dumps(data).encode()
                conn.putheader("Content-Type",media)
                conn.putheader("Content-Length",str(len(data)))
                conn.putheader("Origin",self.origin)
            for key,value in extra:
                conn.putheader(key,value)
            conn.endheaders(data)
            response=conn.getresponse()
            raw=response.read()
            self.assertEqual(response.status,status,raw[:250])
            self.assertEqual(response.getheader("Cache-Control"),"no-store")
            self.assertEqual(response.getheader("Content-Security-Policy"),
                             "default-src 'self'; object-src 'none'; frame-ancestors 'none'")
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            if status!=200:
                self.assertEqual(set(json.loads(raw)),{"error"})
            return raw,response.headers
        finally:
            conn.close()

    def test_default_off_and_named_static_only(self):
        self.server.scan_ruler_enabled=False
        self.assertNotIn("scan_ruler",json.loads(self.request("/api/health")[0]))
        self.request("/ruler",status=404)
        self.request("/api/ruler/preview",b"bad",status=404,media="application/pdf")
        self.server.scan_ruler_enabled=True
        self.assertIs(json.loads(self.request("/api/health")[0])["scan_ruler"],True)
        for path,(name,mime) in scan_http.ASSETS.items():
            raw,headers=self.request(path)
            self.assertEqual(raw,(app.APP/"static"/name).read_bytes())
            self.assertEqual(headers["Content-Type"],mime)
        self.request("/ruler?file=x",status=422)
        self.request("/ruler/../app.py",status=404)
        self.request("/ruler.html",status=404)
        self.request("/ruler.js",extra=(("Content-Encoding","identity"),),status=422)
        self.request("/ruler",extra=(("Host","invalid.local"),),status=403)

    def test_rotated_png_then_explicit_check_and_confirm(self):
        raw,headers=self.request("/api/ruler/preview",source(turn=90),media="application/pdf")
        self.assertEqual(headers["Content-Type"],"image/png")
        self.assertIsNone(headers.get("Content-Disposition"))
        get=lambda k:headers["X-Archi-Scan-"+k]
        self.assertRegex(get("Source"),"^[a-f0-9]{64}$")
        self.assertEqual([get(k) for k in ("Width","Height","Rotation","Display-Width","Display-Height")],
                         ["480","320","90","320","480"])
        pix=fitz.Pixmap(raw)
        self.assertEqual((pix.width,pix.height,pix.pixel(314,5)),(320,480,(255,0,0)))
        sheet=dict(source=get("Source"),width=480,height=320,rotation=90,
                   first=dict(a=[299,10],b=[299,310],value="3",unit="m"),
                   check=dict(a=[284,400],b=[34,400],value="2500",unit="mm"))
        review=json.loads(self.request("/api/ruler/check",sheet)[0])
        self.assertIs(review["requires_confirmation"],True)
        self.assertIs(review["committed"],False)
        packet=dict(sheet=sheet,review_digest=review["review_digest"],accepted=True,span=dict(a=[259,50],b=[259,150]))
        self.request("/api/ruler/measure",dict(packet,accepted=False),status=422)
        self.request("/api/ruler/measure",dict(packet,sheet=dict(sheet,source="e"*64)),status=422)
        value=json.loads(self.request("/api/ruler/measure",packet)[0])
        self.assertEqual(value["approximate_length_mm"],"1000")
        self.assertIs(value["committed"],False)
        self.assertFalse(hasattr(self.server,"data"))

    def test_strict_headers_and_json(self):
        path="/api/ruler/check"
        for name,value,status in (("Content-Length","2",422),("Content-Type","application/json",422),
                                  ("Transfer-Encoding","identity",422),("Content-Encoding","",422),
                                  ("Origin",self.origin,403),("Sec-Fetch-Site","cross-site",403)):
            self.request(path,b"{}",extra=[(name,value)],status=status)
        self.request(path+"?units=mm",b"{}",status=422)
        for body in (b'{"a":{"b":2,"b":1}}',b'{"n":NaN}',b'{"x":"\xff"}'):
            raw,_=self.request(path,body,status=422)
            self.assertIn(b"strict UTF-8 JSON",raw)
        self.request(path,b" "*4097,status=422)
        self.request(path,b"{}",media="text/plain",status=422)

    def test_busy_refusal_and_release(self):
        path="/api/ruler/preview"
        def submit(status):
            return self.request(path,b"synthetic bytes",media="application/pdf",status=status)[0]
        with patch.object(scan_http,"preview_scan",side_effect=scan_http.PreviewWorkerError("untrusted detail")) as worker:
            with scan_http._SLOT:
                submit(503)
            worker.assert_not_called()
            self.assertNotIn(b"untrusted detail",submit(422))
            self.assertNotIn(b"untrusted detail",submit(422))
            self.assertEqual(worker.call_count,2)
        raw,_=self.request(path,b"not a PDF",media="application/pdf",status=422)
        self.assertNotIn(b"not a PDF",raw)
