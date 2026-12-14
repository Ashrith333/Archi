"""Opt-in localhost acceptance gate for an original vector PDF, never a customer drawing.

Run with python -B protected_villa_playwright.py --app CHECKOUT --width 1440
--out NEW_DIR [--browser CHROME]
[--deps OPTIONAL_NATIVE_PACKAGES]. Requires the checkout test dependencies,
Playwright Python, and Chromium. Use --width 390 for touch emulation with
a separate NEW_DIR. No running service, account or provider required.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from urllib.request import build_opener, ProxyHandler
import selectors

P = dict(id="P76", axis="y", start=914, end=4087, centerline=4712, thickness=149,
         height=2719, doorway=dict(id="D77", center=2134, width=846, height=2117))
BRIEF = dict(approach_side="north", approach_basis="assumed", occupants=4, measurement_basis="user_reference",
             plot=dict(width="80", depth="80", unit="ft", approximate=True),
             footprint=dict(width="8.4", depth="5.9", unit="m", approximate=False))
MOVE = "Move doorway D77 175 mm north"
TIMEOUT = 90000
digest = lambda b: sha256(b).hexdigest()


def snapshot(folder):
    return {str(p.relative_to(folder)):digest(p.read_bytes()) for p in folder.rglob("*") if p.is_file()}


def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False)+"\n")


@contextmanager
def launch(app, store, log):
    cmd = [sys.executable, "-Bu", str(app/"archi/app.py"), "--port", "0", "--data", str(store),
           "--enable-locked-layout-preview"]
    with log.open("w") as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True, cwd=store.parent)
        try:
            with selectors.DefaultSelector() as events:
                events.register(proc.stdout,selectors.EVENT_READ)
                if not events.select(TIMEOUT/1000):
                    raise RuntimeError("Timed out starting local test process")
                line=proc.stdout.readline().strip()
            m=re.fullmatch(r"Studio CAD at (http://127[.]0[.]0[.]1:[0-9]+)",line)
            assert m,(line,log)
            yield m.group(1)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(15)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
            proc.stdout.close()


def run(args):
    if not __debug__:raise ValueError("Run without -O: validation requires assertions")
    touch=args.width==390
    app=args.app.resolve()
    out=args.out.resolve()
    if app==out or app in out.parents:raise ValueError("Keep evidence outside the checkout")
    if not (app/"archi/app.py").is_file():raise ValueError("--app must contain archi/app.py")
    out.mkdir(parents=True,exist_ok=False,mode=0o700)
    for d in ("tmp","cache"):(out/d).mkdir(mode=0o700)
    os.environ.update(TMPDIR=str(out/"tmp"),XDG_CACHE_HOME=str(out/"cache"),PYTHONDONTWRITEBYTECODE="1",
                      OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    sys.dont_write_bytecode=True
    paths=[app/"archi",app/"tests"]+([args.deps.resolve()] if args.deps else [])
    sys.path[:0]=list(map(str,paths))
    os.environ["PYTHONPATH"]=os.pathsep.join(map(str,paths))
    from playwright.sync_api import sync_playwright,expect
    import test_vector_width_review as vector
    import fitz
    from rules import exterior_signature
    expect.set_options(timeout=TIMEOUT)
    drawing=vector.original_vector("no_conflict")
    source=out/"Synthetic measured shell.pdf"
    source.write_bytes(drawing)
    receipt={"width":args.width,"touch":touch,"source_sha256":digest(drawing),"source_files":{name:digest((app/name).read_bytes()) for name in
        ("archi/app.py","archi/static/index.html","archi/static/ui.js","tests/test_vector_width_review.py")},
        "checks":[],"bytes":{},"posts":[],"passed":False}
    def log(text):
        receipt["checks"].append(text)
        save(out/"results.json",receipt)
        print(text,flush=True)
    loopback=build_opener(ProxyHandler({}))
    def read(path):
        assert path.startswith("/api/projects/")
        with loopback.open(origin+path,timeout=90) as response:
            assert response.status==200 and response.geturl()==origin+path
            return response.read()
    def api(path=""):return json.loads(read(at+path))
    def click(css):
        target=page.locator(css)
        if touch:target.tap()
        else:target.click()
    def check_box(css):
        target=page.locator(css)
        if touch:target.tap()
        else:target.check()
    def capture(name,focus):
        layout=page.evaluate("() => [innerWidth,document.documentElement.scrollWidth,navigator.maxTouchPoints]")
        receipt.setdefault("layout",{})[name]=layout
        assert layout[0]==args.width and layout[1]==args.width and bool(layout[2])==touch,(name,layout)
        node=page.locator(focus)
        node.scroll_into_view_if_needed()
        expect(node).to_be_in_viewport()
        page.screenshot(path=out/(name+".png"),animations="disabled")
    def post(path,selector,status=201):
        with page.expect_response(lambda r:r.request.method=="POST" and r.url==origin+path) as wait:
            click(selector)
        response=wait.value
        assert response.status==status,(path,status,response.status)
        receipt["posts"].append([path,status])
        return response
    def ready(n):
        page.wait_for_function("""n=>document.body.dataset.stage==="model" &&
            Number(document.querySelector("#revision").dataset.revision)===n &&
            document.querySelector("#geometry").dataset.ready==="true" &&
            Number(document.querySelector("#geometry").dataset.parts)>0 &&
            !document.querySelector("#upload-button").disabled""",arg=n)
        expect(page.locator("#rule-lock-chip")).to_be_visible()
        expect(page.locator("#locked-layout")).to_be_hidden()
        expect(page.locator("#apply-edit")).to_be_disabled()
        assert parse_qs(urlsplit(page.url).query)=={"project":[pid]}
        assert not errors,errors
    def check(n):
        ready(n)
        row=api()
        assert (row["id"],row["revision"])==(pid,n) and row["policy"]["exterior_locked"] is True
        assert row["source"]["kind"]=="pdf" and row["source"]["sha256"]==digest(drawing)
        assert not row.get("project_features",{}).get("locked_layout_preview")
        m=row["model"]
        assert (m["length"],m["depth"])==(8400,5900)
        if n>1:
            assert api("/context")["design_context"]==BRIEF
            assert exterior_signature(m)==exterior_signature(initial)
        if n==2:assert m==initial
        if n>2:
            part,=m["partitions"]
            assert part["id"]=="P76" and part["doorway"]["id"]=="D77"
            assert part["doorway"]["center"]==(2134 if n==3 else 2309)
        for ext in ("step","pdf"):
            body=read(at+f"/export/{ext}?revision={n}")
            name=f"R{n}.{ext}"
            if ext=="pdf":
                with fitz.open(stream=body,filetype="pdf") as doc:
                    assert len(doc)>0 and doc[0].get_drawings()
            else:assert body.startswith(b"ISO-10303-21;") and b"END-ISO-10303-21;" in body
            if name in receipt["bytes"]:assert (out/name).read_bytes()==body
            else:(out/name).write_bytes(body)
            receipt["bytes"][name]=digest(body)
        return m
    def downloads(n):
        click("#open-export")
        expect(page.locator("#export-scope")).to_have_value("all")
        for ext in ("step","pdf"):
            link=page.locator("#export-"+ext)
            expect(link).to_have_attribute("href",at+f"/export/{ext}?revision={n}")
            with page.expect_download() as waiting:
                if touch:link.tap()
                else:link.click()
            file=waiting.value
            assert file.suggested_filename==(f"archi-r{n}.step" if ext=="step" else "sheets.pdf")
            assert file.failure() is None and file.path().read_bytes()==(out/f"R{n}.{ext}").read_bytes()
    def fill(field,value):page.locator("#"+field).fill(str(value))
    def choose(field,value):page.locator("#"+field).select_option(value)
    def change(command,expected):
        fill("instruction",command)
        return post(at+"/chat/propose","#plan-edit",expected)
    with TemporaryDirectory(dir=out/"tmp") as tmp,sync_playwright() as p:
        store=Path(tmp)/"projects"
        store.mkdir(mode=0o700)
        browser=p.chromium.launch(headless=True,executable_path=str(args.browser.resolve()) if args.browser else None,
                                  args=["--disable-dev-shm-usage"],timeout=TIMEOUT)
        try:
            for stage in ("create","reopen"):
                with launch(app,store,out/(stage+".log")) as origin:
                    context=browser.new_context(viewport={"width":args.width,"height":844 if touch else 980},
                                                has_touch=touch,is_mobile=touch,accept_downloads=True,
                                                locale="en-US",service_workers="block")
                    errors=[]
                    def local_only(route):
                        if route.request.url.startswith(origin+"/"):route.continue_()
                        else:
                            errors.append("Unexpected non-local request")
                            route.abort()
                    context.route("**/*",local_only)
                    page=context.new_page()
                    page.on("pageerror",lambda err:errors.append(str(err)))
                    page.set_default_timeout(TIMEOUT)
                    try:
                        page.goto(origin+"/",wait_until="load")
                        if stage=="create":
                            page.locator("#pdf-file").set_input_files(source)
                            check_box("#protect-import")
                            post("/api/projects","#upload-button")
                            page.wait_for_url(re.compile(r"[?]project=[a-f0-9]{32}$"))
                            pid=parse_qs(urlsplit(page.url).query)["project"][0]
                            at="/api/projects/"+pid
                            receipt["id"]=pid
                            initial=check(1)
                            expect(page.locator("#status")).to_contain_text("Exterior locked")
                            capture("01-import","#status")
                            log("R1 measured PDF locked; no layout preview on this profile")
                            click("#open-context")
                            choose("context-approach","north")
                            choose("context-basis","assumed")
                            fill("context-occupants",4)
                            choose("context-measurements","user_reference")
                            click("#fact-sizes summary")
                            for key in ("plot","footprint"):
                                field="fact-"+key
                                choose(field,"approximate" if BRIEF[key]["approximate"] else "stated")
                                for dim in ("width","depth"):fill(field+"-"+dim,BRIEF[key][dim])
                                choose(field+"-unit",BRIEF[key]["unit"])
                            post(at+"/context","#context-save")
                            check(2)
                            expect(page.locator("#context-feedback")).to_contain_text("Geometry unchanged")
                            capture("02-brief","#fact-sizes summary")
                            frozen=snapshot(store)
                            change("Move D17 50 mm east",422)
                            expect(page.locator("#chat-status")).to_contain_text("exterior is locked")
                            expect(page.locator("#instruction-preview")).to_be_hidden()
                            assert snapshot(store)==frozen and api()["revision"]==2
                            capture("03-refused","#chat-status")
                            log("R2 plot and footprint recorded separately, geometry unchanged; D17 exterior shift refused without writes")
                            click("#partition-tools > summary")
                            choose("partition-axis","y")
                            for key in ("id","start","end","centerline","thickness","height"):
                                fill("partition-"+key,P[key])
                            check_box("#partition-with-door")
                            for key in ("id","center","width","height"):
                                fill("partition-door-"+("label" if key=="id" else key),P["doorway"][key])
                            post(at+"/partitions","#partition-add button[type=submit]")
                            check(3)
                            expect(page.locator("#partition-status")).to_contain_text("P76 added")
                            capture("04-partition","#partition-status")
                            frozen=snapshot(store)
                            change(MOVE,200)
                            expect(page.locator("#instruction-preview-text")).to_contain_text("D77 in partition P76")
                            expect(page.locator("#instruction-preview-text")).to_contain_text("2134 → 2309 mm")
                            expect(page.locator("#proposal-badge")).to_be_visible()
                            expect(page.locator("#chat-save")).to_be_enabled()
                            assert snapshot(store)==frozen and api()["revision"]==3
                            capture("05-preview","#instruction-preview")
                            log("R3 structured partition with D77; 175 mm doorway preview visible, no commit yet")
                            ack=post(at+"/chat/apply","#chat-save")
                            payload=ack.request.post_data_json
                            assert payload["instruction"]==MOVE and payload["revision"]==3
                            assert re.fullmatch("[0-9a-f]{64}",payload["proposal_token"])
                            check(4)
                            expect(page.locator("#chat-status")).to_contain_text("Saved as revision 4.")
                            expect(page.locator("#chat-compare-save")).to_have_text("Compare revisions 3 → 4")
                            expect(page.locator("#proposal-badge")).to_be_hidden()
                            capture("06-saved","#status")
                            log("R4 signed chat save: doorway 2134 → 2309 mm, exterior invariant")
                        else:
                            frozen=snapshot(store)
                            click("#open-projects")
                            expect(page.locator("#project-list button[data-project-id]")).to_have_count(1)
                            expect(page.locator("#project-list button.rename-project")).to_have_count(1)
                            click(f'#project-list [data-project-id="{pid}"]')
                            check(4)
                            click("#open-context")
                            expect(page.locator("#fact-sizes summary")).to_contain_text("Plot ≈ 80 × 80 ft")
                            expect(page.locator("#fact-sizes summary")).to_contain_text("Footprint 8.4 × 5.9 m")
                            click("#open-history")
                            expect(page.locator("#history-list button")).to_have_count(4)
                            assert page.locator("#history-list button").evaluate_all("els=>els.map(e=>e.dataset.openRevision)")==["4","3","2","1"]
                            capture("07-reopened","#history-list")
                            downloads(4)
                            click("#open-history")
                            click('#history-list [data-open-revision="3"]')
                            ready(3)
                            expect(page.locator("#plan-edit")).to_be_disabled()
                            capture("08-pinned","#revision")
                            downloads(3)
                            for ext in ("step","pdf"):
                                assert read(at+"/export/"+ext)==(out/f"R4.{ext}").read_bytes()
                                for n in range(1,5):
                                    assert read(at+f"/export/{ext}?revision={n}")==(out/f"R{n}.{ext}").read_bytes()
                            diff=api("/compare?from_revision=3&to_revision=4")
                            changed=[layer for layer in diff["layers"] if layer["added_mm3"] or layer["removed_mm3"]]
                            assert [row["layer"] for row in changed]==["partition_p76"]
                            assert all(abs(changed[0][key]-175*149*2117)<=1 for key in ("added_mm3","removed_mm3"))
                            receipt["changed"]=changed
                            assert api()["revision"]==4 and snapshot(store)==frozen and not errors,errors
                            log("Cold restart + fresh browser context: one project, four revisions; current and pinned exports byte-identical; no writes")
                    except Exception:
                        save(out/"results.json",receipt)
                        print(stage,errors,page.locator("#status").all_text_contents(),flush=True)
                        page.screenshot(path=out/(stage+"-failure.png"))
                        raise
                    finally:context.close()
        finally:browser.close()
    receipt["passed"]=True
    log("PASS protected PDF journey")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--width",type=int,choices=(1440,390),required=True)
    parser.add_argument("--app",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--browser",type=Path)
    parser.add_argument("--deps",type=Path)
    run(parser.parse_args())
