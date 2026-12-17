"""Real loopback marked-stack request, no project-store access."""
from hashlib import sha256
import json
from http.client import HTTPConnection
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from multi_level_vector_fixture import readymade

ROOT = Path(__file__).resolve().parents[1]
PATH = "/api/review-marked-stack"


def files(**kw):
    p,m=readymade(**kw)
    return p,json.dumps(m,sort_keys=True).encode()


def packet(p,m):
    return len(p).to_bytes(4,"big")+p+m


class MarkedStackHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t=TemporaryDirectory()
        cls.addClassCleanup(t.cleanup)
        cls.store=Path(t.name)/"projects"
        cls.store.mkdir(mode=0o700)
        child=subprocess.Popen([sys.executable,"-B",str(ROOT/"archi/app.py"),"--port","0","--data",str(cls.store)],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,text=True)
        cls.addClassCleanup(child.stdout.close)
        def stop():
            child.terminate()
            child.wait(timeout=20)
        cls.addClassCleanup(stop)
        cls.origin=child.stdout.readline().strip().split()[-1]
        assert cls.origin.startswith("http://127.0.0.1:")

    def snapshot(self):
        return {p.relative_to(self.store):(p.read_bytes(),p.stat().st_mtime_ns) if p.is_file() else None
                for p in self.store.rglob("*")}

    def post(self,body,path=PATH,**headers):
        return urlopen(Request(self.origin+path,data=body,
                               headers={"Content-Type":"application/octet-stream",**headers}),timeout=20)

    def test_review_exact_source_and_manifest_without_changes(self):
        before=self.snapshot()
        pdf,m=files()
        with self.post(packet(pdf,m),Origin=self.origin) as response:
            self.assertEqual(response.status,200)
            self.assertEqual(response.headers["Cache-Control"],"no-store")
            row=json.load(response)
        self.assertEqual(row["pdf_sha256"],sha256(pdf).hexdigest())
        self.assertEqual(row["manifest_sha256"],sha256(m).hexdigest())
        self.assertEqual(row["footprint_mm"],["0","0","44196/5","39624/5"])
        self.assertEqual(row["void"]["level"],"L2")
        self.assertEqual([l["template"] for l in row["levels"]],list("ABCCC"))
        self.assertIs(row["can_generate_geometry"],False)
        self.assertFalse({"model","token","proposal_token","revision"} & row.keys())
        self.assertEqual(before,self.snapshot())

    def test_refuses_mismatched_source_ambiguous_geometry_options_and_foreign_origin(self):
        before=self.snapshot()
        pdf,m=files()
        badp,badm=files(footprint_defect="absent")
        for body,path,options,code in (
            (packet(badp,m),PATH,{},422),(packet(badp,badm),PATH,{},422),
            (packet(pdf,b'{"page":1,'+m[1:]),PATH,{},422),
            (packet(pdf,m),PATH+"?ignored=1",{},422),
            (packet(pdf,m),PATH,{"Origin":"http://outside.example"},403),
            (packet(pdf,m),PATH,{"Sec-Fetch-Site":"cross-site"},403),
            (packet(pdf,m),PATH,{"Content-Encoding":"gzip"},422),
            (packet(pdf,m),PATH,{"Host":"localhost:1"},403),
            (packet(pdf,m),PATH+"/save",{},404),
            (b"\xff\xff\xff\xff!!",PATH,{},422),
        ):
            with self.subTest(path=path,options=options,code=code),self.assertRaises(HTTPError) as err:
                self.post(body,path,**options)
            with err.exception as response:
                self.assertEqual(response.code,code)
                self.assertFalse({"footprint_mm","manifest_sha256"} & json.load(response).keys())
        self.assertEqual(before,self.snapshot())

    def test_review_profile_matrix_and_no_evidence_only_download(self):
        from test_multi_level_vector_wall_evidence import wall_fixture
        from test_multi_level_vector_opening_evidence import example
        before = self.snapshot()
        pairs = [(pdf, json.dumps(manifest).encode()) for pdf, manifest in
                 (readymade(), wall_fixture(), example())]
        expectations = (
            ("slab", "reviewed-vector-stack-v1", "multi_level_vector_review"),
            ("walls", "reviewed-vector-stack-walls-v1", "multi_level_vector_wall_evidence"),
            ("opening", "reviewed-vector-stack-host-opening-v1", "multi_level_vector_opening_evidence"),
        )
        for i, (mode, profile, kind) in enumerate(expectations):
            headers = {} if mode == "slab" else {"X-Archi-Review-Mode": mode}
            for j, (pdf, manifest) in enumerate(pairs):
                with self.subTest(mode=mode, pair=j):
                    if i != j:
                        with self.assertRaises(HTTPError) as error:
                            self.post(packet(pdf, manifest), **headers)
                        with error.exception as response:
                            self.assertEqual(response.code, 422)
                            self.assertEqual(set(json.load(response)), {"error"})
                        continue
                    with self.post(packet(pdf, manifest), **headers) as response:
                        self.assertEqual(response.headers["Cache-Control"], "no-store")
                        self.assertIsNone(response.headers.get("Content-Disposition"))
                        data = json.load(response)
                    self.assertEqual((data["kind"], data["profile"]), (kind, profile))
                    self.assertIs(data["can_generate_geometry"], False)
                    self.assertEqual(data["pdf_sha256"], sha256(pdf).hexdigest())
                    self.assertEqual(data["manifest_sha256"], sha256(manifest).hexdigest())
                    self.assertEqual(len(data.get("walls", [])), 0 if i == 0 else 3)
                    if i == 2:
                        self.assertEqual(data["opening"]["width_mm"], "950")

        payload = packet(*pairs[0])
        with self.assertRaises(HTTPError) as error:
            self.post(payload, "/api/download-marked-stack-ifc",
                      **{"X-Archi-Confirm": "five-level-slab-ifc4", "X-Archi-Review-Mode": "walls"})
        with error.exception as response:
            self.assertEqual(response.code, 422)
            self.assertIsNone(response.headers.get("Content-Disposition"))
        for values in (("unknown",), ("",), ("walls", "walls")):
            conn = HTTPConnection(self.origin.split("://", 1)[1], timeout=10)
            try:
                conn.putrequest("POST", PATH)
                conn.putheader("Content-Type", "application/octet-stream")
                conn.putheader("Content-Length", str(len(payload)))
                for value in values:
                    conn.putheader("X-Archi-Review-Mode", value)
                conn.endheaders(payload)
                with conn.getresponse() as response:
                    self.assertEqual(response.status, 422)
                    self.assertEqual(set(json.load(response)), {"error"})
            finally:
                conn.close()
        self.assertEqual(before, self.snapshot())

    def test_ifc_requires_explicit_confirmation_and_rechecks_inputs(self):
        path="/api/download-marked-stack-ifc"
        before=self.snapshot()
        pdf,m=files()
        badp,badm=files(footprint_defect="absent")
        for where,body,options,code in (
            (path,packet(pdf,m),{},422),
            (path,packet(pdf,m),{"X-Archi-Confirm":"yes"},422),
            (path,packet(badp,badm),{"X-Archi-Confirm":"five-level-slab-ifc4"},422),
            (path,packet(badp,m),{"X-Archi-Confirm":"five-level-slab-ifc4"},422),
            (path+"?build=1",packet(pdf,m),{"X-Archi-Confirm":"five-level-slab-ifc4"},422),
            (path,packet(pdf,m),{"X-Archi-Confirm":"five-level-slab-ifc4","Origin":"https://different.example"},403),
        ):
            with self.subTest(where=where,options=options),self.assertRaises(HTTPError) as err:
                self.post(body,where,**options)
            with err.exception as response:
                self.assertEqual(response.code,code)
                self.assertIsNone(response.headers.get("Content-Disposition"))
                self.assertIsNone(response.headers.get("X-Archi-Ifc-Sha256"))
                self.assertEqual(set(json.load(response)),{"error"})
        self.assertEqual(before,self.snapshot())


