"""Trusted desktop-and-touch V38 synthetic A101 plain-note UI round trip."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

import fitz
from playwright.sync_api import expect,sync_playwright
from test_a101_redline import annotate
from test_orthogonal_sheet_set import RECT

cli=argparse.ArgumentParser(description=__doc__)
cli.add_argument("--chromium",type=Path,required=True)
cli.add_argument("--output",type=Path,required=True)
opts=cli.parse_args()
out=opts.output.resolve()
app=Path(__file__).resolve().parents[1]/"archi"/"app.py"
def files(root):
    return {str(p.relative_to(root)):sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}
def good(response):
    assert response.ok,(response.status,response.text()[:400])
    return response
with tempfile.TemporaryDirectory() as folder,sync_playwright() as pw:
    store=Path(folder)/"projects"
    server=subprocess.Popen([sys.executable,"-B",str(app),"--port","0","--data",str(store)],text=True,stdout=subprocess.PIPE)
    try:
        first=server.stdout.readline().strip()
        origin=first.split()[-1]
        assert origin.startswith("http://127.0.0.1:"),first
        api=pw.request.new_context(base_url=origin)
        browser=pw.chromium.launch(executable_path=str(opts.chromium.resolve()),args=["--no-sandbox"])
        out.mkdir(parents=True,exist_ok=True)
        for width in (1440,390):
            def press(loc):
                if width==390:loc.tap(timeout=27000)
                else:loc.click(timeout=27000)
            def project():
                return good(api.post("/api/projects/from-brief",data={"brief":RECT})).json()["id"]
            pid,twin=project(),project()
            at="/api/projects/"+pid
            original=good(api.get(at+"/drawings/orthogonal/A101.pdf?revision=1")).body()
            unchanged=files(store)
            def open_panel(id):
                ctx=browser.new_context(viewport={"width":width,"height":940 if width>400 else 844},
                                        is_mobile=width==390,has_touch=width==390,accept_downloads=True)
                page=ctx.new_page()
                page.goto(origin+"/?project="+id)
                expect(page.locator("#revision")).to_have_attribute("data-revision","1",timeout=25000)
                press(page.locator("#workspace-sheets"))
                panel=page.locator("#a101-redline")
                press(panel.locator(":scope > summary"))
                expect(panel.get_by_role("link",name="Download Redline-ready A101 · PDF")).to_be_visible(timeout=20000)
                return ctx,panel
            ctx,panel=open_panel(pid)
            source=out/f"A101-redline-ready-{width}.pdf"
            with panel.page.expect_download(timeout=20000) as capture:
                press(panel.get_by_role("link",name="Download Redline-ready A101 · PDF"))
            capture.value.save_as(source)
            with fitz.open(source) as pdf:
                assert len(pdf)==1 and "REDLINE SOURCE " in pdf[0].get_text()
            annotated=out/f"A101-plain-notes-{width}.pdf"
            annotated.write_bytes(annotate(source.read_bytes(),count=2))
            upload=panel.get_by_label("Annotated A101 PDF")
            review=panel.get_by_role("button",name="Review plain notes")
            expect(review).to_be_disabled()
            upload.set_input_files(annotated)
            expect(panel.locator("#a101-redline-notes li")).to_have_count(0)
            press(review)
            expect(panel.locator("#a101-redline-status")).to_contain_text("Source verified.")
            expect(panel.locator("#a101-redline-notes li")).to_have_count(2)
            expect(panel.locator("#a101-redline-notes li").first).to_contain_text("Confirm <door> approach.")
            expect(panel.locator("#a101-redline-notes door")).to_have_count(0)
            expect(panel.locator("#a101-redline-notes li").first).to_contain_text("45.861 mm from left")
            expect(panel.locator("#a101-redline-pins span")).to_have_count(2)
            expect(panel.get_by_role("link",name="Open pinned A101 drawing")).to_have_attribute(
                "href",at+"/drawings/orthogonal/A101.pdf?revision=1")
            panel.screenshot(path=out/f"A101-redline-review-{width}.png")
            press(panel.locator(":scope > summary"))
            press(panel.locator(":scope > summary"))
            expect(review).to_be_disabled()
            expect(panel.locator("#a101-redline-notes li")).to_have_count(0)
            ctx.close()
            ctx,panel=open_panel(twin)
            panel.get_by_label("Annotated A101 PDF").set_input_files(annotated)
            press(panel.get_by_role("button",name="Review plain notes"))
            expect(panel.locator("#a101-redline-status")).to_contain_text("no longer matches this exact")
            expect(panel.locator("#a101-redline-notes li")).to_have_count(0)
            ctx.close()
            assert good(api.get(at+"/drawings/orthogonal/A101.pdf?revision=1")).body()==original
            assert unchanged==files(store)
            print(f"{width}px trusted {'touch' if width==390 else 'desktop'}: exact stamped download, visible two safe paper pins, no hidden persistence, foreign same-geometry rejected, byte-identical original/model",flush=True)
        browser.close()
    finally:
        server.terminate();server.wait(timeout=15)
