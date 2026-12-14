"""Actual locked-layout HTTP attachments, independent STEP readback, no Save."""
from hashlib import sha256
import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from OCP.BRepCheck import BRepCheck_Analyzer
from test_dxf import read_step
from test_ifc import bounds, box, common_volume, cut, volume
from test_locked_layout_preview import ARGS, BRIEF
import test_project_chat as projects

FLAG = "--enable-locked-layout-preview"
ROUTE = "/locked-layout-preview"


class PreviewStepHTTP(unittest.TestCase):
    setUp = projects.ProjectChatWorkflow.setUp
    stop = staticmethod(projects.ProjectChatWorkflow.stop)

    def start(self, enabled):
        app = Path(projects.__file__).resolve().parents[1] / "archi" / "app.py"
        cmd = [sys.executable, str(app), "--port", "0", "--data", str(self.store)]
        if enabled:
            cmd.append(FLAG)
        service = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, service)
        line = service.stdout.readline().strip()
        self.assertIn("http://127.0.0.1:", line)
        self.origin = line.split()[-1]
        return service

    def request(self, path, body=None, mime="application/json", origin=None):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        headers = {"Content-Type": mime, "Origin": origin or self.origin}
        with urlopen(Request(self.origin + path, body, headers), timeout=180) as response:
            raw = response.read()
            if response.headers.get_content_type() == "application/json":
                return json.loads(raw), response.headers
            self.assertEqual(response.status, 200)
            return raw, response.headers

    def call(self, path, body=None):
        return self.request(path, body)[0]

    def refuse(self, path, body, status=422, **options):
        with self.assertRaises(HTTPError) as raised:
            self.request(path, body, **options)
        with raised.exception as error:
            self.assertEqual(error.code, status, error.read())
            self.assertIsNone(error.headers.get("Content-Disposition"))
            self.assertNotEqual(error.headers.get_content_type(), "application/step")

    def frozen(self):
        # Even a replacement by identical bytes must be detected.
        return {p.relative_to(self.store): (p.stat().st_ino, p.stat().st_mtime_ns,
                sha256(p.read_bytes()).hexdigest() if p.is_file() else None)
                for p in self.store.rglob("*")}

    def locked(self):
        made = self.call("/api/projects/from-brief", {"brief": BRIEF})
        path = "/api/projects/" + made["id"]
        self.call(path + "/rules", {"revision": 1, "exterior_locked": True})
        return path

    def check_attachment(self, path, body, baseline, y):
        data, headers = self.request(path, body)
        self.assertEqual(headers.get_content_type(), "application/step")
        self.assertEqual(headers.get_content_disposition(), "attachment")
        self.assertEqual(headers.get_filename(), "archi-locked-layout-r2-preview.step")
        self.assertIn("no-store", headers["Cache-Control"].lower())
        self.assertEqual(int(headers["Content-Length"]), len(data))
        self.assertTrue(data.startswith(b"ISO-10303-21;"))
        self.assertNotEqual(data, baseline)
        old, new = [read_step(raw, self.folder) for raw in (baseline, data)]
        self.assertEqual((len(old), len(new)), (5, 6))
        self.assertTrue(all(BRepCheck_Analyzer(p).IsValid() and volume(p) > 0 for p in new))
        # Use fixture dimensions, not preview polygons or the STEP writer.
        opening = box(3720, y, 0, 4680, y + 150, 2150)
        divider = cut(box(200, y, 0, 8200, y + 150, 3000), opening)
        key = lambda part: tuple(round(v, 4) for v in bounds(part))
        actual = {key(s): s for s in new}
        self.assertEqual(len(actual), 6)
        for reference in [*old, divider]:
            measured = actual.pop(key(reference))
            shared = common_volume(reference, measured)
            self.assertAlmostEqual(shared, volume(reference), delta=.01)
            self.assertAlmostEqual(shared, volume(measured), delta=.01)
        self.assertFalse(actual)
        for a, b in itertools.combinations(new, 2):
            self.assertLess(abs(common_volume(a, b)), .01)
        for void in (opening, box(3750, 0, 0, 4650, 7200, 2100)):
            self.assertLess(sum(abs(common_volume(s, void)) for s in new), .01)
        return data

    def test_read_only_exact_order_and_cold_reopen(self):
        server = self.start(False)
        at = self.locked()
        target = at + ROUTE + "/step"
        disabled = self.frozen()
        self.refuse(target, {}, 404)
        self.assertEqual(self.frozen(), disabled)
        self.stop(server)

        server = self.start(True)
        twin = self.locked()
        head = self.call(at)
        fingerprint = head["project_features"]["locked_layout_preview"]["fingerprint"]
        base = dict(ARGS, revision=2, fingerprint=fingerprint, entry="D01")
        saved = {(n, k): self.call(f"{at}/export/{k}?revision={n}")
                 for n in (1, 2) for k in ("step", "pdf")}
        initial = self.frozen()
        offer = self.call(at + ROUTE, base)
        self.assertTrue(offer["native_verified"])
        self.assertFalse(offer["committed"])
        single, = offer["options"]
        self.assertEqual(single["entry_order"], ["Studio", "Living"])
        chosen = dict(base, entry_order=single["entry_order"])
        self.refuse(target, None, 404)
        self.refuse(target + "?revision=2", chosen)
        self.refuse(target, chosen, 403, origin="https://example.invalid")
        self.refuse(target, chosen, mime="text/plain")
        self.refuse(twin + ROUTE + "/step", chosen)
        # No guessed default, duplicate fields, blocked reverse order, or client CAD.
        self.refuse(target, base)
        self.refuse(target, b'{"entry_order":["Studio","Living"],' + json.dumps(chosen).encode()[1:])
        self.refuse(target, b'{"revision":')
        for change in (dict(entry_order=["Living", "Studio"]), dict(entry_order=["Studio"]*2),
                       dict(entry_order="Studio,Living"), dict(entry_order=["Studio", 1]),
                       dict(entry_order=None), dict(revision=True), dict(revision=1),
                       dict(fingerprint="0"*64), dict(first_depth=3200.5), dict(model={}),
                       dict(entry="W07"), dict(path_width=1001), dict(door_width=0)):
            with self.subTest(change=change):
                self.refuse(target, {**chosen, **change})
        shell = saved[2, "step"]
        first_preview = self.check_attachment(target, chosen, shell, 3850)

        # Same two labels, now both valid: selecting the wrong card must fail
        # geometric readback even though each file contains six valid solids.
        both = dict(base, first_depth=2600, second_depth=4250)
        options = self.call(at + ROUTE, both)["options"]
        stations = {("Living", "Studio"): 2800, ("Studio", "Living"): 4450}
        self.assertCountEqual([tuple(row["entry_order"]) for row in options], stations.keys())
        for row in options:
            order = row["entry_order"]
            self.check_attachment(target, dict(both, entry_order=order), shell, stations[tuple(order)])
        self.assertEqual(self.frozen(), initial)
        self.stop(server)
        self.start(True)
        self.check_attachment(target, chosen, shell, 3850)
        self.assertEqual([r["revision"] for r in self.call(at + "/history")["revisions"]], [2, 1])
        self.assertEqual(self.call(at)["model"], head["model"])
        for (n, kind), data in saved.items():
            self.assertEqual(self.call(f"{at}/export/{kind}?revision={n}"), data)
        self.assertEqual(self.frozen(), initial)

        # A deliberate new context revision on the twin invalidates its own
        # packet, not only a foreign project's. No export may create R4.
        old = self.call(twin)["project_features"]["locked_layout_preview"]["fingerprint"]
        twin_packet = dict(chosen, fingerprint=old)
        # Fault injection on the disposable twin only. Move (never overwrite)
        # each intact original aside. A real, valid STEP of the wrong model
        # must not pass merely because it can be read by the CAD library.
        for n in (1, 2):
            src = self.store / twin.rsplit("/", 1)[1] / f"revision-{n}" / "model.step"
            intact = self.folder / f"intact-{n}.step"
            src.rename(intact)
            try:
                missing = self.frozen()
                self.refuse(twin + ROUTE + "/step", twin_packet, 404)
                self.assertEqual(self.frozen(), missing)
                with src.open("xb") as f:
                    f.write(first_preview)
                wrong = self.frozen()
                self.refuse(twin + ROUTE + "/step", twin_packet)
                self.assertEqual(self.frozen(), wrong)
            finally:
                intact.replace(src)
        context = dict(approach_side=None, approach_basis="unknown", occupants=4, measurement_basis="concept")
        self.assertEqual(self.call(twin + "/context", dict(revision=2, context=context))["revision"], 3)
        advanced = self.frozen()
        self.refuse(twin + ROUTE + "/step", twin_packet)
        self.assertEqual(self.frozen(), advanced)
        self.assertEqual(self.call(twin)["revision"], 3)
        self.assertEqual(self.call(at)["revision"], 2)
        main = Path(at.rsplit("/", 1)[1])
        primary = lambda entries: {k: v for k, v in entries.items() if k.is_relative_to(main)}
        self.assertEqual(primary(self.frozen()), primary(initial))
