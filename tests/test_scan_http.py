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

    def _delivery_barrier(self, first_status, *, read_error=False):
        # Hold the first handler after its complete Content-Length has been
        # delivered. The next client must not depend on handler teardown.
        path = scan_http.PREVIEW
        sent, resume, finished = (threading.Event() for _ in range(3))
        send = app.Handler.send_bytes
        read = scan_http._body
        def parked(handler, *args, **kwargs):
            send(handler, *args, **kwargs)
            if handler.headers.get("X-Test-Park") == "1":
                sent.set()
                try:
                    resume.wait(20)
                finally:
                    finished.set()
        def body(handler, length):
            data = read(handler, length)
            if read_error and handler.headers.get("X-Test-Park") == "1":
                raise OSError("synthetic read failure")
            return data
        with patch.object(app.Handler, "send_bytes", parked), patch.object(scan_http, "_body", body):
            try:
                raw, headers = self.request(path, source(turn=90) if first_status==200 else b"bad",
                                            media="application/pdf", status=first_status,
                                            extra=(("X-Test-Park", "1"),))
                self.assertTrue(sent.wait(5))
                if first_status==200:
                    self.assertEqual(headers["Content-Type"], "image/png")
                    self.assertEqual(headers["X-Archi-Scan-Rotation"], "90")
                    self.assertTrue(raw.startswith(b"\x89PNG"))
                elif read_error:
                    self.assertIn(b"Incomplete request", raw)
                else:
                    self.assertIn(b"Cannot verify", raw)
                with patch.object(scan_http, "preview_scan",
                                  side_effect=scan_http.PreviewWorkerError("private")) as worker:
                    refused,_ = self.request(path, b"next", media="application/pdf", status=422)
                    worker.assert_called_once_with(b"next")
                    self.assertNotIn(b"private", refused)
                self.assertFalse(finished.is_set(), "handler escaped the delivery barrier")
            finally:
                resume.set()
                if sent.is_set():
                    self.assertTrue(finished.wait(5))

    def test_refused_preview_delivery_releases_processor(self):
        self._delivery_barrier(422)

    def test_complete_preview_delivery_releases_processor(self):
        self._delivery_barrier(200)

    def test_read_failure_delivery_releases_processor(self):
        self._delivery_barrier(422, read_error=True)

    def test_active_processor_still_refuses_parallel_upload(self):
        from concurrent.futures import ThreadPoolExecutor
        entered, resume = threading.Event(), threading.Event()
        def busy(data):
            entered.set()
            resume.wait(20)
            raise scan_http.PreviewWorkerError("private")
        with patch.object(scan_http, "preview_scan", side_effect=busy) as worker, ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.request, scan_http.PREVIEW, b"first", media="application/pdf", status=422)
            try:
                self.assertTrue(entered.wait(5))
                raw,_ = self.request(scan_http.PREVIEW, b"other", media="application/pdf", status=503)
                self.assertIn(b"Another scan is in progress", raw)
                worker.assert_called_once_with(b"first")
            finally:
                resume.set()
            self.assertNotIn(b"private", first.result()[0])

    def test_short_read_timeout_worker_fault_and_disconnect_leave_one_slot(self):
        from email.message import Message
        from unittest.mock import Mock
        for fault in ("eof", "timeout", "worker"):
            with self.subTest(fault=fault):
                h = Mock(path=scan_http.PREVIEW, headers=Message(), server=self.server)
                h.headers["Host"] = self.origin.split("//")[1]
                h.headers["Content-Type"] = "application/pdf"
                h.headers["Content-Length"] = "3"
                def read(_):
                    self.assertFalse(scan_http._SLOT.acquire(blocking=False))
                    if fault == "timeout":
                        raise TimeoutError("private")
                    return b"" if fault == "eof" else b"bad"
                h.rfile.read1.side_effect = read
                def disconnected(payload, status):
                    self.assertEqual(status, 503 if fault == "worker" else 422)
                    self.assertNotIn("private", payload["error"])
                    self.assertTrue(scan_http._SLOT.acquire(blocking=False))
                    scan_http._SLOT.release()
                    raise BrokenPipeError
                h.json.side_effect = disconnected
                with patch.object(scan_http, "preview_scan", side_effect=RuntimeError("private")) as worker:
                    with self.assertRaises(BrokenPipeError):
                        scan_http.serve(h, "POST", h.path, app.APP)
                    self.assertEqual(worker.call_count, int(fault == "worker"))
                self.assertTrue(scan_http._SLOT.acquire(blocking=False))
                try:
                    self.assertFalse(scan_http._SLOT.acquire(blocking=False))
                finally:
                    scan_http._SLOT.release()
