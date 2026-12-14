"""Synthetic measured shells only; never use a customer's villa plans."""
from urllib.error import HTTPError
import unittest

import test_dxf as cad
import test_vector_width_review as pdf
from rules import exterior_signature

LOCK = (("lock_exterior", "true"),)


class VillaProtection(unittest.TestCase):
    helper = pdf.VectorWidthReviewQA
    setUp, req, snapshot = helper.setUp, helper.req, helper.snapshot
    post, rejects = helper.post, helper.rejects

    def test_import_and_renovate(self):
        for kind, drawing, opening in (
            ("pdf", pdf.original_vector("no_conflict"), "D17"),
            ("dxf", cad.original_dxf(), "D07"),
        ):
            with self.subTest(kind=kind):
                status, doc = self.post(pdf.NORMAL, drawing, LOCK, field_name=kind)
                self.assertEqual(status, 201)
                path = pdf.NORMAL + "/" + doc["id"]
                first = self.req(path)[1]
                self.assertEqual(first["revision"], 1)
                self.assertIs(first["policy"]["exterior_locked"], True)
                before = self.snapshot()
                with self.assertRaises(HTTPError) as refused:
                    self.req(path + "/edit", {"revision": 1, "opening": opening, "delta_mm": 50})
                self.assertEqual(refused.exception.code, 422)
                self.assertIn(b"exterior is locked", refused.exception.read())
                self.assertEqual(before, self.snapshot())
                partition = {"id":"P76","axis":"y","start":914,"end":4087,"centerline":4712,
                             "thickness":149,"height":2719,
                             "doorway":{"id":"D77","center":2134,"width":846,"height":2117}}
                self.req(path + "/partitions", {"revision": 1, "partition": partition})
                second = self.req(path)[1]
                self.assertEqual(second["revision"], 2)
                self.assertIs(second["policy"]["exterior_locked"], True)
                self.assertEqual(second["model"]["partitions"][0]["id"], "P76")
                self.assertEqual(exterior_signature(first["model"]), exterior_signature(second["model"]))

    def test_unknown_measurements_and_bad_flags_do_not_create(self):
        self.rejects(pdf.NORMAL, pdf.original_vector("missing_opening_fact"), LOCK)
        self.rejects(pdf.NORMAL, cad.original_dxf(units=0), LOCK, field_name="dxf")
        drawing = pdf.original_vector("no_conflict")
        self.rejects(pdf.NORMAL, drawing, LOCK + LOCK)
        self.rejects(pdf.NORMAL, drawing, (("lock_exterior","false"),))
        self.assertIs(self.post(pdf.NORMAL, drawing)[1]["policy"]["exterior_locked"], False)

    def test_review_cannot_silently_drop_protection(self):
        drawing = pdf.original_vector()
        page = (("pdf_width_page", 1),)
        preview = self.post(pdf.REVIEW, drawing, page + LOCK)[1]
        fields = page + (("review_token", preview["review_token"]),)
        self.rejects(pdf.CREATE, drawing, fields)
        created = self.post(pdf.CREATE, drawing, fields + LOCK)[1]
        self.assertIs(created["policy"]["exterior_locked"], True)
