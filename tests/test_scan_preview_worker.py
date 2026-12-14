import json
import unittest
from hashlib import sha256
import fitz
from test_scan_preflight import source
from scan_preview import _packet, preview_scan, PreviewWorkerError

class RealWorker(unittest.TestCase):
    def test_four_turns_through_isolated_process(self):
        for angle,size,red in ((0,(480,320),(5,5)),(90,(320,480),(314,5)),
                               (180,(480,320),(474,314)),(270,(320,480),(5,474))):
            with self.subTest(angle=angle):
                raw=source(turn=angle)
                result=preview_scan(raw)
                self.assertEqual(result.rotation,angle)
                self.assertEqual((result.display_width,result.display_height),size)
                self.assertEqual(fitz.Pixmap(result.png).pixel(*red),(255,0,0))
                self.assertEqual(result.pdf_sha256,sha256(raw).hexdigest())
                self.assertEqual(result.png_sha256,sha256(result.png).hexdigest())
                self.assertFalse(hasattr(result,"scale"))

    def test_refusal_without_preview(self):
        with self.assertRaisesRegex(PreviewWorkerError, "unsupported PDF features or overlays"):
            preview_scan(source(lambda d,p,x:p.insert_text((12,38),"Invisible OCR",render_mode=3)))
        with self.assertRaisesRegex(PreviewWorkerError, "one scanned page"):
            preview_scan(source(lambda d,p,x:d.new_page()))

    def test_packet_binding_and_reject_unexpected_data(self):
        raw=source()
        result=preview_scan(raw)
        meta={key:getattr(result,key) for key in result.__slots__ if key!="png"}
        for update,png in (({"rotation":90},result.png), ({"source":"1"*64},result.png),
                           ({"unknown":"field"},result.png), ({},result.png[:-1])):
            head=json.dumps({**meta,**update}).encode("ascii")
            with self.assertRaises(PreviewWorkerError):
                _packet(raw,len(head).to_bytes(4,"big")+head+png)
        head=b'{"error":"safe","error":"duplicate"}'
        with self.assertRaises(PreviewWorkerError):
            _packet(raw,len(head).to_bytes(4,"big")+head)
