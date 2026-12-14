"""Actual localhost launcher/process gates for the store lease."""
from contextlib import contextmanager
from pathlib import Path
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request

ARCHI = Path(__file__).resolve().parents[1] / "archi"
MAIN = "app.py"
EXPERIMENTAL = (
    "measured_l_app.py", "measured_l_v2_app.py", "measured_two_level_app.py",
)


def command(app, data):
    return [sys.executable, str(ARCHI / app), "--port", "0", "--data", str(data)]


@contextmanager
def serve(app, data):
    with subprocess.Popen(command(app, data), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}) as proc:
        ready = queue.Queue()
        threading.Thread(target=lambda: ready.put(proc.stdout.readline()), daemon=True).start()
        try:
            line = ready.get(timeout=30)
            endpoint = re.search(r"http://127\.0\.0\.1:\d+", line)
            assert endpoint is not None, (line, proc.poll(), proc.stderr.read() if proc.poll() else "")
            yield proc, endpoint.group()
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=15)


class StoreLease(unittest.TestCase):
    def reject(self, app, store, message):
        result = subprocess.run(command(app, store), capture_output=True, text=True, timeout=30,
                                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(message, result.stderr)

    def test_real_contenders_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            main, sibling = root / "main", root / "sibling"
            sibling.mkdir()
            alias = root / "alias"
            alias.symlink_to(root, target_is_directory=True)
            with serve(MAIN, main) as (holder, url):
                for app in (MAIN, *EXPERIMENTAL):
                    self.reject(app, alias / "main", "Another writable Archi service")
                with serve(MAIN, sibling) as (_, other):
                    for endpoint in (url, other):
                        for _ in range(2):
                            with urllib.request.urlopen(endpoint + "/api/projects", timeout=5) as r:
                                self.assertEqual(json.load(r), {"projects": []})
                self.assertEqual(list(main.iterdir()), [])
                holder.kill()
                holder.wait(timeout=10)
            with serve(MAIN, main) as (_, url):
                with urllib.request.urlopen(url + "/api/health", timeout=5) as r:
                    self.assertEqual(r.status, 200)
            redirect = root / "root-link"
            redirect.symlink_to(main, target_is_directory=True)
            self.reject(MAIN, redirect, "real private")
            main.chmod(0o770)
            self.reject(MAIN, main, "not group/world writable")

    def test_experimental_profiles_lock_before_namespace_initialization(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for app in EXPERIMENTAL:
                store = root / app
                with self.subTest(app=app), serve(app, store):
                    before = {f.name: f.read_bytes() for f in store.iterdir()}
                    self.assertEqual(len(before), 1)
                    for contender in (MAIN, *EXPERIMENTAL):
                        if app == contender == "measured_l_v2_app.py":
                            # This profile already fences its own create-only
                            # competing edits. Do not replace that guarantee
                            # with a second-service startup rejection.
                            with serve(contender, store):
                                self.assertEqual(before, {f.name:f.read_bytes() for f in store.iterdir()})
                        else:
                            self.reject(contender, store, "Another writable Archi service")
                    self.assertEqual(before, {f.name: f.read_bytes() for f in store.iterdir()})
                self.reject(MAIN, store, "not an experimental store")
                with serve(app, store):
                    self.assertEqual(before, {f.name: f.read_bytes() for f in store.iterdir()})


if __name__ == "__main__":
    unittest.main()
