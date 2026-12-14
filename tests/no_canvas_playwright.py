"""Local fixture only. python -B tests/no_canvas_playwright.py --app CHECKOUT
--out NEW_EXTERNAL_DIR [--browser PATH] [--deps LOCAL_PYTHON_PACKAGES]
Requires Playwright Chromium and application dependencies. Does not use a live service.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

BRIEF=("Rectangular shell 8.15 m by 5.34 m; walls 217 mm thick and 3.14 m high; "
       "slab 182 mm thick; door D31 on south wall, center 2.18 m, width 912 mm, "
       "height 2065 mm, sill 0 mm; window W42 on east wall, center 3.05 m, "
       "width 1135 mm, height 1110 mm, sill 845 mm")
PART=dict(id="P01",axis="y",start=900,end=4300,centerline=4200,thickness=130,
          height=2600,doorway=dict(id="D32",center=2440,width=900,height=2100))
TIMEOUT=120000
INIT="""mode=>{
  const proto=HTMLCanvasElement.prototype, original=proto.getContext;
  window.__probe={rejections:[],attempts:[]};
  addEventListener('unhandledrejection',e=>window.__probe.rejections.push(String(e.reason)));
  if(mode==='normal')return;
  if(mode==='missing'){Object.defineProperty(proto,'getContext',{value:undefined});return;}
  proto.getContext=function(kind,...args){
    if(kind==='2d'&&(mode!=='model-only'||this.id==='geometry')){
      window.__probe.attempts.push(this.id);
      if(mode==='throw')throw new DOMException('Canvas 2D unavailable','NotSupportedError');
      return null;
    }
    return original.call(this,kind,...args);
  };
}"""

def digest(b):
    return sha256(b).hexdigest()

def snapshot(root):
    return {str(p.relative_to(root)):digest(p.read_bytes()) for p in root.rglob("*") if p.is_file()}

def exercise(browser,origin,path,mode,width,expected,out):
    from playwright.sync_api import expect
    touch=width==390
    page=browser.new_page(viewport={"width":width,"height":900},is_mobile=touch,has_touch=touch,accept_downloads=True)
    page.set_default_timeout(TIMEOUT)
    errors=[];writes=[];downloads={}
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda req:writes.append(req.method) if req.method!="GET" else None)
    page.add_init_script("("+INIT+")("+json.dumps(mode)+");")
    el=page.locator
    def click(selector):
        item=el(selector)
        expect(item).to_be_visible()
        expect(item).to_be_enabled()
        if touch:item.tap()
        else:item.click()
    def ready(n):
        expect(el("#revision")).to_have_attribute("data-revision",str(n))
        expect(el("#upload-button")).to_be_enabled()
        expect(el("#geometry")).to_have_attribute("data-parts",str(4+n))
        expect(el("#geometry")).to_have_attribute("data-ready","true" if mode=="normal" else "false")
    def download(selector,key):
        with page.expect_download() as event:click(selector)
        result=event.value
        assert not result.failure()
        raw=result.path().read_bytes()
        if key=="sheets":assert raw.startswith(b"%PDF") and len(raw)>1000
        else:assert raw==expected[key]
        downloads[key]=digest(raw)
    def no_errors():
        assert not errors and not writes,(errors,writes)
        probe=page.evaluate("window.__probe")
        assert not probe["rejections"],probe
        if mode not in ("normal","missing"):assert "geometry" in probe["attempts"]
    try:
        with page.expect_response(lambda r:r.url==origin+path+"/export/mesh?revision=2") as req:
            page.goto(origin+"/?project="+path.split("/")[-1])
        assert req.value.ok
        ready(2)
        no_errors()
        if mode=="normal":
            expect(el("#geometry")).to_be_visible()
            expect(el("#model-unavailable")).to_be_hidden()
            assert el("#geometry").evaluate("""c=>c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===3&&v>0)""")
        else:
            expect(el("#model-unavailable")).to_be_visible()
            expect(el("#model-unavailable")).to_contain_text("3D preview unavailable")
            for selector in ("#geometry","#view-iso","#view-plan","#view-front","#orbit-guide","#empty-view","#no-layers"):
                expect(el(selector)).to_be_hidden()
            el("#geometry").evaluate("""c=>{
              for(const type of ['pointerdown','pointermove','pointerup','pointercancel'])
                c.dispatchEvent(new PointerEvent(type,{pointerId:177,pointerType:'touch',bubbles:true,clientX:type==='pointermove'?55:10}));
              c.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
            }""")
            for w in (390 if width!=390 else 1440,width):
                page.set_viewport_size({"width":w,"height":900})
                expect(el("#model-unavailable")).to_be_visible()
            page.screenshot(path=out/f"{mode}-{width}.png")
        click("#layer-visible-slab")
        expect(el("#layer-visible-slab")).not_to_be_checked()
        click("#layers-show-all")
        expect(el("#layer-visible-slab")).to_be_checked()
        click("#view-section")
        el("#section-axis").select_option("z")
        el("#section-position").fill("1000")
        click("#section-run")
        expect(el("#section-diagram")).to_have_attribute("data-revision","2")
        expect(el("#section-diagram path").first).to_be_visible()
        click("#view-measure")
        expect(el("#measure-first option").nth(2)).to_have_count(1)
        el("#measure-first").select_option(index=1)
        el("#measure-second").select_option(index=2)
        click("#measure-run")
        expect(el("#measure-status")).to_contain_text("Distance:")
        click("#workspace-sheets")
        expect(el("#sheet-image")).to_be_visible()
        page.wait_for_function("""()=>{const i=document.querySelector('#sheet-image');return i.complete&&i.naturalWidth>0&&i.src.endsWith('/A101?revision=2')}""")
        download("#sheet-download","sheets")
        click("#workspace-model")
        click("#open-export")
        download("#export-step","R2")
        if mode in ("null","missing","throw"):
            click("#presentation > summary")
            expect(el("#presentation-note")).to_contain_text("unavailable")
            expect(el("#presentation-save")).to_be_disabled()
        click("#open-history")
        click('[data-open-revision="1"]')
        ready(1)
        click("#open-export")
        download("#export-step","R1")
        click("#return-latest")
        ready(2)
        if mode!="normal":expect(el("#model-unavailable")).to_be_visible()
        page.evaluate("()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")
        no_errors()
        return {"mode":mode,"width":width,"touch":touch,"downloads":downloads,"errors":errors,"writes":writes}
    except BaseException:
        print({"mode":mode,"width":width,"errors":errors,"writes":writes},flush=True)
        try:page.screenshot(path=out/f"failure-{mode}-{width}.png",timeout=5000)
        except Exception:pass
        raise
    finally:page.close()

def main():
    if not __debug__:raise RuntimeError("Assertions required")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--app",type=Path,required=True)
    p.add_argument("--browser",type=Path)
    p.add_argument("--deps",type=Path)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    app=args.app.resolve(strict=True);out=args.out.resolve()
    if out==app or app in out.parents or args.out.is_symlink():p.error("Use a fresh directory outside the checkout")
    assert (app/"archi/app.py").is_file()
    out.mkdir(mode=0o700,exist_ok=False)
    from playwright.sync_api import expect,sync_playwright
    expect.set_options(timeout=TIMEOUT)
    with TemporaryDirectory(dir=out) as tmp,(out/"server.log").open("w") as err:
        store=Path(tmp)/"store";store.mkdir(mode=0o700)
        env=dict(os.environ,TMPDIR=tmp,XDG_CACHE_HOME=str(Path(tmp)/"cache"),PYTHONDONTWRITEBYTECODE="1",
                 OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1")
        if args.deps:env["PYTHONPATH"]=os.pathsep.join(filter(None,[str(args.deps.resolve()),env.get("PYTHONPATH")]))
        process=subprocess.Popen([sys.executable,"-Bu",str(app/"archi/app.py"),"--port","0","--data",str(store)],
            cwd=tmp,stdout=subprocess.PIPE,stderr=err,text=True,env=env)
        try:
            startup=process.stdout.readline().strip()
            match=re.fullmatch(r"Studio CAD at (http://127[.]0[.]0[.]1:[0-9]+)",startup)
            assert match,startup
            origin=match[1]
            with sync_playwright() as pw:
                api=pw.request.new_context(base_url=origin,timeout=TIMEOUT)
                initial=api.post("/api/projects/from-brief",data={"brief":BRIEF})
                assert initial.ok,initial.status
                path="/api/projects/"+initial.json()["id"]
                second=api.post(path+"/partitions",data={"revision":1,"partition":PART})
                assert second.ok and second.json()["revision"]==2,second.status
                expected={}
                for n in (1,2):
                    model=api.get(path+"/export/step?revision="+str(n))
                    assert model.ok and model.body().startswith(b"ISO-10303-21;")
                    expected["R"+str(n)]=model.body()
                assert expected["R1"]!=expected["R2"]
                before=snapshot(store)
                browser=pw.chromium.launch(executable_path=str(args.browser.resolve()) if args.browser else None,
                                           args=["--no-sandbox"],timeout=TIMEOUT)
                try:
                    for mode,width in [("null",1440),("null",390),("throw",1440),("missing",1440),("model-only",1440),("normal",1440)]:
                        result=exercise(browser,origin,path,mode,width,expected,out)
                        assert snapshot(store)==before
                        with (out/"runs.jsonl").open("a") as stream:print(json.dumps(result),file=stream)
                        print("PASS",mode,width,flush=True)
                finally:
                    browser.close();api.dispose()
        finally:
            process.terminate()
            try:process.wait(timeout=12)
            except subprocess.TimeoutExpired:process.kill();process.wait()
if __name__=="__main__":main()