class ReviewResponseSlot(unittest.TestCase):
    def test_review_slot_released_before_http_reply(self):
        from email.message import Message
        from threading import BoundedSemaphore
        from types import SimpleNamespace
        from unittest.mock import patch
        import marked_stack_http

        port = 12345
        header = Message()
        header["Host"] = f"127.0.0.1:{port}"
        header["Content-Type"] = "application/octet-stream"
        header["Content-Length"] = "6"
        for path, function in ((PATH, "_review"), (marked_stack_http.DOWNLOAD, "_download")):
            for status in (200, 422):
                with self.subTest(path=path,status=status):
                    slot = BoundedSemaphore(1)
                    def write(result, code):
                        self.assertEqual(code, status)
                        self.assertTrue(slot.acquire(blocking=False),
                                        "The parse slot must not be held while sending the response")
                        slot.release()
                        return result
                    marker = {"X-Test":"mock worker passed"}
                    data = b"mock IFC4"
                    def send(content, typ, *, headers):
                        self.assertEqual((content,typ,headers),(data,"application/octet-stream",marker))
                        return write(content, 200)
                    binary = path == marked_stack_http.DOWNLOAD and status == 200
                    response = (data, marker) if binary else {"status": status}
                    def collect(_handler, size):
                        self.assertEqual(size, 6)
                        self.assertFalse(slot.acquire(blocking=False),
                                         "The parse slot must remain held while processing")
                        return response, status
                    if path == marked_stack_http.DOWNLOAD and header.get("X-Archi-Confirm") is None:
                        header["X-Archi-Confirm"] = marked_stack_http.CONFIRM
                    handler = SimpleNamespace(path=path, headers=header, send_bytes=send,
                                              server=SimpleNamespace(server_port=port), json=write)
                    with patch.object(marked_stack_http, "_LOCK", slot), patch.object(marked_stack_http, function, collect):
                        self.assertIs(marked_stack_http.serve(handler, "POST", path, None),
                                      data if binary else response)
