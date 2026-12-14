"""Future real proof; run explicitly, never via unit discovery. See docs/locked-corridor-preview.md."""
import hashlib,os,subprocess,sys,tempfile
from contextlib import ExitStack
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from test_locked_corridor_preview import BAYS,BRIEF

def main():
    out=Path(sys.argv[1]);out.mkdir(exist_ok=True,parents=True)
    app=Path(__file__).resolve().parents[1]/"archi"/"app.py"
    with tempfile.TemporaryDirectory() as temp,sync_playwright() as pw:
        store=Path(temp)/"p";store.mkdir(mode=0o700)
        def digest():
            return {str(p.relative_to(store)):hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in store.rglob("*") if p.is_file()}
        for on in (True,False):
            with ExitStack() as stack:
                def stop(proc):
                    proc.terminate()
                    try:proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
                    proc.stdout.close()
                args=[sys.executable,str(app),"--port","0","--data",str(store)]
                if on:args+=["--enable-locked-corridor-preview"]
                proc=subprocess.Popen(args,stdout=subprocess.PIPE,text=True)
                stack.callback(stop,proc)
                root=proc.stdout.readline().strip().split()[-1]
                assert root.startswith("http://127.0.0.1:")
                api=pw.request.new_context(base_url=root,timeout=150000);stack.callback(api.dispose)
                if not on:
                    assert "locked_corridor_preview" not in api.get(at).json().get("project_features",{})
                    assert api.post(route,data=body).status==404
                    assert digest()==before
                    print("PASS: default off, no project mutation")
                    continue
                source=api.post("/api/projects/from-brief",data=dict(brief=BRIEF))
                assert source.status==201,source.text()
                pid=source.json()["id"];at="/api/projects/"+pid;route=at+"/locked-corridor-preview"
                head=api.post(at+"/rules",data=dict(revision=1,exterior_locked=True))
                assert head.status==201,head.text()
                features=head.json()["project_features"]
                assert "locked_layout_preview" not in features
                cap=features["locked_corridor_preview"]
                body=dict(revision=2,fingerprint=cap["fingerprint"],entry="D01",bays=BAYS)
                before=digest()
                for diff in [dict(revision=1),dict(fingerprint="x"),dict(model={}),dict(locked_solids=[]),
                             dict(bays=BAYS[:2]),dict(save=True)]:
                    assert api.post(route,data={**body,**diff}).status==422
                assert api.post(route+"/apply",data=body).status==404
                assert api.get(route).status==404
                browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],
                                           args=["--enable-unsafe-swiftshader"])
                stack.callback(browser.close)
                expect.set_options(timeout=150000)
                for width in (1440,390):
                    mobile=width==390
                    page=browser.new_page(viewport={"width":width,"height":844 if mobile else 900},
                                          is_mobile=mobile,has_touch=mobile)
                    page.set_default_timeout(150000)
                    errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    el=page.locator
                    def press(sel):
                        if mobile:el(sel).tap()
                        else:el(sel).click()
                    def populate(rows):
                        for i,row in enumerate(rows,1):
                            for key in ("label","run","station"):
                                el(f'#corridor-form [name="{key}{i}"]').fill(str(row["id" if key=="label" else key]))
                    try:
                        page.goto(root+"/?project="+pid)
                        expect(el("#revision")).to_have_attribute("data-revision","2")
                        press("#corridor-preview > summary")
                        expect(el("#corridor-preview button")).to_have_count(1)
                        populate(BAYS)
                        with page.expect_response(root+route) as response:press("#corridor-run")
                        r=response.value
                        assert r.status==200,r.text()
                        result=r.json()
                        assert result["native_verified"] and result["committed"] is False
                        assert result["entry_order"]==["Living","Guest","Study"]
                        assert result["trunk"]==[500,0,0,1400,8000,2100]
                        assert [o["void"] for o in result["openings"]]==[
                            [1700,y,0,1850,y+1000,2200] for y in (1000,3600,6300)]
                        bounds=set()
                        for contour in result["outlines"]:
                            x,y=zip(*contour)
                            bounds.add((min(x),min(y),max(x),max(y)))
                        assert {(1700,200,1850,1000),(1700,2000,1850,3600),(1700,4600,1850,6300),
                                (1700,7300,1850,8000),(1850,2900,6150,3050),(1850,5550,6150,5700)}<=bounds
                        expect(el("#corridor-plan polygon")).to_have_count(len(result["outlines"]))
                        expect(el("#corridor-plan svg")).to_be_visible()
                        assert page.evaluate("innerWidth===document.documentElement.scrollWidth") and page.evaluate("innerWidth")==width
                        el("#corridor-plan").screenshot(path=out/f"plan-{width}.png")
                        populate([dict(BAYS[0],id="Study",run=2300),BAYS[1],dict(BAYS[2],id="Living",run=2700)])
                        expect(el("#corridor-plan svg")).to_have_count(0)
                        with page.expect_response(root+route) as rejected:press("#corridor-run")
                        assert rejected.value.status==422,rejected.value.text()
                        expect(el("#corridor-status")).to_contain_text("exterior aperture")
                        expect(el("#corridor-plan svg")).to_have_count(0)
                        el("#corridor-status").screenshot(path=out/f"blocked-{width}.png")
                        press("#open-history");press('[data-open-revision="1"]')
                        expect(el("#revision")).to_have_attribute("data-revision","1")
                        expect(el("#corridor-preview")).to_be_hidden()
                        assert not errors,errors
                        assert digest()==before
                        print("PASS: native preview, blocked order, archive",width)
                    except Exception:
                        page.screenshot(path=out/f"failure-{width}.png",timeout=10000)
                        raise
                    finally:page.close()
if __name__=="__main__":main()
