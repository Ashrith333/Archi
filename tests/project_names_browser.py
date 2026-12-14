"""Private synthetic local user flow. python -B tests/project_names_browser.py NEW_OUTPUT_DIR"""
from pathlib import Path
import sys, os, tempfile, hashlib, subprocess, json
from contextlib import contextmanager
from playwright.sync_api import sync_playwright, expect

TIME=300000
ROOT=Path(__file__).resolve().parents[1]
TITLE="Courtyard Villa · Study A"
BRIEF="Rectangular shell 7.1 m by 4.6 m; walls 190 mm thick and 2.8 m high; slab 165 mm thick"

@contextmanager
def serve(store):
    p=subprocess.Popen([sys.executable,"-B",str(ROOT/"archi/app.py"),"--port","0","--data",str(store)],
                       text=True,stdout=subprocess.PIPE)
    try:
        origin=p.stdout.readline().strip().split()[-1]
        assert origin.startswith("http://127.0.0.1:")
        yield origin
    finally:
        p.terminate();p.wait(timeout=60)

def model_files(store):
    return {str(p.relative_to(store)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in store.rglob("*") if p.is_file() and (p.name=="current" or p.parent.name.startswith("revision-"))}

def exercise(browser,width,out):
    mobile=width==390
    ctx=browser.new_context(viewport={"width":width,"height":844 if mobile else 950},has_touch=mobile,is_mobile=mobile)
    page=ctx.new_page();page.set_default_timeout(TIME)
    errors=[];writes=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:writes.append(r.url.rsplit("/",1)[-1]) if r.method=="POST" else None)
    def hit(target):
        if mobile:target.tap()
        else:target.click()
    def gallery():
        hit(page.locator("#open-projects"))
        expect(page.locator("#project-list button[data-project-id]")).to_have_count(2)
        expect(page.locator("#project-list .rename-project")).to_have_count(2)
    def snapshot(label):
        assert page.evaluate("innerWidth")==width and (not mobile or page.evaluate("navigator.maxTouchPoints")>0)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        page.screenshot(path=out/f"{width}-{label}.png")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            store=Path(tmp)/"projects";store.mkdir(mode=0o700)
            with serve(store) as url:
                def create():
                    r=ctx.request.post(url+"/api/projects/from-brief",data={"brief":BRIEF},timeout=TIME)
                    assert r.status==201
                    return r.json()["id"]
                pid,other=create(),create()
                key=url+"/api/projects/"+pid
                original=ctx.request.get(key).json();default=original["title"]
                saved=model_files(store)
                assert any(k.endswith("model.step") for k in saved)
                page.goto(url+"/?project="+pid)
                expect(page.locator("#revision")).to_have_attribute("data-revision","1")
                gallery()
                entry=page.locator(f'#project-list button[data-project-id="{pid}"]')
                row=entry.locator("..")
                def edit():
                    hit(row.locator(".rename-project"))
                    return row.locator("input")
                box=edit()
                box.fill("Discarded")
                hit(row.get_by_role("button",name="Cancel",exact=True))
                expect(entry.locator("strong")).to_have_text(default)
                assert not writes
                box=edit();box.fill("<not a name>")
                hit(row.get_by_role("button",name="Save name",exact=True))
                expect(row.locator("[role=status]")).to_contain_text("markup")
                box.fill(TITLE)
                hit(row.get_by_role("button",name="Save name",exact=True))
                expect(entry.locator("strong")).to_have_text(TITLE)
                expect(page.locator("#project-title")).to_have_text(TITLE)
                snapshot("named")
                assert not ctx.request.get(url+"/api/projects/"+other).json().get("display_name")
                result=ctx.request.get(key).json()
                assert result["model"]==original["model"] and result["revision"]==1
                endpoint=key+"/display-name"
                for payload,status in [({"revision":1,"version":None,"name":"Stale"},409),
                                       ({"revision":2,"version":result["name_version"],"name":"Later"},409),
                                       ({"revision":1,"version":result["name_version"],"name":"Long"*20},422)]:
                    assert ctx.request.post(endpoint,data=payload).status==status
                assert ctx.request.post(endpoint,data='{"revision":1,"revision":1,"version":null,"name":"New"}',
                                        headers={"Content-Type":"application/json"}).status==422
                assert model_files(store)==saved
                page.goto("about:blank")
            with serve(store) as url:
                page.goto(url+"/")
                gallery()
                expect(entry.locator("strong")).to_have_text(TITLE)
                hit(entry)
                expect(page.locator("#revision")).to_have_attribute("data-revision","1")
                expect(page.locator("#project-title")).to_have_text(TITLE)
                page.reload()
                expect(page.locator("#project-title")).to_have_text(TITLE)
                gallery()
                edit()
                hit(row.get_by_role("button",name="Reset name",exact=True))
                expect(entry.locator("strong")).to_have_text(default)
                expect(page.locator("#project-title")).to_have_text(default)
                snapshot("reset")
                assert model_files(store)==saved and not errors
                assert writes==["display-name"]*3,writes
                result=ctx.request.get(url+"/api/projects/"+pid).json()
                assert result["model"]==original["model"] and result["display_name"] is None and result["revision"]==1
                (out/f"receipt-{width}.json").write_text(json.dumps(dict(revision=1,width=width,errors=errors,
                     saved_assets=len(saved),reload=True,restart=True,reset=True,writes=writes)))
    except Exception:
        page.screenshot(path=out/f"failure-{width}.png",timeout=10000);raise
    finally:ctx.close()

if __name__=="__main__":
    assert __debug__
    out=Path(sys.argv[1]);out.mkdir()
    with sync_playwright() as pw:
        expect.set_options(timeout=TIME)
        browser=pw.chromium.launch(executable_path=os.environ.get("ARCHI_CHROMIUM","/usr/bin/chromium"),args=["--no-sandbox"])
        for width in [1440,390]:exercise(browser,width,out)
        browser.close()
