"""Verified desktop/touch reviewer with the independent marked vector fixture."""
from pathlib import Path
import os
import sys

from playwright.sync_api import expect,sync_playwright
from test_marked_stack_http import MarkedStackHTTP as Harness,files,PATH


def test_view(browser,origin,touch,out):
    context=browser.new_context(viewport={"width":390 if touch else 1440,"height":900},
                                is_mobile=touch,has_touch=touch)
    page=context.new_page()
    errors=[];requests=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:requests.append((r.method,r.url)))
    E=page.locator
    hit=lambda selector: E(selector).tap() if touch else E(selector).click()
    result=E("#stack-result"); message=E("#stack-status")
    pdf,man=files(); wrong_pdf,wrong_man=files(footprint_defect="absent")
    def inputs(p,m):
        E("#stack-pdf").set_input_files({"name":"sample.pdf","mimeType":"application/pdf","buffer":p})
        E("#stack-manifest").set_input_files({"name":"review.json","mimeType":"application/json","buffer":m})
    def review(code):
        with page.expect_response(origin+PATH) as event:
            hit("#stack-review")
        assert event.value.status==code
    try:
        page.goto(origin+"/")
        hit('a[href="/review-marked-stack"]')
        expect(E("h1")).to_have_text("Review a marked five-level drawing")
        expect(E("#stack-review")).to_be_disabled()
        inputs(pdf,man);review(200)
        expect(result).to_be_visible()
        expect(E("#stack-footprint")).to_have_text("Shared drawn footprint: 8839.2 mm × 7924.8 mm.")
        expect(E("#stack-void")).to_contain_text("First floor only")
        expect(E("#stack-levels li")).to_have_count(5)
        expect(E("#stack-levels li").nth(1)).to_contain_text("slab top 2845 mm; thickness 197 mm")
        expect(result).to_contain_text("not extracted from the PDF")
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        if touch:expect(E("#stack-result-title")).to_be_in_viewport()
        page.screenshot(path=out/("marked-touch.png" if touch else "marked-desktop.png"))
        inputs(wrong_pdf,wrong_man)
        expect(result).to_be_hidden()
        review(422);expect(message).to_contain_text("did not prove")
        expect(result).to_be_hidden()

        # Hold a genuine successful local HTTP response, then change the files.
        # A stale result must never replace the newer refusal.
        inputs(pdf,man)
        held=[]
        def hold(route):
            held.append((route,route.fetch()))
        page.route(origin+PATH,hold,times=1)
        hit("#stack-review")
        expect(message).to_contain_text("Checking")
        for _ in range(100):
            if held:
                break
            page.wait_for_timeout(25)
        assert len(held)==1 and held[0][1].ok,[(r.url,r.status) for _,r in held]
        inputs(wrong_pdf,wrong_man)
        expect(E("#stack-review")).to_be_enabled()
        review(422);expect(message).to_contain_text("did not prove")
        try:
            held[0][0].fulfill(response=held[0][1])
        except Exception as exc:
            # Chromium may have discarded the cancelled intercepted fetch.
            if "Invalid InterceptionId" not in str(exc):raise
        expect(result).to_be_hidden()
        expect(message).to_contain_text("did not prove")
        assert not errors,errors
        assert [url for method,url in requests if method!="GET"]==[origin+PATH]*4,requests
        assert all(url.startswith(origin+"/") for _,url in requests),requests
        print("PASS",390 if touch else 1440,"touch" if touch else "mouse",flush=True)
    finally:
        context.close()


if __name__=="__main__":
    out=Path(sys.argv[1]);out.mkdir()
    Harness.setUpClass()
    try:
        before=Harness().snapshot()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],args=["--no-sandbox"])
            for touch in (False,True):
                test_view(browser,Harness.origin,touch,out)
                assert Harness().snapshot()==before
            browser.close()
    finally:
        Harness.doClassCleanups()
