"""Navigate existing revision contents with real mouse and touch input."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from single_sheet_browser import ROOT, TIMEOUT, seed


def check(browser, root, pid, mobile, out):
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
        assert not errors, errors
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
            api.dispose()
            before = snapshot()
            browser = pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"])
            for mobile in (False, True):
                check(browser, root, pid, mobile, out)
                assert snapshot() == before
            browser.close()
        finally:
            server.terminate()
            server.wait(timeout=60)
