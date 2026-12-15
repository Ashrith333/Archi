"""Exercise native revision-pair browser downloads against the local synthetic project."""
import hashlib
import os
from pathlib import Path
from select import select
import subprocess
import sys
from tempfile import TemporaryDirectory

import fitz
from playwright.sync_api import expect, sync_playwright
from test_orthogonal_sheet_set import RECT


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def snapshot(root):
    return {p.relative_to(root):(sha(p.read_bytes()),p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


def seed(req):
    route="/api/projects/"+req("/api/projects/from-brief",{"brief":RECT},201)["id"]
    edit={"revision":1,"instruction":"Move D38 800 mm north"}
    proposal=req(route+"/chat/propose", edit)["proposal_token"]
    assert req(route+"/chat/apply",{**edit,"proposal_token":proposal},201)["revision"]==2
    context=dict(approach_side="north",approach_basis="user_confirmed",occupants=4,measurement_basis="concept")
    assert req(route+"/context",{"revision":2,"context":context},201)["revision"]==3
    return route


def exercise(browser,req,route,origin,width,out):
    mobile=width==390
    ctx=browser.new_context(accept_downloads=True,has_touch=mobile,is_mobile=mobile,
                            viewport={"width":width,"height":844 if mobile else 950})
    ctx.route("**/*",lambda req: req.continue_() if req.request.url.startswith(origin+"/") else req.abort())
    page=ctx.new_page()
    page.set_default_timeout(45000)
    el=page.locator
    errors=[]
    page.on("pageerror",lambda err:errors.append(str(err)))
    page.on("request",lambda r:errors.append("Unexpected write") if r.method!="GET" else None)
    page.add_init_script("""document.addEventListener("pointerdown", e=>{
         if(e.target.closest("#compare-sheet-download"))window.sheetPointer=e.isTrusted&&e.pointerType;
      },true);""")
    def click(selector):
        locator=el(selector)
        (locator.tap if mobile else locator.click)()

    def download(first,second,sheet):
        el("#compare-sheet-id").select_option(sheet)
        el("#compare-from").select_option(str(first))
        el("#compare-to").select_option(str(second))
        expect(el("#compare-sheet-note")).to_contain_text(f"R{first} then R{second}")
        assert page.evaluate("innerWidth===document.documentElement.scrollWidth")
        clicker=el("#compare-sheet-download")
        clicker.scroll_into_view_if_needed()
        with page.expect_download(timeout=45000) as event:
            click("#compare-sheet-download")
        assert page.evaluate("window.sheetPointer")==("touch" if mobile else "mouse")
        d=event.value
        assert d.suggested_filename==f"archi-{sheet}-r{first}-to-r{second}.pdf"
        name=out/f"{width}-{d.suggested_filename}"
        d.save_as(name)
        raw=name.read_bytes()
        with fitz.open(stream=raw,filetype="pdf") as pdf:
            assert len(pdf)==2
            for i,n in enumerate((first,second)):
                assert f"REV {n} / A3" in " ".join(pdf[i].get_text().split())
                assert pdf[i].get_text().startswith(sheet)
                assert pdf[i].get_drawings() and not pdf[i].get_images()
                assert abs(pdf[i].rect.width*25.4/72-420)<.01
                assert abs(pdf[i].rect.height*25.4/72-297)<.01
            direct=req(route+f"/compare-sheet/{sheet}.pdf?from_revision={first}&to_revision={second}")
            with fitz.open(stream=direct,filetype="pdf") as reference:
                assert [p.read_contents() for p in pdf]==[p.read_contents() for p in reference]
        expect(el("#compare-sheet-note")).to_contain_text(f"Downloaded {sheet}: R{first} then R{second}")
        print(f"PASS {width} {sheet} {first}>{second} {sha(raw)}",flush=True)

    try:
        page.goto(origin+"/?project="+route.rsplit("/",1)[1])
        expect(el("#revision")).to_have_attribute("data-revision","3")
        click("#open-history")
        click("#compare-tools > summary")
        # Change the choices; both downloads use historical revisions.
        download(2,1,"A101")
        el("#compare-sheet").screenshot(path=out/f"pair-a101-{width}.png")
        download(1,2,"A302")
        el("#compare-to").select_option("1")
        expect(el("#compare-sheet-download")).to_be_hidden()
        el("#compare-to").select_option("3")
        el("#compare-sheet-id").select_option("A401")
        with page.expect_response(lambda r:"/compare-sheet/A401.pdf?" in r.url) as failed:
            click("#compare-sheet-download")
        assert failed.value.status==422
        expect(el("#compare-sheet-note")).to_contain_text("different elevation")
        expect(el("#compare-sheet-download")).to_be_enabled()
        assert page.url.startswith(origin+"/?project=")
        assert not errors,errors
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
            first=runner.stdout.readline().strip().split()
            assert first and first[-1].startswith("http://127.0.0.1:")
            origin=first[-1]
            api=pw.request.new_context(base_url=origin,timeout=60000)
            def req(path,data=None,status=200):
                response=api.get(path) if data is None else api.post(path,data=data)
                assert response.status==status,(path,response.status,status,response.body()[:300])
                return response.json() if response.headers.get("content-type","").startswith(
                    "application/json") else response.body()
            route=seed(req)
            frozen=snapshot(store)
            browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],
                                       args=["--enable-unsafe-swiftshader"])
            try:
                for w in (1440,390):
                    exercise(browser,req,route,origin,w,out)
                    assert snapshot(store)==frozen
                print("PASS no persisted writes from browser compare/download",flush=True)
            finally:
                browser.close()
                api.dispose()
        finally:
            runner.terminate()
            runner.wait(timeout=30)
            runner.stdout.close()
