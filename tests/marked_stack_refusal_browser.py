"""Desktop/touch handoff from a rejected multi-floor PDF to bounded marked review."""
from pathlib import Path
import os
import sys

from playwright.sync_api import expect, sync_playwright
from test_marked_stack_http import MarkedStackHTTP as Harness, PATH, files
from test_pdf_scope_intake import pdf


def check(browser, origin, touch, out):
    width = 390 if touch else 1440
    errors, writes = [], []
    with browser.new_context(viewport={"width": width, "height": 900},
                             has_touch=touch, is_mobile=touch) as context:
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda req: writes.append(req.url) if req.method != "GET" else None)
        element = page.locator

        def hit(selector):
            locator = element(selector)
            (locator.tap if touch else locator.click)()

        def choose(selector, name, payload, mime="application/pdf"):
            element(selector).set_input_files({"name": name, "mimeType": mime, "buffer": payload})

        source = pdf("A143 | 4TH FLOOR PLAN")
        hint = element("#higher-floor-review-hint")
        store = Harness()
        before = store.snapshot()
        page.goto(origin + "/")
        expect(hint).to_be_hidden()
        for _ in range(2):
            choose("#pdf-file", "unmarked.pdf", source)
            with page.expect_response(origin + "/api/projects") as refused:
                hit("#upload-button")
            assert refused.value.status == 422
            expect(element("#status")).to_contain_text("no project was created")
            expect(hint).to_be_visible()
            expect(hint).to_contain_text("matching JSON manifest")
            assert store.snapshot() == before
            if _ == 0:
                choose("#pdf-file", "single.pdf", pdf("TYPICAL FLOOR FINISH: TERRAZZO"))
                expect(hint).to_be_hidden()
        page.screenshot(path=out / f"refusal-{width}.png")
        hit('a[href="/review-marked-stack"]')
        expect(element("h1")).to_have_text("Review a marked five-level drawing")
        expect(element("#stack-review")).to_be_disabled()
        for inp in ("#stack-pdf", "#stack-manifest"):
            assert element(inp).evaluate("input => input.files.length") == 0

        marked, manifest = files()
        choose("#stack-pdf", "unmarked.pdf", source)
        choose("#stack-manifest", "review.json", manifest, "application/json")
        with page.expect_response(origin + PATH) as refused:
            hit("#stack-review")
        assert refused.value.status == 422
        expect(element("#stack-result")).to_be_hidden()
        choose("#stack-pdf", "marked.pdf", marked)
        with page.expect_response(origin + PATH) as reviewed:
            hit("#stack-review")
        assert reviewed.value.status == 200
        expect(element("#stack-levels li")).to_have_count(5)
        expect(element("#stack-scope")).to_contain_text("No project, CAD file, or export was created")
        assert store.snapshot() == before
        assert not errors and writes == [origin + "/api/projects"] * 2 + [origin + PATH] * 2
        print(f"PASS {width}: refusal, contextual help, replacement reset, explicit reselect, evidence only")


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.mkdir()
    Harness.setUpClass()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"])
            for mobile in (False, True):
                check(browser, Harness.origin, mobile, output)
            browser.close()
    finally:
        Harness.doClassCleanups()
