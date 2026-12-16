"""Navigate existing revision contents with real mouse and touch input."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from single_sheet_browser import ROOT, seed
from test_dxf import original_dxf


TIMEOUT = 20000

def check(browser, root, pid, exterior_pid, mobile, out):
    width = 390 if mobile else 1440
    context = browser.new_context(
        viewport={"width": width, "height": 900}, has_touch=mobile, is_mobile=mobile,
    )
    page = context.new_page()
    page.set_default_timeout(TIMEOUT)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("request", lambda req: errors.append(req.method)
            if req.method in {"POST", "PUT", "PATCH", "DELETE"} else None)

    def click(selector):
        locator = page.locator(selector)
        (locator.tap if mobile else locator.click)()

    try:
        page.goto(f"{root}/?project={pid}")
        el = page.locator
        expect(el("#revision")).to_have_attribute("data-revision", "5")
        # Existing browser-local view is discoverable, not a synthetic camera record.
        el("#model-views summary").click()
        el("#model-view-title").fill("Study top")
        click("#view-plan")
        click("#model-view-save")
        expect(el("#model-view-status")).to_contain_text("View saved")
        click("#view-iso")
        click("#open-contents")
        expect(el("#inspector-contents")).to_have_attribute("aria-pressed", "true")
        search = el("#contents-search")
        search.fill("Study top")
        expect(el("#contents-views button")).to_have_count(1)
        click('#contents-views button[data-content-key="saved:Study top"]')
        expect(el("#view-plan")).to_have_attribute("aria-pressed", "true")
        search.fill("no such view")
        expect(el("#contents-empty")).to_be_visible()
        search.fill("")
        click("#inspector-layers")
        expect(el("#layer-panel")).to_be_visible()
        expect(search).to_be_hidden()
        click("#inspector-contents")
        click('#contents-views button[data-content-key="sheets"]')
        expect(el("#sheet-list button[data-sheet=A101]")).to_be_visible()
        search.fill("a301")
        expect(el("#sheet-list li:visible")).to_have_count(1)
        click("#sheet-list button[data-sheet=A301]")
        expect(el("#sheet-image")).to_have_attribute("data-sheet", "A301")
        expect(el("#sheet-image")).to_have_attribute("data-revision", "5")
        expect(el("#sheet-image")).to_be_visible()
        expect(el("#sheet-list button[data-sheet=A301]")).to_have_attribute("aria-current", "true")
        # From Sheets to an exact native cut of the open, saved revision.
        section_calls = []
        page.on("request", lambda r: section_calls.append(r.url) if "/section?" in r.url else None)
        def doorway(mark, expected_revision, axis, station, host, extents):
            search.fill("Doorway section "+mark)
            expect(el("#contents-views button")).to_have_count(1)
            key = f'#contents-views button[data-content-key="door-section:{mark}"]'
            with page.expect_response(f"{root}/api/projects/{pid}/section?axis={axis}&coordinate_mm=*&revision={expected_revision}") as response:
                click(key)
            assert response.value.ok and response.value.request.method == "GET"
            value = response.value.json()
            assert value["source_revision"] == expected_revision and value["plane"]["coordinate_mm"] == station
            assert value["plane"]["axis"] == axis and value["units"] == "mm"
            expect(el("#section-position")).to_have_value(str(station))
            part, = [p for p in value["paths"] if p["layer"] == "partition_"+host.lower()]
            assert part["role"] == "outer" and part["closed"] is True
            assert part["points_mm"] == [list(p) for p in extents]
            expect(el("#section-title")).to_have_text(f"Doorway section · {mark} · {host}")
            expect(el("#section-diagram")).to_be_visible()
            expect(el("#section-diagram")).to_have_attribute("data-revision", str(expected_revision))
            expect(el("#section-diagram")).to_have_attribute("data-axis", axis)
            expect(el("#section-diagram").locator(f'path[data-layer="partition_{host.lower()}"]')).to_be_visible()
            expect(el(key)).to_have_attribute("aria-current", "true")
            expect(el("#sheet-view")).to_be_hidden()
            assert page.evaluate("innerWidth===document.documentElement.scrollWidth")

        doorway("D65", 5, "x", 3655, "P26",
                [(3190,2100),(3310,2100),(3310,2800),(3190,2800),(3190,2100)])
        expect(el("#section-title")).to_be_in_viewport()
        expect(el("#section-diagram")).to_be_in_viewport()
        page.screenshot(path=out/f"doorway-section-{width}.png")
        doorway("D66", 5, "y", 4750, "P27",
                [(6200,2000),(6300,2000),(6300,2600),(6200,2600),(6200,2000)])
        el("#section-position").fill("4751")
        expect(el("#section-title")).to_have_text("Exact section cut")
        expect(el("#section-diagram")).to_be_hidden()
        expect(el('#contents-views button[data-content-key="door-section:D66"]')).not_to_have_attribute("aria-current", "true")
        click("#open-history")
        click('#history-list button[data-open-revision="4"]')
        expect(el("#revision")).to_have_attribute("data-revision", "4")
        click("#open-contents")
        doorway("D65", 4, "x", 3655, "P26",
                [(2940,2100),(3060,2100),(3060,2800),(2940,2800),(2940,2100)])
        # Hold the actual, unmodified R4 response. Navigating to R5 before it
        # arrives must not display archived geometry as the current revision.
        held = []
        r4_cut = f"{root}/api/projects/{pid}/section?axis=x&coordinate_mm=*&revision=4"
        def hold(route):
            held.append((route, route.fetch()))
        page.route(r4_cut, hold, times=1)
        click('#contents-views button[data-content-key="door-section:D65"]')
        expect(el("#section-status")).to_have_text("Slicing exact solid geometry…")
        click("#open-history")
        click("#return-latest")
        expect(el("#revision")).to_have_attribute("data-revision", "5")
        assert len(held) == 1
        route, archived = held[0]
        assert archived.ok and archived.json()["source_revision"] == 4
        with page.expect_response(r4_cut):
            route.fulfill(response=archived)
        expect(el("#section-diagram")).to_be_hidden()
        expect(el("#section-title")).to_have_text("Exact section cut")
        click("#open-contents")
        assert len(section_calls) == 4
        page.screenshot(path=out/f"contents-{width}.png")
        search.fill("")
        click('#contents-views button[data-content-key="model"]')
        expect(el("#solid-view")).to_be_visible()
        expect(el("#sheet-view")).to_be_hidden()
        click("#open-export")
        review = el("#export-review-limits")
        expect(review).to_be_visible()
        expect(review.locator("p").first).to_be_hidden()
        before_download = el("#export-3dm").get_attribute("href")
        assert before_download and "revision=5" in before_download, before_download
        click("#export-review-limits summary")
        expect(review.locator("p").first).to_contain_text("Unresolved does not mean an element is missing")
        expect(review.locator("li")).to_have_text([
            "Stair rails and landing guards", "Balcony guards and clear access",
            "Lift landing doors at served floors",
        ])
        expect(review.get_by_text("tools/completeness_review.py")).to_be_visible()
        expect(review.get_by_text("This panel does not read the downloaded file.", exact=False)).to_be_visible()
        assert el("#export-3dm").get_attribute("href") == before_download
        assert page.evaluate("innerWidth===document.documentElement.scrollWidth")
        page.goto(f"{root}/?project={exterior_pid}")
        expect(el("#revision")).to_have_attribute("data-revision", "1")
        click("#open-contents")
        search.fill("Doorway section")
        expect(el("#contents-views button")).to_have_count(0)
        expect(el("#contents-empty")).to_be_visible()
        assert len(section_calls) == 4 and not errors, errors
        print(f"PASS {width}px {'touch' if mobile else 'mouse'}", flush=True)
    finally:
        context.close()


if __name__ == "__main__":
    out = Path(sys.argv[1]).resolve()
    out.mkdir()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        store = Path(tmp)/"projects"
        store.mkdir(mode=0o700)
        snapshot = lambda: {str(p): (sha256(p.read_bytes()).digest(), p.stat().st_mtime_ns)
                            for p in store.rglob("*") if p.is_file()}
        server = subprocess.Popen(
            [sys.executable, "-B", str(ROOT/"archi/app.py"), "--port", "0", "--data", str(store)],
            stdout=subprocess.PIPE, text=True,
        )
        try:
            root = server.stdout.readline().strip().split()[-1]
            assert root.startswith("http://127.0.0.1:")
            expect.set_options(timeout=TIMEOUT)
            api = pw.request.new_context(base_url=root, timeout=TIMEOUT)
            pid = seed(api)
            response = api.post("/api/projects", multipart={"dxf":{
                "name": "synthetic-exterior-only.dxf", "mimeType": "application/dxf", "buffer": original_dxf(),
            }})
            assert response.status == 201 and not response.json()["model"].get("partitions")
            exterior_pid = response.json()["id"]
            api.dispose()
            before = snapshot()
            browser = pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"])
            for mobile in (False, True):
                check(browser, root, pid, exterior_pid, mobile, out)
                assert snapshot() == before
            browser.close()
        finally:
            server.terminate()
            server.wait(timeout=60)
