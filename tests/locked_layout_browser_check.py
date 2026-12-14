"""One synthetic source, real loopback. No external service or real assets."""
from pathlib import Path
import os,sys,subprocess,hashlib,json,tempfile
from contextlib import ExitStack
from playwright.sync_api import sync_playwright,expect
from test_locked_layout_preview import BRIEF,ARGS,packet

HERE=Path(__file__).resolve().parents[1]
OUT=Path(sys.argv[1]);OUT.mkdir(parents=True,exist_ok=True)
TIME=150000

def shutdown(server):
    server.terminate()
    try:server.wait(timeout=10)
    except subprocess.TimeoutExpired:server.kill();server.wait()
    server.stdout.close()

def start(stack,store,enabled):
    cmd=[sys.executable,str(HERE/"archi/app.py"),"--port","0","--data",str(store)]
    if enabled:cmd+=["--enable-locked-layout-preview"]
    server=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=stack.enter_context((OUT/"server.log").open("a")),text=True)
    stack.callback(shutdown,server)
    line=server.stdout.readline().strip()
    assert "http://127.0.0.1:" in line,line
    return line.split()[-1]

def verify(r):
    assert r.status==200,r.text()
    data=r.json()
    assert data["committed"] is False and data["native_verified"] is True
    option,=data["options"]
    assert option["entry_order"]==["Studio","Living"] and len(data["refused"])==1
    assert option["reserved_wall_xywh_mm"]==[200,3850,8000,150]
    assert option["clear_prism_xyzXYZ_mm"]==[3750,0,0,4650,7200,2100]
    bounds=set()
    for path in option["outlines"]:
        xs,ys=zip(*path)
        bounds.add((min(xs),min(ys),max(xs),max(ys)))
    assert {(200,3850,3720,4000),(4680,3850,8200,4000)}<=bounds
    return data

def check_browser(pw,root,pid):
    browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],
                               args=["--enable-unsafe-swiftshader"])
    try:
        expect.set_options(timeout=TIME)
        for width in (1440,390):
            mobile=width==390
            page=browser.new_page(viewport=dict(width=width,height=844 if mobile else 900),is_mobile=mobile,has_touch=mobile,accept_downloads=True)
            page.set_default_timeout(TIME)
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            def press(sel):
                target=page.locator(sel)
                if mobile:target.tap()
                else:target.click()
            try:
                page.goto(root+"/?project="+pid)
                expect(page.locator("#revision")).to_have_attribute("data-revision","2")
                press("#locked-layout > summary")
                for k,v in ARGS.items():page.locator('#locked-layout-form [name="'+k+'"]').fill(str(v))
                with page.expect_response(lambda r:r.url.endswith("/locked-layout-preview")) as event:
                    press("#layout-run")
                verify(event.value)
                target=page.locator("#layout-options")
                expect(target.locator("svg")).to_be_visible()
                expect(target).to_contain_text("Studio")
                expect(page.locator("#layout-status")).to_contain_text("No changes saved.")
                expect(page.locator("#locked-layout-form button")).to_have_count(1)
                expect(target.locator("button")).to_have_count(1)
                expect(target.locator("figure button")).to_have_text("Download preview STEP")
                def download(option,order,request):
                    with page.expect_download() as file, page.expect_response(lambda r:r.url.endswith("/locked-layout-preview/step")) as step:
                        press(f"#layout-options figure:nth-of-type({option}) button")
                    assert step.value.status==200
                    assert step.value.request.post_data_json==dict(request,entry_order=order)
                    name=f"archi-locked-layout-r2-preview-option-{option}.step"
                    assert file.value.suggested_filename==name
                    path=OUT/f"{width}-{name}"
                    file.value.save_as(path)
                    contents=path.read_bytes().strip()
                    assert contents.startswith(b"ISO-10303-21;") and contents.endswith(b"END-ISO-10303-21;")
                    expect(page.locator("#layout-status")).to_contain_text("No changes saved.")
                    assert page.request.get(root+"/api/projects/"+pid).json()["revision"]==2
                download(1,["Studio","Living"],event.value.request.post_data_json)
                assert page.evaluate("innerWidth")==width
                assert target.locator("svg polygon").count()==len(event.value.json()["options"][0]["outlines"])
                expect(target).to_contain_text("divider intersects")
                assert page.evaluate("innerWidth===document.documentElement.scrollWidth")
                target.screenshot(path=OUT/f"option-{width}.png")
                page.locator('#locked-layout-form [name="first_depth"]').fill("2600")
                expect(target.locator("svg")).to_have_count(0)
                expect(target.locator("button")).to_have_count(0)
                page.locator('#locked-layout-form [name="second_depth"]').fill("4250")
                with page.expect_response(lambda r:r.url.endswith("/locked-layout-preview")) as both:
                    press("#layout-run")
                expect(target.locator("svg")).to_have_count(2)
                expect(target.locator("figure button")).to_have_count(2)
                download(2,both.value.json()["options"][1]["entry_order"],both.value.request.post_data_json)
                target.screenshot(path=OUT/f"both-{width}.png")
                press("#open-history")
                press('[data-open-revision="1"]')
                expect(page.locator("#revision")).to_have_attribute("data-revision","1")
                expect(page.locator("#locked-layout")).to_be_hidden()
                assert not errors,errors
                print("browser PASS",width,flush=True)
            except Exception:
                page.screenshot(path=OUT/f"failure-{width}.png",timeout=10000)
                raise
            finally:page.close()
    finally:browser.close()

with tempfile.TemporaryDirectory() as t,sync_playwright() as pw:
    store=Path(t)/"projects";store.mkdir(mode=0o700)
    def digest():return {str(p.relative_to(store)):hashlib.sha256(p.read_bytes()).hexdigest() for p in store.rglob("*") if p.is_file()}
    with ExitStack() as stack:
        root=start(stack,store,True)
        api=pw.request.new_context(base_url=root,timeout=TIME)
        stack.callback(api.dispose)
        made=api.post("/api/projects/from-brief",data=dict(brief=BRIEF))
        assert made.status==201,made.text()
        pid=made.json()["id"];at="/api/projects/"+pid;route=at+"/locked-layout-preview"
        assert "locked_layout_preview" not in made.json().get("project_features",{})
        locked=api.post(at+"/rules",data=dict(revision=1,exterior_locked=True))
        assert locked.status==201,locked.text()
        head=locked.json();body=packet(head)
        assert "locked_layout_preview" in head["project_features"]
        before=digest()
        assert api.get(route).status==404
        for diff in [dict(revision=1),dict(fingerprint="0"*64),dict(entry="W07"),dict(thickness=151),
                     dict(path_width=1001),dict(model={}),dict(rooms=[{}, {}, {}]),dict(door_height=3000)]:
            r=api.post(route,data={**body,**diff})
            assert r.status==422,(diff,r.status,r.text())
        result=verify(api.post(route,data=body))
        (OUT/"response.json").write_text(json.dumps(result,indent=2))
        assert digest()==before
        print("HTTP PASS: 1 accepted, 1 blocked, R1 and invalid requests refused, unchanged hashes",flush=True)
        if "--browser" in sys.argv:check_browser(pw,root,pid)
        assert digest()==before
    with ExitStack() as stack:
        root=start(stack,store,False)
        api=pw.request.new_context(base_url=root,timeout=TIME)
        stack.callback(api.dispose)
        assert "locked_layout_preview" not in api.get(at).json().get("project_features",{})
        assert api.post(route,data=body).status==404
        assert digest()==before
        print("PASS: default off and no stored changes")
