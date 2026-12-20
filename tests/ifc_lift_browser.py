"""Actual desktop/touch loopback acceptance for the separate IFC lift review."""
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import os
import subprocess
import sys
import tempfile
from playwright.sync_api import expect, sync_playwright
import ifcopenshell


def fixture():
    model = ifcopenshell.file(schema="IFC4")
    def add(kind, **attrs):
        return model.create_entity(kind, GlobalId=ifcopenshell.guid.new(), **attrs)
    add("IfcProject")
    lift = add("IfcTransportElement", PredefinedType="ELEVATOR")
    add("IfcTransportElement", PredefinedType="ELEVATOR")
    door = add("IfcDoor")
    add("IfcRelAggregates", RelatingObject=lift, RelatedObjects=[door])
    return model.to_string().encode(), door.GlobalId


def exercise(browser, url, out, touch):
    ctx = browser.new_context(viewport={"width": 390 if touch else 1440, "height": 900},
                              is_mobile=touch, has_touch=touch)
    page = ctx.new_page()
    errors, posts = [], []
    deadline = url + "/api/ifc-lift-review"
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
    data, door = fixture()
    digest = sha256(data).hexdigest()
    el = lambda name: page.locator("#" + name)
    pane, button = el("inspect-ifc-lift"), el("inspect-ifc-lift-button")
    status, rows, checksum = (el("inspect-ifc-lift-" + n) for n in ("status", "rows", "hash"))
    def hit(loc):
        (loc.tap if touch else loc.click)()
    def choose(payload=data):
        el("pdf-file").set_input_files({"name":"lift.ifc","mimeType":"application/octet-stream","buffer":payload})
    try:
        page.goto(url)
        if not el("upload-form").is_visible():
            hit(el("mode-upload"))
        expect(pane).to_be_hidden()
        choose()
        hit(pane.locator("summary"))
        expect(button).to_be_disabled()
        checksum.fill("0" * 64)
        hit(button)
        expect(status).to_contain_text("No review was sent")
        assert not posts
        checksum.fill(digest)
        with page.expect_response(deadline) as event:
            hit(button)
        assert event.value.status == 200, event.value.text()
        report = event.value.json()
        assert report["sha256"] == digest and report["committed"] is False
        assert event.value.headers["cache-control"] == "no-store"
        expect(rows).to_contain_text(door)
        expect(rows).to_contain_text("No supported direct door record")
        expect(status).to_contain_text("coverage, operation and compliance remain unverified")
        assert pane.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        page.screenshot(path=str(out/("touch.png" if touch else "desktop.png")))
        page.evaluate("""() => {
          const original=window.fetch.bind(window);
          window.fetch=async (url,params)=>{
            if(url!=="/api/ifc-lift-review")return original(url,params);
            const response=await original(url,{...params,signal:undefined});
            const result=await response.json();
            await new Promise(resolve=>{window.archiReleaseLift=resolve;});
            return {ok:response.ok,json:async()=>{
              setTimeout(()=>{window.archiSettledLift=true;},0);
              return result;
            }};
          };
        }""")
        with page.expect_response(deadline) as event:
            hit(button)
        assert event.value.status == 200
        page.wait_for_function("() => typeof window.archiReleaseLift==='function'")
        choose(data+b"\n")
        page.evaluate("() => window.archiReleaseLift()")
        page.wait_for_function("() => window.archiSettledLift===true")
        expect(checksum).to_have_value("")
        expect(rows.locator("li")).to_have_count(0)
        expect(status).to_be_empty()
        expect(button).to_be_disabled()
        assert posts == [deadline, deadline], posts
        assert not errors, errors
        for headers in ({}, {"Origin": "https://example.invalid"}):
            request = Request(deadline, data=digest.encode()+data, headers={
                "Content-Type": "application/vnd.archi.lift-review", **headers})
            try:
                urlopen(request, timeout=5)
            except HTTPError as error:
                assert error.code == 403, error.read()
            else:
                raise AssertionError("Expected same-origin refusal")
        print("Touch" if touch else "Desktop", "PASS: correct digest, no mismatched upload, stale response ignored, origin enforced")
    finally:
        ctx.close()


if __name__ == "__main__":
    out=Path(sys.argv[1]).resolve()
    out.mkdir()
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        store=Path(temp)/"projects"
        store.mkdir(mode=0o700)
        proc=subprocess.Popen([sys.executable,"-B",str(root/"archi/app.py"),"--port","0","--data",str(store)],
                              stdout=subprocess.PIPE,text=True)
        try:
            url=proc.stdout.readline().strip().split()[-1]
            assert url.startswith("http://127.0.0.1:")
            snapshot=lambda:{p.relative_to(store):p.read_bytes() if p.is_file() else None for p in store.rglob("*")}
            initial=snapshot()
            browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],args=["--no-sandbox"])
            for touch in (False, True):
                exercise(browser,url,out,touch)
                assert snapshot()==initial
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=30)
