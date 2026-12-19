"""Download and reopen advertised courtyard section DXFs in the actual editor."""
from io import StringIO
import ezdxf
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import fitz
from playwright.sync_api import expect, sync_playwright
from single_sheet_browser import ROOT
from test_courtyard_workflow import CASES


def check(browser, origin, project_id, touch, out):
    width = 390 if touch else 1440
    with browser.new_context(viewport={"width": width, "height": 900},
                             has_touch=touch, is_mobile=touch) as context:
        page = context.new_page()
        page.set_default_timeout(25000)
        requests, errors = [], []
        page.on("request", lambda req: requests.append((req.method, req.url)))
        page.on("pageerror", lambda error: errors.append(str(error)))
        directory = f"{origin}/api/projects/{project_id}/drawings"

        def click(selector):
            item = page.locator(selector)
            (item.tap if touch else item.click)()

        def open_section(revision, sid, name, searches):
            if page.locator("#contents-panel").is_hidden():
                click("#open-contents")
            assert page.locator("#sheet-view").is_hidden()
            selector = f'#contents-views button[data-content-key="section-sheet:{sid}"]'
            for query in searches:
                page.locator("#contents-search").fill(query)
                expect(page.locator(selector)).to_have_text(f"{sid} · {name}")
            uri = f"{directory}/{sid}?revision={revision}"
            before = len(requests)
            with page.expect_response(uri) as image:
                click(selector)
            assert image.value.ok
            expect(page.locator("#sheet-image")).to_have_attribute("data-revision", str(revision))
            expect(page.locator("#sheet-image")).to_have_attribute("data-sheet", sid)
            expect(page.locator("#sheet-image")).to_be_visible()
            expect(page.locator(f'#sheet-list button[data-sheet="{sid}"]')).to_have_attribute("aria-current", "true")
            if touch:
                expect(page.locator("#active-sheet-title")).to_be_in_viewport()
                expect(page.locator("#sheet-image")).to_be_in_viewport()
            assert [u for _, u in requests[before:] if u.startswith(directory + "/")] == [uri]
            href=f"{directory}/{sid}-section-linework.dxf?revision={revision}"
            expect(page.locator("#section-dxf-download")).to_have_attribute("href",href.removeprefix(origin))
            with page.expect_download() as file:
                click("#section-dxf-download")
            artifact=file.value
            assert artifact.suggested_filename==f"archi-{sid}-r{revision}-section-linework.dxf"
            doc=ezdxf.read(StringIO(artifact.path().read_text("ascii")))
            assert doc.units==4 and len(doc.modelspace())==8
            assert all(e.dxftype()=="LWPOLYLINE" and e.closed for e in doc.modelspace())
            assert not doc.audit().errors
            side="NORTH" if sid=="C301" else "EAST"
            exterior=[e for e in doc.modelspace() if e.dxf.layer.endswith("_OUTSIDE_"+side)]
            assert len(exterior)==1
            assert min(y for x,y in exterior[0].get_points("xy"))==2070

            download = f"{directory}/{sid}.pdf?revision={revision}"
            expect(page.locator("#sheet-single-download")).to_have_attribute("href", download.removeprefix(origin))
            response = context.request.get(download)
            assert response.ok
            with fitz.open(stream=response.body(), filetype="pdf") as pdf:
                assert len(pdf) == 1
                text = pdf[0].get_text()
                assert sid in text and f"REV {revision}" in text
                assert pdf[0].get_drawings() and not pdf[0].get_images()

        page.goto(f"{origin}/?project={project_id}")
        expect(page.locator("#revision")).to_have_attribute("data-revision", "2")
        open_section(2, "C301", "North–south section", ["north-south section", "north south", "c301"])
        page.screenshot(path=out / f"section-{width}.png")
        click("#workspace-model")
        assert page.locator("#section-dxf-download").get_attribute("href") is None
        click("#open-history")
        click('#history-list button[data-open-revision="1"]')
        expect(page.locator("#revision")).to_have_attribute("data-revision", "1")
        click("#workspace-plan")
        open_section(1, "C302", "East–west section", ["east-west section", "east west", "c302"])
        page.locator("#contents-search").fill("")
        click('#sheet-list button[data-sheet="C101"]')
        expect(page.locator("#section-dxf-download")).to_be_hidden()
        failed=f"{directory}/C301?revision=1"
        page.route(failed, lambda route: route.abort())
        click('#sheet-list button[data-sheet="C301"]')
        expect(page.locator("#sheet-load")).to_contain_text("could not load")
        expect(page.locator("#section-dxf-download")).to_be_hidden()
        expect(page.locator("#sheet-single-download")).to_be_visible()
        page.unroute(failed)
        click("#workspace-model")
        catalog=f"{directory}?revision=1"
        def tamper(route):
            response=route.fetch()
            data=response.json()
            for item in data["sheets"]:
                if item["id"]=="C301": item["section_dxf_url"]=item["section_dxf_url"].replace("revision=1","revision=2")
                if item["id"]=="C302": del item["section_dxf_url"]
            route.fulfill(response=response,json=data)
        page.route(catalog,tamper)
        open_section_without_dxf = '#contents-views button[data-content-key="section-sheet:C301"]'
        if page.locator("#contents-panel").is_hidden():
            click("#open-contents")
        page.locator("#contents-search").fill("C301")
        click(open_section_without_dxf)
        page.locator("#contents-search").fill("")
        expect(page.locator("#sheet-image")).to_be_visible()
        expect(page.locator("#section-dxf-download")).to_be_hidden()
        click('#sheet-list button[data-sheet="C302"]')
        expect(page.locator("#sheet-image")).to_be_visible()
        expect(page.locator("#section-dxf-download")).to_be_hidden()
        assert not errors and all(method == "GET" for method, _ in requests), (errors, requests)
        assert page.evaluate("innerWidth===document.documentElement.scrollWidth")
        print(f"PASS {width}px: Model R2 C301, archived Plan R1 C302, native DXFs and vector PDFs; Preview errors, missing or crossed capability hidden; no writes", flush=True)


if __name__ == "__main__":
    out = Path(sys.argv[1]).resolve()
    out.mkdir()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        store = Path(tmp) / "projects"
        store.mkdir(mode=0o700)
        snapshot = lambda: {str(p): (sha256(p.read_bytes()).digest(), p.stat().st_mtime_ns)
                            for p in store.rglob("*") if p.is_file()}
        proc = subprocess.Popen([sys.executable, "-B", str(ROOT / "archi/app.py"),
                                 "--port", "0", "--data", str(store)], stdout=subprocess.PIPE, text=True)
        try:
            origin = proc.stdout.readline().strip().split()[-1]
            assert origin.startswith("http://127.0.0.1:")
            api = pw.request.new_context(base_url=origin)
            brief = CASES[0][1]
            offer = api.post("/api/brief/preview", data={"brief": brief})
            assert offer.ok, offer.text()
            created = api.post("/api/projects/from-brief",
                               data={"brief": brief, "review_token": offer.json()["review_token"]})
            assert created.ok, created.text()
            pid = created.json()["id"]
            at = f"/api/projects/{pid}"
            edit = {"revision": 1, "instruction": "Move the entrance to the north side"}
            offer = api.post(at + "/chat/propose", data=edit)
            assert offer.ok, offer.text()
            saved = api.post(at + "/chat/apply", data={**edit, "proposal_token": offer.json()["proposal_token"]})
            assert saved.ok and saved.json()["revision"] == 2, saved.text()
            api.dispose()
            before = snapshot()
            browser = pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"])
            for touch in (False, True):
                check(browser, origin, pid, touch, out)
                assert snapshot() == before
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=60)
