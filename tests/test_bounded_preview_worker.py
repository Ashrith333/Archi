import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bounded_preview_worker import run_preview_worker, PreviewWorkerError

class Worker(unittest.TestCase):
    def run_stub(self, code, raw=b"fake", **options):
        with TemporaryDirectory() as where:
            return run_preview_worker([str(Path(sys.executable).resolve()), "-BS", "-c", code], raw, cwd=where, **options)

    def test_large_two_way_pipe_no_workfiles(self):
        sample=b"abc"*100_000
        self.assertEqual(self.run_stub("import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()[::-1])", sample), sample[::-1])

    def test_deadline_and_output_cap(self):
        with self.assertRaisesRegex(PreviewWorkerError, "time limit"):
            self.run_stub("import time; time.sleep(10)", timeout=.15)
        with self.assertRaisesRegex(PreviewWorkerError, "output limit"):
            self.run_stub("import sys; sys.stdout.buffer.write(b'z'*100000)", output_limit=31)

    def test_fail_closed_and_dont_forward_secrets(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-unforwarded", "HTTPS_PROXY": "TEST"}):
            self.assertEqual(self.run_stub(
                "import os,sys; assert 'OPENAI_API_KEY' not in os.environ and 'HTTPS_PROXY' not in os.environ; "
                "sys.stdin.buffer.read(); print('ok')"
            ), b"ok\n")
        with self.assertRaisesRegex(PreviewWorkerError, "could not complete"):
            self.run_stub("raise SystemExit(3)")
        with self.assertRaisesRegex(PreviewWorkerError, "8 MiB"):
            self.run_stub("raise AssertionError('never start')", b"")
        with self.assertRaisesRegex(PreviewWorkerError, "could not complete"):
            self.run_stub("pass")
