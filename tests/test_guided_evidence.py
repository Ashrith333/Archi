"""The optional drawing evidence UI exposes local GET assets, no image route."""
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError

import app


class GuidedEvidenceAssets(unittest.TestCase):
    def test_read_only_assets_and_security_headers(self):
        with tempfile.TemporaryDirectory() as tmp, app.Server(("127.0.0.1",0),app.Handler) as server:
            server.data=Path(tmp)
            t=threading.Thread(target=server.serve_forever,daemon=True)
            t.start()
            host=f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(host+"/") as response:
                    self.assertIn(b'href="/guided-evidence"',response.read())
                for url,mime in (("/guided-evidence","text/html"),("/guided-evidence.js","text/javascript"),("/guided-evidence.css","text/css")):
                    with self.subTest(url=url), urlopen(host+url) as response:
                        self.assertEqual(response.headers.get_content_type(),mime)
                        self.assertEqual(response.headers["Cache-Control"],"no-store")
                        self.assertTrue(any("connect-src 'none'" in c and "form-action 'none'" in c
                                            for c in response.headers.get_all("Content-Security-Policy")))
                for request,code in ((Request(host+"/guided-evidence?source=bogus"),422),
                                     (Request(host+"/guided-evidence",data=b"{}"),404)):
                    with self.subTest(url=request.full_url),self.assertRaises(HTTPError) as caught:
                        urlopen(request)
                    self.assertEqual(caught.exception.code,code)
                self.assertEqual([],list(server.data.iterdir()))
            finally:
                server.shutdown()
                t.join()
