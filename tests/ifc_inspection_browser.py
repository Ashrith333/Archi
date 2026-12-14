"""Run python -B tests/ifc_inspection_browser.py OUTPUT_NEW_DIRECTORY."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from playwright.sync_api import expect, sync_playwright
from test_ifc_inspection import fixture, multi


def exercise(browser,url,out,touch):
    tag="touch" if touch else "desktop"
    ctx=browser.new_context(viewport={"width":390 if touch else 1440,"height":844 if touch else 1000},
                            is_mobile=touch,has_touch=touch)
    page=ctx.new_page()
    page.set_default_timeout(60000)
    errors=[]
    writes=[]
    page.on("pageerror",lambda err:errors.append(str(err)))
    page.on("request",lambda req:writes.append(req.url) if req.method=="POST" else None)
    endpoint=url+"/api/ifc-inspection"
    def el(s):return page.locator("#"+s)
    def hit(s):
        if touch:el(s).tap()
        else:el(s).click()
    def choose(data):
        el("pdf-file").set_input_files({"name":"test.ifc","mimeType":"application/x-step","buffer":data})
        expect(el("inspect-ifc-panel")).to_be_hidden()
        expect(el("inspect-ifc-button")).to_be_visible()
    def inspect(match):
        with page.expect_response(endpoint) as response:
            hit("inspect-ifc-button")
        assert response.value.status==200
        record=response.value.json()
        assert record["profile_match"] is match and record["committed"] is False
        expect(el("inspect-ifc-status")).to_contain_text("Matches" if match else "Cannot build")
    try:
        page.goto(url+"/")
        if not el("upload-form").is_visible():hit("mode-upload")
        choose(multi())
        inspect(False)
        expect(el("inspect-ifc-rows").locator("li")).to_have_count(2)
        expect(el("inspect-ifc-note")).to_contain_text("Not directly assigned")
        expect(el("inspect-ifc-summary")).to_contain_text("2 storeys")
        el("inspect-ifc-panel").scroll_into_view_if_needed()
        assert el("inspect-ifc-panel").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        page.screenshot(path=str(out/(tag+"-ifc.png")))
        choose(fixture.make_source())
        inspect(True)
        expect(el("inspect-ifc-rows").locator("li")).to_have_count(1)
        expect(el("inspect-ifc-note")).not_to_contain_text("Not directly assigned")
        el("pdf-file").set_input_files([])
        expect(el("inspect-ifc-panel")).to_be_hidden()
        expect(el("inspect-ifc-button")).to_be_hidden()
        assert writes==[endpoint,endpoint],writes
        assert not errors,errors
        print(tag,"PASS two storeys review only; single storey eligible; cleared; no build",flush=True)
    finally:
        ctx.close()


if __name__=="__main__":
    assert __debug__
    out=Path(sys.argv[1]).resolve()
    out.mkdir()
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as temp,sync_playwright() as pw:
        store=Path(temp)/"projects";store.mkdir(mode=0o700)
        proc=subprocess.Popen([sys.executable,"-B",str(root/"archi/app.py"),"--port","0","--data",str(store)],
                              stdout=subprocess.PIPE,text=True)
        try:
            origin=proc.stdout.readline().strip().split()[-1]
            assert origin.startswith("http://127.0.0.1:")
            snapshot=lambda:{p.relative_to(store):p.read_bytes() if p.is_file() else None for p in store.rglob("*")}
            initial=snapshot()
            browser=pw.chromium.launch(executable_path=os.environ.get("ARCHI_CHROMIUM","/usr/bin/chromium"),
                                       timeout=60000,args=["--no-sandbox"])
            for touch in (False,True):
                exercise(browser,origin,out,touch)
                assert snapshot()==initial
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=60)
