"""Exact CLI/loopback agreement and refusal of mismatched witness evidence."""
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import sys
import threading
from tempfile import TemporaryDirectory
import unittest

from app import Handler, Server
from test_dimension_witness_comparison import manifest, panel


class DimensionWitnessHTTPTests(unittest.TestCase):
    def test_worker_reads_exact_digest_frame_on_stdin(self):
        worker = Path(__file__).resolve().parents[1] / "archi/dimension_witness_worker.py"
        raw = json.dumps(manifest(A101=panel("202"))).encode()
        digest = sha256(raw).hexdigest()
        cmd = [sys.executable, "-I", "-B", str(worker)]
        with TemporaryDirectory() as tmp:
            for payload, valid in ((digest.encode() + raw, True), (raw, False),
                                   (digest[:63].encode() + raw, False), (b"0"*64 + raw, False)):
                with self.subTest(valid=valid, size=len(payload)):
                    r = subprocess.run(cmd, input=payload, capture_output=True, cwd=tmp, timeout=8)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    output = json.loads(r.stdout)
                    self.assertEqual(output.get("manifest_sha256"), digest if valid else None)
                    self.assertEqual(output.get("refused", False), not valid)
                    self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_exact_comparison_and_refusals(self):
        with TemporaryDirectory() as tmp, Server(("127.0.0.1", 0), Handler) as server:
            server.data = Path(tmp)
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            payload = manifest(A101=panel("202"), A201=panel("198"))
            raw = json.dumps(payload).encode()
            digest = sha256(raw).hexdigest()
            route = "/api/review-dimension-witnesses"

            def request(path=route, body=raw, method="POST", **extra):
                headers = {"Content-Type":"application/json","X-Archi-Witness-SHA256":digest}
                headers.update(extra)
                c = HTTPConnection("127.0.0.1", server.server_port, timeout=15)
                try:
                    c.request(method, path, body=body, headers=headers if method=="POST" else {})
                    result=c.getresponse()
                    self.assertEqual(result.getheader("Cache-Control"), "no-store")
                    return result.status, result.read()
                finally:
                    c.close()

            try:
                code, data = request("/review-marked-stack", body=None, method="GET")
                self.assertEqual(code, 200)
                self.assertIn(b'/review-dimension-witnesses', data)
                code, data = request("/review-dimension-witnesses", body=None, method="GET")
                self.assertEqual(code, 200)
                self.assertIn(b"This does not inspect an original drawing", data)
                code, data = request()
                self.assertEqual(code, 200)
                from dimension_witnesses import compare
                self.assertEqual(json.loads(data), compare(raw, digest))
                self.assertEqual(json.loads(data)["panels"]["A101"]["anchors"]["site_x"]
                                 ["plot_minus_written_mm_exact"]["building_y"], "-6000/101")
                self.assertEqual(json.loads(data)["measurement_provenance"],"manual_transcription_not_verified")
                self.assertFalse(json.loads(data)["can_construct_model"])
                self.assertEqual(request(**{"X-Archi-Witness-SHA256":"0"*64})[0],422)
                self.assertEqual(request(path=route+"?unexpected=1")[0],422)
                self.assertEqual(request(body=b"x"*32769)[0],422)
                self.assertEqual(request(**{"Content-Type":"application/pdf"})[0],422)
                self.assertEqual(request(**{"Content-Encoding":"gzip"})[0],422)
                self.assertEqual(request(**{"Origin":"https://example.invalid"})[0],403)
                self.assertEqual(request(**{"Sec-Fetch-Site":"cross-site"})[0],403)
                duplicate = b'{"profile":"archi-witness-v1","profile":"duplicate"}'
                self.assertEqual(request(body=duplicate, **{"X-Archi-Witness-SHA256":sha256(duplicate).hexdigest()})[0],422)
                self.assertEqual(list(server.data.iterdir()), [])
            finally:
                server.shutdown()
                t.join()


if __name__ == "__main__":
    unittest.main()
