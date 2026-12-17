"""Open an actual saved-model elevation sheet from Contents using mouse and touch."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import fitz
from playwright.sync_api import expect, sync_playwright
from single_sheet_browser import ROOT, seed
from test_dimensioned_drawing_set import BRIEF


def check(browser, origin, project_id, directional_id, touch, out):
    width = 390 if touch else 1440
    context = browser.new_context(viewport={"width": width, "height": 900}, has_touch=touch, is_mobile=touch)
    page = context.new_page()
    page.set_default_timeout(20000)
    requests, errors = [], []
    page.on("request", lambda r: requests.append((r.method,r.url)))
    page.on("pageerror", lambda e: errors.append(str(e)))

    def click(css):
        node = page.locator(css)
        (node.tap if touch else node.click)()

    def open_elevation(rev, orthogonal=False):
        if page.locator("#contents-panel").is_hidden():
            click("#open-contents")
        page.locator("#contents-search").fill("south elevation")
        result = page.locator('#contents-views button[data-content-key="elevation-sheet:A401"]')
        expect(result).to_have_text("A401 · South elevation")
        directory = f"{origin}/api/projects/{project_id}/drawings" + ("/orthogonal" if orthogonal else "")
        uri = directory+"/A401"
        assert not any(u.startswith(directory+"/") and f"revision={rev}" in u for _,u in requests)
        with page.expect_response(uri+f"?revision={rev}") as response:
            click('#contents-views button[data-content-key="elevation-sheet:A401"]')
        assert response.value.ok
        assert review_order(rev, uri)
        expect(page.locator("#sheet-image")).to_have_attribute("data-revision", str(rev))
        expect(page.locator("#sheet-image")).to_have_attribute("data-sheet", "A401")
        expect(page.locator("#sheet-image")).to_be_visible()
        if touch:
            expect(page.locator("#active-sheet-title")).to_be_in_viewport()
            expect(page.locator("#sheet-image")).to_be_in_viewport()
        expect(page.locator('#sheet-list button[data-sheet="A401"]')).to_have_attribute("aria-current", "true")
        link = page.locator("#sheet-single-download")
        expect(link).to_have_attribute("href", uri.removeprefix(origin)+f".pdf?revision={rev}")
        resp = context.request.get(uri+f".pdf?revision={rev}")
        assert resp.ok
        with fitz.open(stream=resp.body(),filetype="pdf") as pdf:
            sheet=pdf[0]
            actual=sheet.get_text()
            assert "South elevation" in actual and "West to east" in actual and "REV "+str(rev) in actual, actual
            assert "D41 / station 3400" in actual and "1000 W x 2100 H / sill 0" in actual and "W21" not in actual, actual
            assert not sheet.get_images() and sheet.get_drawings()
        assert page.evaluate("innerWidth===document.documentElement.scrollWidth")

    def review_order(rev, uri):
        calls=[u for m,u in requests if u.startswith(uri.rsplit("/",1)[0]+"/") and f"revision={rev}" in u]
        return calls==[uri+f"?revision={rev}"]

    try:
        page.goto(f"{origin}/?project={project_id}")
        expect(page.locator("#revision")).to_have_attribute("data-revision", "5")
        assert page.locator("#sheet-view").is_hidden()
        open_elevation(5)
        if not touch:
            page.locator("#sheet-image").scroll_into_view_if_needed()
        page.screenshot(path=out/f"elevation-{width}.png")
        click("#sheet-orthogonal")
        expect(page.locator("#sheet-image")).to_have_attribute("data-sheet","A302")
        click("#workspace-model")
        click("#open-history")
        click('[data-open-revision="4"]')
        expect(page.locator("#revision")).to_have_attribute("data-revision", "4")
        open_elevation(4, orthogonal=True)
        # A late real South catalog from the archive must not populate the latest North view.
        directory=f"{origin}/api/projects/{directional_id}/drawings"
        archived=f"{directory}?revision=1"
        delayed=[]
        page.goto(f"{origin}/?project={directional_id}")
        expect(page.locator("#revision")).to_have_attribute("data-revision","2")
        click("#open-history")
        click('#history-list button[data-open-revision="1"]')
        expect(page.locator("#revision")).to_have_attribute("data-revision","1")
        page.route(archived,lambda route:delayed.append((route,route.fetch())),times=1)
        with page.expect_request(archived):
            click("#open-contents")
        assert page.locator("#sheet-view").is_hidden()
        if page.locator("#return-latest").is_hidden():
            click("#open-history")
        click("#return-latest")
        expect(page.locator("#revision")).to_have_attribute("data-revision","2")
        if page.locator("#contents-panel").is_hidden():
            click("#open-contents")
        result=page.locator('#contents-views button[data-content-key="elevation-sheet:A401"]')
        expect(result).to_have_text("A401 · North elevation")
        route,replay=delayed[0]
        assert len(delayed)==1 and replay.ok and any(s["title"]=="South elevation" for s in replay.json()["sheets"])
        with page.expect_response(archived):
            route.fulfill(response=replay)
        page.evaluate("()=>new Promise(requestAnimationFrame)")
        expect(result).to_have_text("A401 · North elevation")
        with page.expect_response(directory+"/A401?revision=2") as selected:
            click('#contents-views button[data-content-key="elevation-sheet:A401"]')
        assert selected.value.ok
        expect(page.locator("#sheet-image")).to_be_visible()
        if touch:
            expect(page.locator("#active-sheet-title")).to_be_in_viewport()
            expect(page.locator("#sheet-image")).to_be_in_viewport()
        north=context.request.get(directory+"/A401.pdf?revision=2")
        assert north.ok
        with fitz.open(stream=north.body(),filetype="pdf") as pdf:
            sheet=pdf[0].get_text()
            assert "North elevation" in sheet and "East to west" in sheet and "W49" in sheet and "D38" not in sheet
        assert not errors and all(method=="GET" for method,url in requests), (errors,requests)
        print(f"PASS {width}px {'touch' if touch else 'mouse'}: direct A401, R5/R4 vectors and stale South vs North R2 isolation",flush=True)
    finally:
        context.close()


if __name__=="__main__":
    out=Path(sys.argv[1]).resolve()
    out.mkdir()
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        store=Path(tmp)/"projects"
        store.mkdir(mode=0o700)
        snapshot=lambda:{str(p):(sha256(p.read_bytes()).digest(),p.stat().st_mtime_ns)
                         for p in store.rglob("*") if p.is_file()}
        proc=subprocess.Popen([sys.executable,"-B",str(ROOT/"archi/app.py"),"--port","0","--data",str(store)],
                              stdout=subprocess.PIPE,text=True)
        try:
            origin=proc.stdout.readline().strip().split()[-1]
            assert origin.startswith("http://127.0.0.1:")
            api=pw.request.new_context(base_url=origin)
            pid=seed(api)
            directional=api.post("/api/projects/from-brief",data={"brief":BRIEF})
            assert directional.status==201
            directional_id=directional.json()["id"]
            context={"approach_side":"north","approach_basis":"user_confirmed",
                     "occupants":4,"measurement_basis":"concept"}
            updated=api.post(f"/api/projects/{directional_id}/context",data={"revision":1,"context":context})
            assert updated.ok and updated.json()["revision"]==2
            api.dispose()
            before=snapshot()
            browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"])
            for touch in (False,True):
                check(browser,origin,pid,directional_id,touch,out)
                assert snapshot()==before
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=60)
