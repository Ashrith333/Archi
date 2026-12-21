"""Compare the saved browser section with actual cuts through downloaded STEP solids."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import cadquery as cq
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "archi"))
from measured_two_level_geometry import readback


def section_bounds(data, depth):
    wire_plane = gp_Pln(gp_Pnt(0, depth / 2, 0), gp_Dir(0, 1, 0))
    cutting_face = BRepBuilderAPI_MakeFace(wire_plane, -50000, 50000, -50000, 50000).Face()
    extents = []
    for solid in readback(data):
        cut = BRepAlgoAPI_Common(solid.wrapped, cutting_face)
        assert cut.IsDone()
        for face in cq.Shape.cast(cut.Shape()).Faces():
            b = face.BoundingBox()
            assert b.ylen < 1e-6 and abs(b.ymin - depth / 2) < 1e-6
            assert abs(face.Area() - b.xlen * b.zlen) < 1e-5
            values = (b.xmin, b.xmax, b.zmin, b.zmax)
            assert all(abs(v - round(v)) < 1e-6 for v in values)
            extents.append(tuple(round(v) for v in values))
    assert len(extents) == 6
    return sorted(extents)


def check(browser, origin, store, touch, output):
    with browser.new_context(viewport={"width": 390 if touch else 1440, "height": 900},
                             is_mobile=touch, has_touch=touch, accept_downloads=True) as c:
        page = c.new_page()
        requests, errors = [], []
        page.on("request", lambda r: requests.append(r.method))
        page.on("pageerror", lambda e: errors.append(str(e)))
        loc = page.locator

        def hit(selector):
            target = loc(selector)
            (target.tap if touch else target.click)()

        def snapshot():
            return {p: (sha256(p.read_bytes()).digest(), p.stat().st_mtime_ns)
                    for p in store.rglob("*.json")}

        def cut_view():
            count = len(requests)
            hit("#show-section")
            expect(loc("#show-section")).to_have_attribute("aria-pressed", "true")
            expect(loc("#show-elevation")).to_have_attribute("aria-pressed", "false")
            expect(loc("#elevation-geometry rect")).to_have_count(6)
            assert page.evaluate("innerWidth === document.documentElement.scrollWidth")
            assert len(requests) == count
            return sorted(tuple(int(rect.get_attribute("data-" + name + "-mm"))
                                for name in ("x-from", "x-to", "from", "to"))
                          for rect in loc("#elevation-geometry rect").all())

        initial = snapshot()
        page.goto(origin)
        hit("#example")
        # Use asymmetric non-default dimensions on touch to catch sample constants.
        if touch:
            for name, value in {"length": 9823, "depth": 7111, "wall": 219, "slab0": 151,
                                "wall0": 2815, "slab1": 186, "ffl1": 3001, "wall1": 2943}.items():
                loc(f'[name="{name}"]').fill(str(value))
        depth = int(loc('[name="depth"]').input_value())
        hit('form button[type="submit"]')
        expect(loc("#preview")).to_be_visible()
        before = snapshot()
        preview = cut_view()
        assert before == snapshot() == initial and loc("#export").is_hidden()
        # An edit invalidates the review and hides both views.
        length = loc('[name="length"]')
        old = length.input_value()
        length.fill(str(int(old) + 1))
        expect(loc("#preview")).to_be_hidden()
        length.fill(old)
        hit('form button[type="submit"]')
        expect(loc("#preview")).to_be_visible()
        hit("#create")
        page.wait_for_url("**/p/*")
        expect(loc("#export")).to_be_visible()
        before = snapshot()
        page.reload()
        expect(loc("#export")).to_be_visible()
        expect(loc("#show-elevation")).to_have_attribute("aria-pressed", "true")
        got = cut_view()
        assert preview == got
        page.screenshot(path=output / f"section-{'touch' if touch else 'desktop'}.png")
        with page.expect_download() as result:
            hit("#export")
        assert result.value.suggested_filename == "measured-two-level-r1.step"
        assert got == section_bounds(Path(result.value.path()).read_bytes(), depth)
        hit("#show-elevation")
        expect(loc("#elevation-geometry rect")).to_have_count(4)
        assert snapshot() == before and not errors
        print("PASS", "touch" if touch else "desktop", got, flush=True)


if __name__ == "__main__":
    output = Path(sys.argv[1]).resolve()
    output.mkdir()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        store = Path(tmp) / "shell"
        proc = subprocess.Popen([sys.executable, str(ROOT / "archi/measured_two_level_app.py"),
                                 "--data", str(store)], stdout=subprocess.PIPE, text=True)
        try:
            origin = proc.stdout.readline().strip()
            assert origin.startswith("http://127.0.0.1:")
            browser = pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"])
            for touchscreen in (False, True):
                check(browser, origin, store, touchscreen, output)
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=30)
