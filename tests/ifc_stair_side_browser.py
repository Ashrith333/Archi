"""Actual desktop/touch loopback acceptance for the separate IFC stair review."""
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json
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
    a, b = add("IfcStairFlight"), add("IfcStairFlight")
    r, t = [add("IfcRailing", PredefinedType="HANDRAIL") for _ in range(2)]
    add("IfcRelAggregates", RelatingObject=a, RelatedObjects=[r])
    add("IfcRelAggregates", RelatingObject=b, RelatedObjects=[t])
    source = model.to_string().encode()
    review = json.dumps({"ifc_sha256": sha256(source).hexdigest(), "flights": [
        {"flight_guid": a.GlobalId, "expected_sides": ["left", "right"], "handrail_side_assignments": {"left": r.GlobalId}},
        {"flight_guid": b.GlobalId, "expected_sides": ["right"], "handrail_side_assignments": {}},
    ]}).encode()
    return source, review


def exercise(browser, url, out, touch):
    ctx = browser.new_context(viewport={"width":390 if touch else 1440,"height":844 if touch else 1000},
                              is_mobile=touch, has_touch=touch)
    page = ctx.new_page()
    page.set_default_timeout(20000)
    errors, requests = [], []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("request", lambda req: requests.append((req.method, req.url)))
    endpoint = url + "/api/ifc-stair-side-review"
    source, review = fixture()
    el = lambda id: page.locator("#" + id)
    def hit(loc):
        (loc.tap if touch else loc.click)()
    def choose(id, suffix, data):
        el(id).set_input_files({"name": "test."+suffix, "mimeType": "application/octet-stream", "buffer": data})
    def check(status):
        with page.expect_response(endpoint) as event:
            hit(el("inspect-ifc-stair-button"))
        assert event.value.status == status, event.value.text()
        assert event.value.headers["cache-control"] == "no-store"
        return event.value.json()
    try:
        page.goto(url)
        if not el("upload-form").is_visible():
            hit(el("mode-upload"))
        expect(el("inspect-ifc-stair")).to_be_hidden()
        choose("pdf-file", "ifc", source)
        hit(el("inspect-ifc-stair").locator("summary"))
        expect(el("inspect-ifc-stair-button")).to_be_disabled()
        choose("inspect-ifc-stair-file", "json", review)
        result=check(200)
        assert result["sha256"] == sha256(source).hexdigest()
        assert result["review"]["review_sha256"] == sha256(review).hexdigest()
        expect(el("inspect-ifc-stair-status")).to_contain_text("Installation, continuity and compliance were not assessed")
        rows=el("inspect-ifc-stair-rows")
        expect(rows.locator("li")).to_have_count(3)
        expect(rows).to_contain_text("Direct HANDRAIL record")
        expect(rows).to_contain_text("No direct model record")
        expect(rows).to_contain_text("Unresolved")
        el("inspect-ifc-stair").scroll_into_view_if_needed()
        assert el("inspect-ifc-stair").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        page.screenshot(path=str(out/("touch.png" if touch else "desktop.png")))
        choose("pdf-file","ifc",source+b"\n")
        expect(rows.locator("li")).to_have_count(0)
        expect(el("inspect-ifc-stair-button")).to_be_disabled()
        choose("inspect-ifc-stair-file", "json", review)
        check(422)
        expect(el("inspect-ifc-stair-status")).to_contain_text("exact IFC bytes")
        choose("pdf-file","ifc",source)
        choose("inspect-ifc-stair-file", "json", review)
        page.evaluate("""() => {
          const original=window.fetch.bind(window);
          window.fetch=async (url,params)=>{
            if(url!=="/api/ifc-stair-side-review")return original(url,params);
            const response=await original(url,{...params,signal:undefined});
            const result=await response.json();
            await new Promise(resolve=>{window.archiRelease=resolve;});
            return {ok:response.ok,json:async()=>{
              setTimeout(()=>{window.archiSettled=true;},0);
              return result;
            }};
          };
        }""")
        with page.expect_response(endpoint) as event:
            hit(el("inspect-ifc-stair-button"))
        assert event.value.status == 200
        page.wait_for_function("() => typeof window.archiRelease==='function'",polling=50,timeout=5000)
        choose("pdf-file","ifc",source+b"\n")
        page.evaluate("() => {window.archiRelease();}")
        page.wait_for_function("() => window.archiSettled===true",polling=50)
        expect(rows.locator("li")).to_have_count(0)
        expect(el("inspect-ifc-stair-status")).to_be_empty()
        expect(el("inspect-ifc-stair-button")).to_be_disabled()
        posts=[address for method,address in requests if method=="POST"]
        assert posts == [endpoint] * 3, posts
        assert all(address.startswith(url+"/") or address==url for _,address in requests), requests
        assert not errors, errors
        print(("Touch" if touch else "Desktop"), "PASS exact inputs, three statuses, mismatch and stale reply, read-only origin", flush=True)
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
            source, review = fixture()
            raw=len(review).to_bytes(4,"big")+review+source
            for origin,body,ctype,status in [
                ("https://example.invalid",raw,"application/vnd.archi.stair-review",403),
                (url,b"\x00\x01\x00\x00"+raw,"application/vnd.archi.stair-review",422),
                (url,raw,"text/plain",422),
            ]:
                request=Request(url+"/api/ifc-stair-side-review",data=body,
                                headers={"Origin":origin,"Content-Type":ctype})
                try:
                    urlopen(request,timeout=5)
                except HTTPError as error:
                    assert error.code==status, error.read()
                else:
                    raise AssertionError("Expected request refusal")
            assert snapshot()==initial
            print("Invalid framing, wrong MIME and cross-origin refused; exact project store unchanged",flush=True)
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=30)
