"""Explicit opt-in local browser proof. Run from a clean test project only."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import expect,sync_playwright
from test_six_ifc_http import SixIFC,FLAG,SAVE,ACK
from six_ifc_receipt import receipt

def run(o):
    fixture=SixIFC('test_download')
    fixture.setUp()
    try:
        fixture.server(SAVE,FLAG,"--enable-six-room-plan-a3","--enable-six-room-plan-dxf")
        pid,at,_,draft=fixture.seed()
        fixture.confirm(at+"/six-room-save",draft,ACK)
        step=fixture.call(at+"/export/step?revision=3")
        before=fixture.snapshot()
        o.out.mkdir(parents=True,exist_ok=True)
        (o.out/"source.step").write_bytes(step)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=str(o.chromium.resolve()),args=["--no-sandbox","--disable-dev-shm-usage"])
            expect.set_options(timeout=120000)
            for width in ([o.width] if o.width else (1440,390)):
                folder=o.out/str(width)
                folder.mkdir(exist_ok=True)
                page=browser.new_page(viewport={"width":width,"height":900 if width==1440 else 844},
                                      is_mobile=width==390,has_touch=width==390,accept_downloads=True)
                page.set_default_timeout(180000)
                errors=[];writes=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.on("request",lambda r:writes.append(r.method) if r.method not in ("GET","HEAD") else None)
                loc=page.locator
                def click(sel):
                    target=loc(sel)
                    expect(target).to_be_enabled()
                    target.scroll_into_view_if_needed()
                    target.tap() if width==390 else target.click()
                def inspect(key):
                    if loc("#open-"+key).get_attribute("aria-expanded")!="true":
                        click("#open-"+key)
                page.goto(fixture.origin+"/?project="+pid)
                link=loc("#export-split-ifc")
                expect(loc("#revision")).to_have_attribute("data-revision","3")
                inspect("export")
                expect(link).to_be_visible()
                expect(link).to_contain_text("7 unfilled openings")
                assert link.get_attribute("href").endswith(at+"/export/split-ifc?revision=3")
                for selector in ("#export-split-plan-a3","#export-split-plan-dxf"):
                    expect(loc(selector)).to_be_visible()
                expect(loc("#export-ifc")).to_be_hidden()
                link.scroll_into_view_if_needed()
                page.screenshot(path=str(folder/"export.png"))
                with page.expect_download(timeout=180000) as event:
                    click("#export-split-ifc")
                download=event.value
                assert download.suggested_filename=="archi-six-room-r3-concept.ifc"
                path=folder/download.suggested_filename
                download.save_as(path)
                report=receipt(path.read_bytes(),step)
                inspect("history")
                click('[data-open-revision="2"]')
                expect(loc("#revision")).to_have_attribute("data-revision","2")
                inspect("export")
                expect(link).to_be_hidden()
                assert link.get_attribute("href") is None and link.get_attribute("download") is None
                click("#return-latest")
                expect(loc("#revision")).to_have_attribute("data-revision","3")
                inspect("export")
                expect(link).to_be_visible()
                assert before==fixture.snapshot() and not errors and not writes,(errors,writes)
                page.close()
                (folder/"receipt.json").write_text(json.dumps(report,indent=2))
                print("PASS",width,download.suggested_filename,report["sha256"],flush=True)
            browser.close()
    finally:
        fixture.doCleanups()

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--width",type=int,choices=(390,1440))
    run(parser.parse_args())
