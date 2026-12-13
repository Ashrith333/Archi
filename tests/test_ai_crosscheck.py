"""Offline contract checks for the opt-in vector-sheet model verifier."""
import copy
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "archi"))
from model import InputError, parse
from app import Handler, Server
from sample_drawing import sample


EXPECTED = {
    "length": 6400, "depth": 4400, "thickness": 180, "height": 2900, "slab": 160,
    "openings": [
        {"id": "D01", "wall": "south", "width": 850, "height": 2050, "base": 0, "center": 1750},
        {"id": "W01", "wall": "east", "width": 1250, "height": 1050, "base": 910, "center": 2200},
    ],
}


def response(graph):
    return io.BytesIO(json.dumps({"output": [{
        "type": "message", "content": [{"type": "output_text", "text": json.dumps(graph)}],
    }]}).encode())


class OfflineCrosscheck(unittest.TestCase):
    def test_disabled_does_not_call_provider(self):
        with patch.dict(os.environ, {"STUDIO_ASTRA_VERIFY": "0"}, clear=True):
            with patch("model.urllib.request.urlopen") as network:
                shape, _, planner = parse(sample())
                self.assertEqual(shape, EXPECTED)
                self.assertNotIn("Astra", planner)
                network.assert_not_called()

    def test_matching_provider_output_is_read_only(self):
        check = copy.deepcopy(EXPECTED)
        check["openings"].reverse()
        with patch.dict(os.environ, {"STUDIO_ASTRA_VERIFY": "1", "OPENAI_API_KEY": "dummy-test-key"}, clear=True):
            with patch("model.urllib.request.urlopen", return_value=response(check)) as network:
                shape, _, planner = parse(sample())
                args, kwargs = network.call_args
        self.assertEqual(shape, EXPECTED)
        self.assertIn("Astra", planner)
        request = args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
        self.assertEqual(payload["model"], "gpt-6.3-astra")
        self.assertTrue(payload["text"]["format"]["strict"])
        self.assertFalse(payload["store"])
        self.assertIsInstance(payload["input"], str)
        self.assertIn("SYNTHETIC WORKSHOP", payload["input"])
        self.assertGreater(kwargs.get("timeout", 0), 0)

    def test_disagreement_and_provider_failure_are_not_committable(self):
        disagree = copy.deepcopy(EXPECTED)
        disagree["openings"][0]["width"] = 900
        with patch.dict(os.environ, {"STUDIO_ASTRA_VERIFY": "1", "OPENAI_API_KEY": "dummy-test-key"}, clear=True):
            with patch("model.urllib.request.urlopen", return_value=response(disagree)):
                with self.assertRaisesRegex(InputError, "disagree"):
                    parse(sample())
            with patch("model.urllib.request.urlopen", side_effect=TimeoutError):
                with self.assertRaisesRegex(InputError, "did not complete"):
                    parse(sample())

    def test_missing_key_stops_before_external_request(self):
        with patch.dict(os.environ, {"STUDIO_ASTRA_VERIFY": "1"}, clear=True):
            with patch("model.urllib.request.urlopen") as network:
                with self.assertRaisesRegex(InputError, "no API key"):
                    parse(sample())
                network.assert_not_called()


    def test_http_failed_verification_leaves_no_project_or_artifacts(self):
        check = copy.deepcopy(EXPECTED)
        check["openings"][0]["width"] = 900
        boundary = "archi-offline-check"
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="pdf"; filename="synthetic.pdf"\r\n'
                'Content-Type: application/pdf\r\n\r\n').encode() + sample() + f"\r\n--{boundary}--\r\n".encode()
        # Preserve urllib's opener here because the model and this HTTP
        # caller use the same urllib.request module object.
        with tempfile.TemporaryDirectory() as directory, Server(("127.0.0.1", 0), Handler) as server:
            server.data = Path(directory)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                request = Request(f"http://127.0.0.1:{server.server_port}/api/projects", data=body,
                                  headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
                with patch.dict(os.environ, {"STUDIO_ASTRA_VERIFY": "1", "OPENAI_API_KEY": "dummy-test-key"}, clear=True):
                    with patch("model.urllib.request.urlopen", return_value=response(check)):
                        with self.assertRaises(HTTPError) as failure:
                            urlopen(request, timeout=15)
                self.assertEqual(failure.exception.code, 422)
                self.assertIn("disagree", json.load(failure.exception)["error"])
                self.assertEqual(list(server.data.iterdir()), [])
            finally:
                server.shutdown()
                thread.join()
