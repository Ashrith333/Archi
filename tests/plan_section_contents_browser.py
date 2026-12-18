"""Direct plan/rectangular section Contents links: real read-only routes, mouse and touch."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import fitz
from playwright.sync_api import expect, sync_playwright
from single_sheet_browser import ROOT, seed
from test_courtyard_workflow import CASES


def check(browser, origin, villa, courtyard, touch, out):
    width = 390 if touch else 1440
    with browser.new_context(viewport={"width": width, "height": 900},
                             has_touch=touch, is_mobile=touch) as context:
        page = context.new_page()
        page.set_default_timeout(25000)
        requests, errors = [], []
        page.on("request", lambda req: requests.append((req.method, req.url)))
        page.on("pageerror", lambda error: errors.append(str(error)))

        def click(selector):
            item = page.locator(selector)
            (item.tap if touch else item.click)()

        def open_contents():
            if page.locator("#contents-panel").is_hidden():
                click("#open-contents")
            assert page.locator("#sheet-view").is_hidden()

        def open_sheet(pid, revision, sid, kind, name, query, orthogonal=False):
            open_contents()
            page.locator("#contents-search").fill(query)
            selector = f'#contents-views button[data-content-key="{kind}-sheet:{sid}"]'
            expect(page.locator(selector)).to_have_text(f"{sid} · {name}")
            base = f"{origin}/api/projects/{pid}/drawings" + ("/orthogonal" if orthogonal else "")
            path = f"{base}/{sid}?revision={revision}"
            before = len(requests)
            with page.expect_response(path) as response:
                click(selector)
            assert response.value.ok
            expect(page.locator("#sheet-image")).to_have_attribute("data-revision", str(revision))
            expect(page.locator("#sheet-image")).to_have_attribute("data-sheet", sid)
            expect(page.locator("#sheet-image")).to_be_visible()
            expect(page.locator(f'#sheet-list button[data-sheet="{sid}"]')).to_have_attribute("aria-current", "true")
            if touch:
                expect(page.locator("#active-sheet-title")).to_be_in_viewport()
                expect(page.locator("#sheet-image")).to_be_in_viewport()
            # Opening a shortcut fetches the selected image only, not a default sheet first.
            assert [url for _, url in requests[before:] if url.startswith(base + "/")] == [path]
            pdf_url = f"{base}/{sid}.pdf?revision={revision}"
            expect(page.locator("#sheet-single-download")).to_have_attribute("href", pdf_url.removeprefix(origin))
            pdf = context.request.get(pdf_url)
            assert pdf.ok
            with fitz.open(stream=pdf.body(), filetype="pdf") as document:
                assert len(document) == 1
                text = document[0].get_text()
                assert sid in text and f"REV {revision}" in text
                assert document[0].get_drawings() and not document[0].get_images()
            assert page.evaluate("innerWidth===document.documentElement.scrollWidth")

        page.goto(f"{origin}/?project={villa}")
        expect(page.locator("#revision")).to_have_attribute("data-revision", "5")
        open_sheet(villa, 5, "A101", "plan", "Ground floor plan", "ground floor")
        click("#workspace-model")
        open_contents()
        page.locator("#contents-search").fill("a301")
        expect(page.locator('[data-content-key="section-sheet:A301"]')).to_be_visible()
        page.locator("#contents-search").fill("a302")
        expect(page.locator('[data-content-key="section-sheet:A302"]')).to_have_count(0)
        open_sheet(villa, 5, "A301", "section", "North–south section", "north-south")
        click("#sheet-orthogonal")
        expect(page.locator("#sheet-image")).to_have_attribute("data-sheet", "A302")
        click("#workspace-model")
        click("#open-history")
        click('#history-list button[data-open-revision="4"]')
        expect(page.locator("#revision")).to_have_attribute("data-revision", "4")
        open_sheet(villa, 4, "A302", "section", "East–west section", "east west", orthogonal=True)
        page.screenshot(path=out / f"plan-section-{width}.png")
        page.goto(f"{origin}/?project={courtyard}")
        expect(page.locator("#revision")).to_have_attribute("data-revision", "1")
        click("#workspace-plan")
        open_sheet(courtyard, 1, "C101", "plan", "Ground-floor plan", "ground floor plan")
        assert not errors and all(method == "GET" for method, _ in requests), (errors, requests)
        print(f"PASS {width}px: A101/A301 R5, A302 only orthogonal R4, C101 R1; exact PDFs, no writes", flush=True)


if __name__ == "__main__":
    out = Path(sys.argv[1]).resolve()
    out.mkdir()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        store = Path(tmp) / "projects"
        store.mkdir(mode=0o700)

        def snapshot():
            return {str(p): (sha256(p.read_bytes()).digest(), p.stat().st_mtime_ns)
                    for p in store.rglob("*") if p.is_file()}

        proc = subprocess.Popen([sys.executable, "-B", str(ROOT / "archi/app.py"),
                                 "--port", "0", "--data", str(store)], stdout=subprocess.PIPE, text=True)
        try:
            origin = proc.stdout.readline().strip().split()[-1]
            assert origin.startswith("http://127.0.0.1:")
            api = pw.request.new_context(base_url=origin)
            villa = seed(api)
            brief = CASES[0][1]
            offer = api.post("/api/brief/preview", data={"brief": brief})
            assert offer.ok, offer.text()
            court = api.post("/api/projects/from-brief", data={"brief": brief, "review_token": offer.json()["review_token"]})
            assert court.ok, court.text()
            courtyard = court.json()["id"]
            api.dispose()
            before = snapshot()
            browser = pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"])
            for touch in (False, True):
                check(browser, origin, villa, courtyard, touch, out)
                assert snapshot() == before
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=60)
