"""Desktop Save brief, then mobile reload and Ask in chat on one synthetic project."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright
from test_project_chat import BRIEF

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--chromium", required=True)
parser.add_argument("--output", type=Path, required=True)
options = parser.parse_args()
options.output.mkdir(parents=True, exist_ok=True)
app = Path(__file__).resolve().parents[1]/"archi"/"app.py"

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    store = Path(tmp)/"projects"
    store.mkdir(mode=0o700)
    service = subprocess.Popen([sys.executable, str(app), "--port","0","--data",str(store)],
                               stdout=subprocess.PIPE, text=True)
    try:
        root = service.stdout.readline().strip().split()[-1]
        api = pw.request.new_context(base_url=root, timeout=120000)
        response = api.post("/api/projects/from-brief", data={"brief":BRIEF})
        assert response.ok, response.text()
        original = response.json()
        path = "/api/projects/"+original["id"]
        browser = pw.chromium.launch(executable_path=options.chromium, args=["--no-sandbox"])
        expect.set_options(timeout=60000)
        for width in (1440,390):
            page = browser.new_page(viewport={"width":width,"height":900 if width==1440 else 844})
            page.set_default_timeout(120000)
            errors = []
            page.on("pageerror",lambda err:errors.append(str(err)))
            page.goto(root+"/?project="+original["id"])
            el = page.locator
            expect(el("#revision")).to_have_attribute("data-revision","1" if width==1440 else "2")
            el("#open-context").click()
            el("#fact-sizes summary").click()
            if width==1440:
                el("#fact-sentence").fill("Maybe plot 80 by 70 ft and change the house")
                el("#fact-sentence").press("Enter")
                expect(el("#fact-feedback")).to_contain_text("Nothing filled")
                expect(el("#fact-plot")).to_have_value("")
                el("#fact-sentence").fill("Plot about 80 by 70.50 ft.")
                el("#fact-check").click()
                expect(el("#fact-feedback")).to_contain_text("Check the plot")
                expect(el("#fact-footprint")).to_have_value("")
                el("#fact-footprint").select_option("stated")
                el("#fact-footprint-width").fill("8.15")
                el("#fact-footprint-depth").fill("5.34")
                el("#fact-footprint-unit").select_option("m")
                assert api.get(path+"/context").json()["revision"]==1
                with page.expect_response(lambda r:r.url.endswith("/context") and r.request.method=="POST") as action:
                    el("#context-save").click()
                result = action.value.json()
                assert result["model"]==original["model"] and result["revision"]==2
                expect(el("#context-feedback")).to_contain_text("Geometry unchanged")
                page.reload()
                expect(el("#revision")).to_have_attribute("data-revision","2")
                el("#open-context").click()
                if not el("#fact-plot").is_visible():
                    el("#fact-sizes summary").click()
            expect(el("#fact-plot-depth")).to_have_value("70.50")
            expect(el("#fact-footprint-width")).to_have_value("8.15")
            expect(el("#fact-plot")).to_have_value("approximate")
            expect(el("#fact-footprint")).to_have_value("stated")
            el("#context-save").scroll_into_view_if_needed()
            page.screenshot(path=options.output/f"facts-{width}.png")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            with page.expect_response(lambda r:r.url.endswith("/chat/propose")) as chat:
                el("#ask-assumptions").click()
            answer = chat.value.json()
            assert not answer["committed"] and "about 80 × 70.50 ft" in answer["summary"]
            assert api.get(path+"/context").json()["revision"]==2 and not errors, errors
            page.close()
            print(f"{width}: declared sizes survived reload, assumptions read-only, no page errors",flush=True)
        browser.close()
    finally:
        service.terminate()
        service.wait(timeout=30)
