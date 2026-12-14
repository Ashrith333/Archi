"""Synthetic R5 locked villa. Run python -B tests/single_sheet_browser.py NEW_OUTPUT_DIR."""
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import os, sys, subprocess
import fitz
from playwright.sync_api import sync_playwright, expect
from v4_shift_browser import ROOT, DOORS, MOVE, drawing, TIMEOUT


def seed(api):
    result=api.post("/api/projects",multipart={"dxf":{"name":"synthetic.dxf",
                    "mimeType":"application/dxf","buffer":drawing()}})
    assert result.status==201,result.status
    pid=result.json()["id"]
    at="/api/projects/"+pid
    for n,phrase in enumerate((*DOORS,MOVE),1):
        ask={"instruction":phrase,"revision":n}
        review=api.post(at+"/chat/propose",data=ask)
        assert review.status==200,review.status
        approval=dict(ask,proposal_token=review.json()["proposal_token"])
        saved=api.post(at+"/chat/apply",data=approval)
        assert saved.status==201 and saved.json()["revision"]==n+1
    assert saved.json()["policy"]["exterior_locked"] is True
    return pid


def check(browser,root,pid,width,out):
    touch=width==390
    ctx=browser.new_context(accept_downloads=True,has_touch=touch,is_mobile=touch,
                            viewport={"width":width,"height":844 if touch else 950})
    page=ctx.new_page()
    page.set_default_timeout(TIMEOUT)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:errors.append("Unexpected POST") if r.method=="POST" else None)
    page.add_init_script("""document.addEventListener("pointerdown",e=>{
        if(e.target.closest("#sheet-single-download"))window.lastInput=e.isTrusted&&e.pointerType;
    },true)""")
    el=page.locator
    def click(s):
        (el(s).tap if touch else el(s).click)()
    def get(sid,n,ortho=False):
        path="/api/projects/"+pid+"/drawings/"+("orthogonal/" if ortho else "")+sid+".pdf?revision="+str(n)
        link=el("#sheet-single-download")
        expect(link).to_have_attribute("href",path)
        expect(el("#sheet-image")).to_have_attribute("data-sheet",sid)
        expect(el("#sheet-image")).to_have_attribute("data-revision",str(n))
        expect(el("#sheet-image")).to_be_visible()
        link.scroll_into_view_if_needed()
        assert page.evaluate("innerWidth===document.documentElement.scrollWidth")
        page.screenshot(path=out/f"{sid}-r{n}-{width}.png")
        with page.expect_download() as event:
            click("#sheet-single-download")
        assert page.evaluate("window.lastInput")==("touch" if touch else "mouse")
        d=event.value
        assert d.suggested_filename==f"archi-{sid}-r{n}.pdf",d.suggested_filename
        filename=out/f"{width}-{d.suggested_filename}"
        d.save_as(filename)
        with fitz.open(filename) as pdf:
            assert len(pdf)==1
            p=pdf[0]
            assert not p.get_images() and p.get_drawings()
            assert abs(p.rect.width*25.4/72-420)<.01 and abs(p.rect.height*25.4/72-297)<.01
            text=p.get_text()
            assert text.startswith(sid) and "REV "+str(n) in text and "1:50" in text
            if sid=="A101":
                k=50*25.4/72
                rects=[d["rect"] for d in p.get_drawings() if d["fill"] is not None]
                assert abs((max(r.x1 for r in rects)-min(r.x0 for r in rects))*k-9000)<.1
                assert abs((max(r.y1 for r in rects)-min(r.y0 for r in rects))*k-6500)<.1
                center=3250 if n==5 else 3000
                assert any(abs((r.x0-125)*k-200)<.1 and abs((r.x1-125)*k-3205)<.1
                           and abs((p.rect.height-r.y1-200)*k-(center-60))<.1 for r in rects)
        print("PASS",width,sid,n,sha256(filename.read_bytes()).hexdigest(),flush=True)
    try:
        page.goto(root+"/?project="+pid)
        expect(el("#revision")).to_have_attribute("data-revision","5")
        click("#workspace-sheets")
        get("A101",5)
        click("#sheet-orthogonal")
        get("A302",5,True)
        click("#sheet-orthogonal")
        expect(el("#sheet-single-download")).to_contain_text("A101")
        click("#open-history")
        click('[data-open-revision="4"]')
        expect(el("#revision")).to_have_attribute("data-revision","4")
        click("#workspace-sheets")
        get("A101",4)
        assert not errors,errors
    except Exception:
        page.screenshot(path=out/f"error-{width}.png")
        raise
    finally:ctx.close()


if __name__=="__main__":
    assert __debug__
    out=Path(sys.argv[1]).resolve()
    out.mkdir()
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        store=Path(tmp)/"projects"
        store.mkdir(mode=0o700)
        def snapshot():
            return {p:(sha256(p.read_bytes()).digest(),p.stat().st_mtime_ns) for p in store.rglob("*") if p.is_file()}
        server=subprocess.Popen([sys.executable,"-B",str(ROOT/"archi/app.py"),"--port","0","--data",str(store)],
                                stdout=subprocess.PIPE,text=True)
        try:
            root=server.stdout.readline().strip().split()[-1]
            assert root.startswith("http://127.0.0.1:")
            expect.set_options(timeout=TIMEOUT)
            api=pw.request.new_context(base_url=root,timeout=TIMEOUT)
            pid=seed(api)
            api.dispose()
            before=snapshot()
            browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],args=["--enable-unsafe-swiftshader"])
            for width in (1440,390):
                check(browser,root,pid,width,out)
                assert snapshot()==before
            browser.close()
            print("PASS unchanged project bytes and mtimes",flush=True)
        finally:
            server.terminate()
            server.wait(timeout=60)
