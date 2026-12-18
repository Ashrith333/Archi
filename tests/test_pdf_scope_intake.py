"""Independent PDF intake controls: a positive Ground sheet must not mask upper levels."""
from io import BytesIO
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from reportlab.pdfgen import canvas

from app import Handler, Server
from intake import InputError, parse_drawing
from test_intake import PLAN, SCHEDULE

CAPTIONS = (
    "FIRST FLOOR", "A103 | 1ST FLOOR PLAN", "A303 - TYPICAL FLOOR PLAN",
    "TYPICAL UPPER FLOORS", "GROUND + FIRST + THREE TYPICAL FLOORS",
    "A401 | SECTION THROUGH FIRST FLOOR", "A307 | LEVEL 04 PLAN",
)


def pdf(caption):
    stream = BytesIO()
    pages = canvas.Canvas(stream)
    for text in (PLAN, SCHEDULE, caption):
        for i, line in enumerate(text.splitlines()):
            pages.drawString(36, 790 - 25*i, line)
        pages.showPage()
    pages.save()
    return stream.getvalue()


class PDFScopeIntakeTests(unittest.TestCase):
    def test_upper_captions_and_sections_refuse_without_enlarging_profile(self):
        for caption in CAPTIONS:
            with self.subTest(caption=caption), self.assertRaisesRegex(InputError, "Unsupported drawing scope"):
                parse_drawing([PLAN, SCHEDULE, caption])
        for note in ("TYPICAL FLOOR FINISH: TERRAZZO", "Consult owner about first floor furniture.",
                     "Typical floor plan not shown", "No first floor plan", "A101 | LEVEL 01 PLAN",
                     "Section through first floor of neighbouring structure."):
            with self.subTest(note=note):
                self.assertEqual(parse_drawing([PLAN, SCHEDULE, note])[0]["length"], 6250)

    def test_uploaded_pdf_refuses_without_saving_then_valid_control_builds(self):
        with tempfile.TemporaryDirectory() as tmp, Server(("127.0.0.1", 0), Handler) as server:
            server.data = Path(tmp)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            def upload(caption):
                data=(b'--fixture\r\nContent-Disposition: form-data; name="pdf"; filename="fixture.pdf"\r\n'
                      b'Content-Type: application/pdf\r\n\r\n'+pdf(caption)+b"\r\n--fixture--\r\n")
                req = Request(f"http://127.0.0.1:{server.server_address[1]}/api/projects", data,
                              {"Content-Type":"multipart/form-data; boundary=fixture",
                               "Connection":"close"})
                return urlopen(req, timeout=20)
            try:
                for caption in CAPTIONS:
                    with self.subTest(caption=caption), self.assertRaises(HTTPError) as err:
                        with upload(caption):
                            pass
                    self.assertEqual(err.exception.code, 422)
                    self.assertIn("Unsupported drawing scope", err.exception.read().decode())
                    self.assertEqual(list(Path(tmp).iterdir()), [])
                with upload("TYPICAL FLOOR FINISH: TERRAZZO") as response:
                    self.assertEqual(response.status, 201)
                    self.assertEqual(json.load(response)["model"]["length"], 6250)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
