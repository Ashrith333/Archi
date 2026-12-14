"""Focused real saved-A3 label scope, measured text and no project writes."""
import unittest

import fitz
import test_five_room_divider_save as fixture
from test_north_split_review_http import create,draft

class FiveRoomA3Labels(unittest.TestCase):
    for name in ("request","setUp","launch","call","reject","snapshot","split"):
        locals()[name]=getattr(fixture.TestDividerSave,name)
    stop=staticmethod(fixture.TestDividerSave.stop)

    def test_selected_north_a3_only_and_literal_label_omissions(self):
        self.launch()
        initial=create(self)
        at="/api/projects/"+initial["id"]
        head=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        req=draft(head)
        req["divider"]["center_mm"]=5730
        req["rooms"][0]={"name":"W"*32,"door":{"center_mm":5065,"clear_width_mm":750,"height_mm":2130,"sill_mm":0}}
        req["rooms"][1]["name"]="音楽室"
        signed=self.call(at+"/north-split-review",req)
        saved=self.call(at+"/north-split-review/apply",
          {"draft":req,"review_token":signed["review_token"],"acknowledge_read_only":True})
        self.assertEqual(saved["revision"],3)
        self.assertTrue({"W"*32,"音楽室"}<={r["name"] for r in saved["model"]["rooms"]})
        before=self.snapshot()
        fmt=at+"/export/split-plan-a3"
        self.reject(fmt+"?revision=2",None,404)
        self.reject(fmt,None,422)
        raw=self.call(fmt+"?revision=3")
        with fitz.open(stream=raw,filetype="pdf") as doc:
            self.assertEqual(len(doc),1)
            page=doc[0]
            self.assertEqual(len(page.get_images()),0)
            text=page.get_text()
            for label in ("REVISION 3","1:50","Open court","Common Room","Plan labels omitted: 2","750 clear","930 clear"):
                self.assertIn(label,text)
            for omitted in ("音楽室","W"*32,"?"):
                self.assertNotIn(omitted,text)
        self.assertEqual(self.snapshot(),before)
