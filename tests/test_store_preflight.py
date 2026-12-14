"""Exercise actual CLI rejections with no site packages or CAD dependencies."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ARCHI = Path(__file__).resolve().parents[1] / "archi"
sys.path.insert(0, str(ARCHI))
from store_lease import preflight_existing_store, writable_store

LAUNCHERS = ("app.py", "measured_l_app.py", "measured_l_v2_app.py", "measured_two_level_app.py")


class EarlyLease(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = self.root / "a store"
        self.store.mkdir(mode=0o700)

    def reject(self, app, message, equals=False):
        args = ["--data=" + str(self.store)] if equals else ["--data", str(self.store)]
        run = subprocess.run([sys.executable, "-B", "-S", str(ARCHI / app), "--port", "0", *args],
                             capture_output=True, text=True, timeout=30,
                             env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"})
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertEqual(run.stdout, "")
        self.assertIn(message, run.stderr)

    def test_held_and_stopped(self):
        with writable_store(self.store, experimental=True):
            for i, app in enumerate(LAUNCHERS):
                self.reject(app, "Another writable Archi service", equals=i % 2 == 0)
        self.assertEqual(list(self.store.iterdir()), [])
        marker = self.store / "two-level-shell-store.json"
        marker.write_bytes(b"synthetic")
        self.reject("app.py", "not an experimental store")
        self.assertEqual(list(self.store.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"synthetic")

    def test_shared_and_recheck(self):
        args = ["launcher", "--data=" + str(self.store)]
        with patch.object(sys, "argv", args):
            with writable_store(self.store, experimental=True, shared=True):
                preflight_existing_store(experimental=True, shared=True)
                self.reject("measured_l_app.py", "Another writable Archi service")
                self.reject("app.py", "Another writable Archi service", equals=True)
            preflight_existing_store()
            # An accepted probe is neither retained nor authoritative.
            with writable_store(self.store, experimental=True):
                with self.assertRaisesRegex(ValueError, "Another writable Archi service"):
                    with writable_store(self.store):
                        self.fail("Real lease was bypassed")

    def test_no_creation_or_implicit_path(self):
        missing = self.root / "missing" / "child"
        with writable_store(self.store):
            for args in ([], ["--data", str(missing)], ["--data", str(self.store), "--help"],
                         ["-h", "--data=" + str(self.store)], ["--data"], ["--dat", str(self.store)],
                         ["--data", str(self.store), "--data", str(missing)]):
                with patch.object(sys, "argv", ["launcher", *args]):
                    preflight_existing_store()
        self.assertFalse(missing.parent.exists())
        # Even if a directory disappears between lstat and open, no mkdir.
        with self.assertRaises(ValueError):
            with writable_store(self.root / "gone", create=False):
                self.fail("Probe created a store")
        self.assertFalse((self.root / "gone").exists())

    def test_owner_permissions_and_root_link(self):
        self.store.chmod(0o770)
        try:
            self.reject("app.py", "not group/world writable")
        finally:
            self.store.chmod(0o700)
        target = self.store
        self.store = self.root / "alias"
        self.store.symlink_to(target, target_is_directory=True)
        self.reject("app.py", "real private")
