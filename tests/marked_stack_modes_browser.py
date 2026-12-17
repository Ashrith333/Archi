"""Real local desktop and touch checks for marked-plan evidence modes."""
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright
from test_marked_stack_http import MarkedStackHTTP as Harness, PATH, files
from test_multi_level_vector_opening_evidence import example
from test_multi_level_vector_wall_evidence import wall_fixture


def run(browser, origin, touch, output):
    with browser.new_context(viewport={"width":390 if touch else 1440,"height":900},
                             is_mobile=touch, has_touch=touch) as context:
        page = context.new_page()
        errors, action_urls = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda req: action_urls.append((req.method, req.url)))
        loc = page.locator
        hit = lambda selector: loc(selector).tap() if touch else loc(selector).click()
        mode, status = loc("#stack-mode"), loc("#stack-status")
        result, button = loc("#stack-result"), loc("#stack-download")

        def inputs(p, m):
            if not isinstance(m, bytes):
                m = json.dumps(m).encode()
            loc("#stack-pdf").set_input_files({"name":"sample.pdf", "mimeType":"application/pdf", "buffer":p})
            loc("#stack-manifest").set_input_files({"name":"review.json", "mimeType":"application/json", "buffer":m})

        def check(code, kind):
            with page.expect_response(origin+PATH) as event:
                hit("#stack-review")
            assert event.value.status == code
            assert event.value.request.headers.get("x-archi-review-mode") == kind

        page.goto(origin+"/")
        hit('a[href="/review-marked-stack"]')
        inputs(*files())
        check(200, None)
        expect(button).to_be_enabled()
        expect(button).to_be_visible()

        mode.select_option("walls")
        expect(result).to_be_hidden()
        check(422, "walls")
        expect(status).to_contain_text("did not prove")
        inputs(*wall_fixture())
        check(200, "walls")
        expect(loc("#stack-wall-list li")).to_have_count(3)
        expect(loc("#stack-opening")).to_be_hidden()
        expect(button).to_be_hidden()
        expect(button).to_be_disabled()

        mode.select_option("opening")
        inputs(*example())
        check(200, "opening")
        expect(loc("#stack-opening")).to_contain_text("950 mm opening span from 800 mm to 1750 mm")
        expect(button).to_be_hidden()
        expect(button).to_be_disabled()
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        page.screenshot(path=output/("opening-touch.png" if touch else "opening-desktop.png"))

        held = []
        def hold(route):
            held.append((route, route.fetch()))
        page.route(origin+PATH, hold, times=1)
        hit("#stack-review")
        expect(status).to_contain_text("Checking")
        for _ in range(100):
            if held:
                break
            page.wait_for_timeout(25)
        assert len(held) == 1 and held[0][1].ok
        mode.select_option("slab")
        expect(result).to_be_hidden()
        expect(button).to_be_disabled()
        inputs(*files())
        check(200, None)
        try:
            held[0][0].fulfill(response=held[0][1])
        except Exception as error:
            if "Invalid InterceptionId" not in str(error):
                raise
        expect(loc("#stack-opening")).to_be_hidden()
        expect(loc("#stack-wall-list li")).to_have_count(0)
        expect(button).to_be_enabled()
        assert not errors, errors
        assert [url for method, url in action_urls if method != "GET"] == [origin+PATH]*6
        assert all(url.startswith(origin+"/") for _, url in action_urls)
        print("PASS", "touch" if touch else "desktop", flush=True)


if __name__ == "__main__":
    out = Path(sys.argv[1]); out.mkdir()
    Harness.setUpClass()
    try:
        before = Harness().snapshot()
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],args=["--no-sandbox"])
            for touch in (False,True):
                run(browser,Harness.origin,touch,out)
                assert Harness().snapshot() == before
            browser.close()
    finally:
        Harness.doClassCleanups()
