"""Check the local transport without exposing a route or writing a project."""
import hashlib
from email.message import Message
from types import SimpleNamespace
from unittest import TestCase
from urllib.parse import urlsplit

from ifc_inspection import _LIMIT, serve_lift_review
from ifc_transfer_receipt import ifcopenshell
from model import InputError


class Handler:
    def __init__(self, data, *, addr="127.0.0.1", origin="http://127.0.0.1:1234"):
        self.server = SimpleNamespace(server_address=(addr, 1234), server_port=1234)
        self.headers = Message()
        self.headers["Host"] = "127.0.0.1:1234"
        if origin is not None:
            self.headers["Origin"] = origin
        self.headers["Content-Type"] = "application/vnd.archi.lift-review"
        self.headers["Content-Length"] = str(len(data))
        self.data, self.reads, self.responses = data, 0, []

    def body(self, limit):
        self.reads += 1
        if len(self.data) > limit:
            raise AssertionError("unexpected body size")
        return self.data

    def json(self, body, status=200):
        self.responses.append((status, body))


class LiftLocalTransport(TestCase):
    def call(self, handler, path="/api/ifc-lift-review"):
        serve_lift_review(handler, urlsplit(path))

    def test_requires_exact_local_origin_and_bind_before_read(self):
        for h in (Handler(b"x" * 70, origin=None),
                  Handler(b"x" * 70, origin="http://localhost:1234"),
                  Handler(b"x" * 70, addr="0.0.0.0")):
            self.call(h)
            self.assertEqual(h.responses[0][0], 403)
            self.assertEqual(h.reads, 0)

    def test_refuses_unknown_options_or_bad_size_before_read(self):
        h = Handler(b"x" * 70)
        with self.assertRaises(InputError):
            self.call(h, "/api/ifc-lift-review?save=1")
        h.headers.replace_header("Content-Length", "99999999")
        with self.assertRaises(InputError):
            self.call(h)
        self.assertEqual(h.reads, 0)

    def test_busy_refuses_without_reading(self):
        h = Handler(b"x" * 70)
        self.assertTrue(_LIMIT.acquire(blocking=False))
        try:
            self.call(h)
            self.assertEqual(h.responses[0][0], 409)
            self.assertEqual(h.reads, 0)
        finally:
            _LIMIT.release()

    def test_exact_model_reports_only_explicit_records(self):
        if ifcopenshell is None:
            self.skipTest("optional IFC engine not installed")
        f = ifcopenshell.file(schema="IFC4")
        f.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new())
        elevator = f.create_entity("IfcTransportElement", GlobalId=ifcopenshell.guid.new(),
                                   PredefinedType="ELEVATOR")
        data = f.to_string().encode()
        digest = hashlib.sha256(data).hexdigest()
        with self.assertRaisesRegex(InputError, "recorded digest"):
            self.call(Handler(b"0" * 64 + data))
        h = Handler(digest.encode() + data)
        self.call(h)
        (status, result), = h.responses
        self.assertEqual(status, 200)
        self.assertEqual(result["sha256"], digest)
        self.assertEqual(result["elevators"][0]["lift_guid"], elevator.GlobalId)
        self.assertEqual(result["served_levels"], "unresolved")
        self.assertFalse(result["committed"])
