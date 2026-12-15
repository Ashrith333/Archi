"""Trusted desktop/touch workflow for exact printable 1:50, local synthetic data only."""
import os
from pathlib import Path
from select import select
import subprocess
import sys
from tempfile import TemporaryDirectory

import fitz
from playwright.sync_api import expect, sync_playwright

from sheet_revision_pair_browser import snapshot
from test_actual_scale_sheet import K, PRINT, line
from test_orthogonal_sheet_set import RECT


def run(pw,browser,origin,store,out,width):
    touch=width==390
    api=pw.request.new_context(base_url=origin,timeout=60000)
    contexts=[]
    project=api.post("/api/projects/from-brief",data={"brief":RECT})
    assert project.status==201,project.body()
    pid=project.json()["id"]
    route=f"/api/projects/{pid}"
    original=snapshot(store/pid/"revision-1")
    def reopen():
        ctx=browser.new_context(accept_downloads=True,has_touch=touch,is_mobile=touch,
                                viewport={"width":width,"height":844 if touch else 950})
        contexts.append(ctx)
        ctx.route("**/*",lambda req:req.continue_() if req.request.url.startswith(origin+"/") else req.abort())
        page=ctx.new_page(); page.set_default_timeout(30000)
        page.add_init_script("""document.addEventListener('pointerdown', e=>{
          if(e.target.closest('#custom-sheet-export'))window.exportPointer=e.isTrusted&&e.pointerType;
        },true);""")
        page.goto(origin+"/?project="+pid)
        expect(page.locator("#revision")).to_have_attribute("data-revision","1")
        hit(page,"#workspace-sheets")
        hit(page,"#custom-sheet summary")
        expect(page.locator("#custom-sheet-form")).to_be_visible()
        return page
    def hit(page,selector):
        node=page.locator(selector)
        (node.tap if touch else node.click)()
    try:
        p=reopen()
        p.locator("#custom-sheet-layout").select_option("single-1-50")
        p.locator("#custom-sheet-first").select_option("A101")
        p.locator("#custom-sheet-title").fill("Actual-size plan")
        expect(p.locator("#custom-sheet-second")).to_be_hidden()
        expect(p.locator("#custom-sheet-third")).to_be_hidden()
        expect(p.locator("#custom-sheet-print")).to_contain_text(PRINT)
        hit(p,"#custom-sheet-save")
        expect(p.locator("#custom-sheet-status")).to_contain_text("The model is unchanged.")
        p.locator("#custom-sheet-layout").select_option("stacked")
        expect(p.locator("#custom-sheet-print")).to_be_hidden()
        expect(p.locator("#custom-sheet-second")).to_be_visible()
        contexts[-1].close()
        p=reopen()
        expect(p.locator("#custom-sheet-layout")).to_have_value("single-1-50")
        expect(p.locator("#custom-sheet-first")).to_have_value("A101")
        expect(p.locator("#custom-sheet-second")).to_be_hidden()
        expect(p.locator("#custom-sheet-status")).to_contain_text("Project layout reopened.")
        p.locator("#custom-sheet").screenshot(path=out/f"actual-1-50-{width}.png")
        with p.expect_download(timeout=45000) as event:hit(p,"#custom-sheet-export")
        assert p.evaluate("window.exportPointer")==("touch" if touch else "mouse")
        path=out/f"actual-1-50-{width}.pdf"
        event.value.save_as(path)
        with fitz.open(path) as doc:
            assert len(doc)==1 and PRINT in doc[0].get_text() and not doc[0].get_images()
            assert abs(doc[0].rect.width/K-594)<.001
            ruler=(87+420-210/K,61.5+297-75/K)
            assert abs(line(doc[0],ruler,(ruler[0]+50,ruler[1]))-50)<.01
        # A stale browser cannot obtain a scaled PDF after the real project head advances.
        command={"revision":1,"instruction":"Move D38 800 mm north"}
        offer=api.post(route+"/chat/propose",data=command)
        assert offer.status==200,offer.body()
        edit=api.post(route+"/chat/apply",data={**command,"proposal_token":offer.json()["proposal_token"]})
        assert edit.status==201 and edit.json()["revision"]==2,edit.body()
        with p.expect_response(lambda x:x.url.endswith("/compose-sheet.pdf")) as response:hit(p,"#custom-sheet-export")
        assert response.value.status==409
        expect(p.locator("#custom-sheet-status")).to_contain_text("Open the latest revision or use a Fit layout")
        assert snapshot(store/pid/"revision-1")==original
        print(f"PASS {width}: saved mode reopens, trusted export prints actual 50 mm ruler, stale request rejected with no CAD rewrite.",flush=True)
    finally:
        for ctx in reversed(contexts):ctx.close()
        api.dispose()


if __name__=="__main__":
    out=Path(sys.argv[1]).resolve(); out.mkdir(mode=0o700)
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        store=Path(tmp)/"store"; store.mkdir(mode=0o700)
        app=Path(__file__).resolve().parents[1]/"archi/app.py"
        server=subprocess.Popen([sys.executable,"-B",str(app),"--host","127.0.0.1","--port","0",
                                 "--data",str(store)],stdout=subprocess.PIPE,text=True,
                                 env=dict(os.environ,STUDIO_ASTRA_VERIFY="0"))
        try:
            assert select([server.stdout],[],[],90)[0]
            origin=server.stdout.readline().strip().split()[-1]
            assert origin.startswith("http://127.0.0.1:")
            browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],args=["--enable-unsafe-swiftshader"])
            try:
                for width in (1440,390):run(pw,browser,origin,store,out,width)
            finally:
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=30)
            server.stdout.close()
