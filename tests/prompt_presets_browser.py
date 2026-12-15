"""Loopback-only real browser preset test. No private files or existing projects."""
import hashlib
import json
import os
from pathlib import Path
from select import select
import subprocess
import sys
from playwright.sync_api import expect, sync_playwright
from v4_shift_browser import drawing

ROOT=Path(__file__).resolve().parents[1]
TEXT="Move doorway D65 180 mm east"
NAME="Move primary doorway"
KEY="archi.prompt-presets.v1"


def snapshot(path):
    return {p.relative_to(path):(hashlib.sha256(p.read_bytes()).hexdigest(),p.stat().st_mtime_ns)
            for p in path.rglob("*") if p.is_file()}


def run(out,width):
    out.mkdir(mode=0o700)
    store=out/"synthetic-store"
    store.mkdir(mode=0o700)
    env=dict(os.environ,STUDIO_ASTRA_VERIFY="0",PYTHONDONTWRITEBYTECODE="1")
    process=subprocess.Popen([sys.executable,"-B",str(ROOT/"archi/app.py"),"--port","0","--data",str(store)],
                             cwd=ROOT,env=env,stdout=subprocess.PIPE,text=True)
    try:
        assert select([process.stdout],[],[],120)[0]
        origin=process.stdout.readline().strip().split()[-1]
        assert origin.startswith("http://127.0.0.1:")
        expect.set_options(timeout=25000)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],args=["--no-sandbox"])
            touch=width==390
            ctx=browser.new_context(viewport={"width":width,"height":844 if touch else 950},
                                    has_touch=touch,is_mobile=touch)
            page=ctx.new_page()
            page.set_default_timeout(25000)
            if touch:
                page.add_init_script("""window.trustedTaps=0;window.addEventListener('pointerdown',
                  e=>{if(e.isTrusted&&e.pointerType==='touch')window.trustedTaps++},true);""")
            posts=[];errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.on("request",lambda r:posts.append(r.url) if r.method=="POST" else None)
            el=page.locator
            def hit(selector):
                if touch:el(selector).tap()
                else:el(selector).click()
            page.goto(origin)
            def expand():
                if not el("#preset-choice").is_visible():hit("#prompt-presets summary")
            def import_fixture():
                if not el("#source-section").is_visible():hit("#new-model")
                if not el("#upload-form").is_visible():hit("#mode-upload")
                el("#pdf-file").set_input_files({"name":"synthetic-v4.dxf","mimeType":"application/dxf","buffer":drawing()})
                if not el("#protect-import").is_checked():el("#protect-import").check()
                with page.expect_response(lambda r:r.url==origin+"/api/projects" and r.request.method=="POST") as response:
                    hit("#upload-button")
                assert response.value.status==201
                expect(el("#revision")).to_have_attribute("data-revision","1")
                return response.value.json()["id"]
            def review(pid):
                with page.expect_response(origin+"/api/projects/"+pid+"/chat/propose") as response:
                    hit("#plan-edit")
                assert response.value.status==200
                expect(el("#chat-save")).to_be_visible()
            first=import_fixture()
            frozen=snapshot(store/first)
            expand()
            el("#instruction").fill(TEXT)
            review(first)
            p=len(posts)
            el("#preset-title").fill(NAME)
            hit("#preset-save")
            expect(el("#preset-status")).to_contain_text("Preset saved")
            expect(el("#instruction-preview")).to_be_hidden()
            assert len(posts)==p and snapshot(store/first)==frozen
            review(first)
            p=len(posts)
            hit("#preset-use")
            expect(el("#instruction-preview")).to_be_hidden()
            assert len(posts)==p and snapshot(store/first)==frozen
            el("#instruction").fill("Unsent other text")
            hit("#preset-use")
            expect(el("#instruction")).to_have_value("Unsent other text")
            expect(el("#preset-status")).to_contain_text("draft is still")
            assert len(posts)==p
            page.reload()
            expect(el("#revision")).to_have_attribute("data-revision","1")
            expand()
            el("#preset-choice").select_option(NAME)
            assert el("#preset-choice").input_value()==NAME
            second=import_fixture()
            assert second!=first
            expect(el("#instruction")).to_have_value("")
            expand()
            el("#preset-choice").select_option(NAME)
            p=len(posts)
            hit("#preset-use")
            expect(el("#instruction")).to_have_value(TEXT)
            assert len(posts)==p
            assert page.evaluate("innerWidth")==width
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            if touch:el("#prompt-presets").scroll_into_view_if_needed()
            page.screenshot(path=out/"synthetic-preset-reuse.png",full_page=not touch)
            taps=page.evaluate("window.trustedTaps??0")
            if touch:assert taps>=3 and page.evaluate("navigator.maxTouchPoints")>0
            review(second)
            assert len(posts)==p+1
            with page.expect_response(origin+"/api/projects/"+second+"/chat/apply") as response:
                hit("#chat-save")
            assert response.value.status==201
            next_=response.value.json()
            expect(el("#revision")).to_have_attribute("data-revision","2")
            assert next_["policy"]=={"exterior_locked":True} and snapshot(store/first)==frozen
            expand()
            el("#preset-choice").select_option(NAME)
            p=len(posts)
            hit("#preset-remove")
            expect(el("#preset-status")).to_contain_text("removed")
            page.reload()
            expand()
            assert NAME not in el("#preset-choice option").all_text_contents()
            page.evaluate("([key])=>localStorage.setItem(key,'{')",[KEY])
            page.reload()
            expand()
            hit("#preset-use")
            expect(el("#instruction")).to_have_value("What assumptions are we using?")
            el("#preset-title").fill("Should not overwrite")
            hit("#preset-save")
            expect(el("#preset-status")).to_contain_text("unavailable")
            assert page.evaluate("key=>localStorage.getItem(key)",KEY)=="{"
            assert len(posts)==p and not errors,errors
            assert snapshot(store/first)==frozen
            browser.close()
    finally:
        process.terminate()
        process.wait(timeout=60)
    print(json.dumps({"width":width,"trusted_taps":taps,"two_locked_synthetic_projects":True,"save_and_reuse_no_request":True,
                      "active_preview_invalidated":True,"only_explicit_model_save":True,
                      "source_project_unchanged":True,"malformed_storage_rejected":True}))


if __name__=="__main__":
    if not __debug__:raise SystemExit("Assertions are required")
    width=int(sys.argv[2]) if len(sys.argv)>2 else 1440
    if width not in (1440,390):raise SystemExit("Use 1440 desktop or 390 emulated touch")
    run(Path(sys.argv[1]).resolve(),width)
