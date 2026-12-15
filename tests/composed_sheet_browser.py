"""Desktop/mobile project layout save and reopen in a fresh browser profile."""
import os
from pathlib import Path
from select import select
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from sheet_revision_pair_browser import snapshot
from test_composed_sheet import verify_pdf
from test_orthogonal_sheet_set import RECT


def exercise(browser, api, route, origin, width, out):
    mobile=width==390
    def new_context():
        ctx=browser.new_context(accept_downloads=True,has_touch=mobile,is_mobile=mobile,
                                viewport={"width":width,"height":844 if mobile else 950})
        ctx.route("**/*",lambda req:req.continue_() if req.request.url.startswith(origin+"/") else req.abort())
        return ctx
    ctx=new_context()
    errors=[]
    def hit(page,selector):
        node=page.locator(selector)
        (node.tap if mobile else node.click)()
    def open_page(revision=1):
        page=ctx.new_page()
        page.set_default_timeout(45000)
        page.on("pageerror",lambda err:errors.append(str(err)))
        page.on("request",lambda x:errors.append(x.url) if x.method!="GET"
                and not (x.method=="POST" and x.url.endswith(("/compose-sheet.pdf","/compose-sheet/layout"))) else None)
        page.add_init_script("""document.addEventListener("pointerdown", e=>{
          if(e.target.closest("#custom-sheet-export"))window.exportPointer=e.isTrusted&&e.pointerType;
        },true);""")
        page.goto(origin+"/?project="+route.rsplit("/",1)[1])
        expect(page.locator("#revision")).to_have_attribute("data-revision",str(revision))
        for selector in ("#workspace-sheets","#custom-sheet summary"):
            hit(page,selector)
        expect(page.locator("#custom-sheet-form")).to_be_visible()
        return page
    try:
        first=open_page()
        title=f"Drawing review {width}"
        first.locator("#custom-sheet-title").fill(title)
        for slot,key in zip(("first","second","third"),("A302","A101","A401"),strict=True):
            first.locator("#custom-sheet-"+slot).select_option(key)
        save=first.locator("#custom-sheet-save")
        (save.tap if mobile else save.click)()
        expect(first.locator("#custom-sheet-status")).to_contain_text("Project layout saved for R1")
        ctx.close()  # reopen in a clean browser context with no localStorage

        ctx=new_context()
        page=open_page()
        assert page.evaluate("Object.keys(localStorage).every(k=>!k.startsWith('archi:composed-sheet:'))")
        expect(page.locator("#custom-sheet-status")).to_contain_text("Project layout reopened")
        expect(page.locator("#custom-sheet-title")).to_have_value(title)
        expect(page.locator("#custom-sheet-first")).to_have_value("A302")
        expect(page.locator("#custom-sheet-second")).to_have_value("A101")
        expect(page.locator("#custom-sheet-third")).to_have_value("A401")
        assert page.evaluate("innerWidth===document.documentElement.scrollWidth")
        page.locator("#custom-sheet").screenshot(path=out/f"composer-{width}.png")
        export=page.locator("#custom-sheet-export")
        with page.expect_download(timeout=45000) as event:
            (export.tap if mobile else export.click)()
        assert page.evaluate("window.exportPointer")==("touch" if mobile else "mouse")
        pdf=out/f"compose-{width}.pdf"
        assert event.value.suggested_filename=="archi-custom-sheet-r1.pdf"
        event.value.save_as(pdf)
        verify_pdf(pdf.read_bytes(),title=title,revision=1,views=["A302","A101","A401"])
        expect(page.locator("#custom-sheet-status")).to_contain_text("Custom sheet downloaded")
        assert not errors,errors
        print(f"PASS {width}: trusted input, project layout reopened in a clean profile, one-page A2 vector PDF",flush=True)
        if not mobile:
            draft={"revision":1,"instruction":"Move D38 800 mm north"}
            proposal=api.post(route+"/chat/propose",data=draft)
            assert proposal.status==200,proposal.body()
            applied=api.post(route+"/chat/apply",data={**draft,"proposal_token":proposal.json()["proposal_token"]})
            assert applied.status==201 and applied.json()["revision"]==2,applied.body()
            # The still-open R1 browser has a stale model head. It cannot save.
            with page.expect_response(lambda r:r.url.endswith("/compose-sheet/layout")) as stale:
                hit(page,"#custom-sheet-save")
            assert stale.value.status==409,stale.value.body()
            expect(page.locator("#custom-sheet-status")).to_contain_text("A newer model revision")
            hit(page,"#custom-sheet summary")
            hit(page,"#custom-sheet summary")
            expect(page.locator("#custom-sheet-status")).to_contain_text("R1 (archived) · Project layout reopened")
            expect(page.locator("#custom-sheet-title")).to_have_value(title)
            new=open_page(2)
            expect(new.locator("#custom-sheet-title")).to_have_value("Design review")
            hit(new,"#open-history")
            hit(new,'#history-list [data-open-revision="1"]')
            expect(new.locator("#revision")).to_have_attribute("data-revision","1")
            # The Sheets canvas can remain selected while History owns the inspector.
            hit(new,"#workspace-sheets")
            expect(new.locator("#sheets-panel")).to_be_visible()
            expect(new.locator("#custom-sheet-form")).to_be_hidden()
            hit(new,"#custom-sheet summary")
            expect(new.locator("#custom-sheet-status")).to_contain_text("R1 (archived) · Project layout reopened")
            expect(new.locator("#custom-sheet-title")).to_have_value(title)
            assert not errors,errors
            print("PASS desktop: stale browser head rejected; R2 doesn't inherit; R1 archive reopens its own layout",flush=True)
    finally:
        ctx.close()


if __name__=="__main__":
    out=Path(sys.argv[1]).resolve()
    out.mkdir(mode=0o700)
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        store=Path(tmp)/"store";store.mkdir(mode=0o700)
        app=Path(__file__).resolve().parents[1]/"archi"/"app.py"
        runner=subprocess.Popen([sys.executable,"-B",str(app),"--host","127.0.0.1","--port","0",
                                 "--data",str(store)],stdout=subprocess.PIPE,text=True,
                                 env=dict(os.environ,STUDIO_ASTRA_VERIFY="0"))
        try:
            assert select([runner.stdout],[],[],90)[0]
            origin=runner.stdout.readline().strip().split()[-1]
            assert origin.startswith("http://127.0.0.1:")
            api=pw.request.new_context(base_url=origin,timeout=60000)
            browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],args=["--enable-unsafe-swiftshader"])
            try:
                for width in (1440,390):
                    created=api.post("/api/projects/from-brief",data={"brief":RECT})
                    assert created.status==201,created.body()
                    pid=created.json()["id"]
                    route="/api/projects/"+pid
                    before=snapshot(store/pid/"revision-1")
                    exercise(browser,api,route,origin,width,out)
                    assert snapshot(store/pid/"revision-1")==before
                    saved=store/".archi-composed-layouts-v1"/f"{pid}-r1.json"
                    assert saved.is_file() and saved.stat().st_mode&0o777==0o600
                print("PASS immutable CAD revision; only explicitly saved local layout sidecar added",flush=True)
            finally:
                browser.close()
                api.dispose()
        finally:
            runner.terminate()
            runner.wait(timeout=30)
            runner.stdout.close()
