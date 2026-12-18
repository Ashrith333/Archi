"""Actual desktop and touch annotation diagnosis. Never opens geometry review."""
import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect,sync_playwright

from test_l_dxf_annotation_check import drawing,LAnnotationEvidence
from test_measured_l_v2_experimental import V2,snapshot
from test_measured_l_hosted_review import source


def check(browser,w,out):
    with TemporaryDirectory() as temp:
        vault=Path(temp)/"v"
        helper=LAnnotationEvidence()
        process,url=helper.process(vault)
        original=drawing()
        before=snapshot(vault)
        touch=w==390
        context=browser.new_context(viewport={"width":w,"height":950},has_touch=touch,is_mobile=touch)
        page=context.new_page()
        requests=[]
        errors=[]
        page.on("request",lambda r:requests.append(r.url))
        page.on("pageerror",lambda e:errors.append(str(e)))
        def click(s):(page.locator(s).tap if touch else page.locator(s).click)()
        def pick(data):
            page.locator("#dxf-file").set_input_files({"name":"offset-clinic.dxf","mimeType":"application/dxf","buffer":data})
        try:
            page.goto(url+V2+"/workspace")
            click("#source-picker > summary")
            pick(original)
            click("#dxf-inspect")
            expect(page.locator("#status")).to_contain_text("no blocks, labels or dimensions")
            expect(page.locator("#dxf-form")).to_be_hidden()
            click("summary:has-text('Diagnose a refused labelled drawing')")
            page.locator("#dxf-annotation-layer").fill("ANNOT-FIELD")
            click("#dxf-annotation-check")
            expect(page.locator("#dxf-annotation-status")).to_contain_text("1 plain TEXT")
            expect(page.locator("#dxf-annotation-status")).to_contain_text("Source units: cm")
            expect(page.locator("#dxf-annotation-status")).to_contain_text(sha256(original).hexdigest())
            expect(page.locator("#dxf-form")).to_be_hidden()
            page.locator("#dxf-annotation-status").scroll_into_view_if_needed()
            assert page.evaluate("() => document.documentElement.scrollWidth === innerWidth")
            page.screenshot(path=out/f"{w}-annotation-check.png")
            page.locator("#dxf-annotation-layer").fill("wrong")
            expect(page.locator("#dxf-annotation-status")).to_be_empty()
            click("#dxf-annotation-check")
            expect(page.locator("#status")).to_contain_text("visible and thawed")
            page.locator("#dxf-annotation-layer").fill("ANNOT-FIELD")
            pick(drawing("mixed"))
            click("#dxf-annotation-check")
            expect(page.locator("#status")).to_contain_text("not mixed geometry")
            expect(page.locator("#dxf-form")).to_be_hidden()
            pick(source())
            click("#dxf-inspect")
            expect(page.locator("#dxf-form")).to_be_visible()
            expect(page.locator("#dxf-status")).to_contain_text("2 eligible contours")
            assert snapshot(vault)==before
            assert not errors and all(u.startswith(url+"/") and not u.endswith("/create") and not u.endswith("/review-dxf") for u in requests)
            print(f"PASS {w} {'touch' if touch else 'mouse'}: labelled original refused for model; annotation inventory, wrong/mixed layer refusal, geometry-only inspection; no writes")
        finally:
            context.close()
            helper.stop(process)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--chromium",required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=a.chromium,headless=True,args=["--no-sandbox"])
        for w in (1440,390):check(browser,w,a.out)
        browser.close()
