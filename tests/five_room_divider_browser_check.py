"""Two successive signed moves in desktop and narrow headless browser."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright,expect
from test_north_split_review_http import BASE

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("--chromium",required=True,type=Path)
p.add_argument("--output",required=True,type=Path)
args=p.parse_args()
OUT=args.output.resolve();OUT.mkdir(parents=True,exist_ok=True)
APP=Path(__file__).resolve().parents[1]/"archi"/"app.py"
with tempfile.TemporaryDirectory() as td,sync_playwright() as pw:
    store=Path(td)/"store";store.mkdir(mode=0o700)
    server=subprocess.Popen([sys.executable,str(APP),"--port","0","--data",str(store)],stdout=subprocess.PIPE,text=True)
    try:
        origin=server.stdout.readline().strip().split()[-1]
        api=pw.request.new_context(base_url=origin)
        browser=pw.chromium.launch(executable_path=str(args.chromium.resolve()),args=["--no-sandbox"])
        def post(url,d):
            observed=api.post(url,data=d)
            assert observed.ok,observed.text()
            return observed.json()
        def get(url):
            observed=api.get(url)
            assert observed.ok,observed.text()
            return observed
        def digests(root):
            return {str(f.relative_to(root)):sha256(f.read_bytes()).hexdigest() for f in root.rglob("*") if f.is_file()}
        for width in (1440,390):
            start=post("/api/brief/preview",{"brief":BASE})
            project=post("/api/projects/from-brief",{"brief":BASE,"review_token":start["review_token"]})
            pid=project["id"];at="/api/projects/"+pid
            post(at+"/rules",{"revision":1,"exterior_locked":True})
            head=get(at).json()
            params={"revision":2,"fingerprint":head["project_features"]["north_split_review"]["fingerprint"],
                    "divider":{"center_mm":8130,"thickness_mm":180},"rooms":[
                {"name":name,"door":{"center_mm":x,"clear_width_mm":930,"height_mm":2130,"sill_mm":0}}
                for name,x in (("Music Room",6200),("Guest Room",10100))]}
            r=post(at+"/north-split-review",params)
            post(at+"/north-split-review/apply",{"draft":params,"review_token":r["review_token"],"acknowledge_read_only":True})
            old_step=get(at+"/export/step?revision=3").body()
            old_sheet=get(at+"/drawings/C101?revision=1").body()
            before=digests(store/pid)
            page=browser.new_page(viewport={"width":width,"height":940 if width>400 else 844},accept_downloads=True)
            errors=[];page.on("pageerror",lambda error:errors.append(str(error)))
            page.goto(origin+"/?project="+pid);el=page.locator
            expect(el("#revision")).to_have_attribute("data-revision","3",timeout=22000)
            expect(el("#plan-form")).to_be_hidden()
            tool=el("#five-room-divider")
            expect(tool).to_be_visible()
            expect(el("#five-room-divider-limit")).to_contain_text("8 of 8")
            tool.locator("summary").click()
            instruction=el("#five-room-divider-instruction")
            preview=el("#five-room-divider-preview")
            result=el("#five-room-divider-result")
            save=el("#five-room-divider-save")
            cancel=el("#five-room-divider-cancel")
            instruction.fill("Shift the divider between Music Room and Guest Room by 420 east")
            preview.click()
            expect(el("#five-room-divider-status")).to_contain_text("unit")
            expect(save).to_have_count(0)
            expect(el("#five-room-divider-limit")).to_contain_text("8 of 8")
            assert before==digests(store/pid)
            instruction.fill("Could we nudge the shared wall between Music Room and Guest Room eastward by 42 centimetres?")
            text=instruction.input_value()
            with page.expect_response(lambda r:r.url.endswith("/five-room-divider/propose") and
                                      (r.request.post_data_json or {}).get("instruction")==text) as response:
                preview.click()
            token=response.value.json()
            assert token["operation"]=={"type":"courtyard_north_divider_move","base_revision":3,"delta_mm":420}
            expect(result).to_be_visible()
            for text in ("Unsaved divider move","23.3214","21.0654","Both doors, the exterior and the open court stay fixed"):
                expect(result).to_contain_text(text)
            assert result.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            result.screenshot(path=str(OUT/f"divider-preview-{width}.png"),animations="disabled")
            cancel.click()
            expect(result).to_be_hidden()
            expect(el("#five-room-divider-status")).to_contain_text("Nothing was saved")
            expect(el("#five-room-divider-limit")).to_contain_text("8 of 8")
            assert before==digests(store/pid)
            assert (store/pid/"current").read_bytes()==b"3"
            instruction.fill("Shift the divider between Guest Room and Music Room by 420 mm east.")
            preview.click()
            expect(save).to_be_visible()
            instruction.fill("Shift the divider between Guest Room and Music Room by 419 mm east.")
            expect(save).to_have_count(0)
            instruction.fill("Shift the divider between Guest Room and Music Room by 420 mm east.")
            preview.click()
            expect(save).to_be_visible()
            assert before==digests(store/pid)
            with page.expect_response(lambda r:r.url.endswith("/five-room-divider/apply"),timeout=25000) as applied:
                save.click()
            assert applied.value.status==201,applied.value.text()
            expect(el("#revision")).to_have_attribute("data-revision","4",timeout=20000)
            expect(tool).to_be_visible()
            expect(el("#five-room-divider-limit")).to_contain_text("7 of 8")
            tool.locator("summary").click()
            instruction.fill("Move the divider between Music Room and Guest Room 1100 mm east.")
            preview.click()
            expect(el("#five-room-divider-status")).to_contain_text("door")
            expect(el("#five-room-divider-limit")).to_contain_text("7 of 8")
            expect(save).to_have_count(0)
            r4_bytes=get(at+"/export/step?revision=4").body()
            before_second=digests(store/pid)
            instruction.fill("For Music Room and Guest Room, shift their shared wall by 90 millimetres toward the west.")
            text=instruction.input_value()
            with page.expect_response(lambda r:r.url.endswith("/five-room-divider/propose") and
                                      (r.request.post_data_json or {}).get("instruction")==text) as response:
                preview.click()
            token=response.value.json()
            assert token["operation"]=={"type":"courtyard_north_divider_move","base_revision":4,"delta_mm":-90}
            expect(result).to_be_visible()
            expect(result).to_contain_text("Unsaved divider move · from R4")
            expect(result).to_contain_text("23.0676")
            assert before_second==digests(store/pid)
            result.screenshot(path=str(OUT/f"r5-preview-{width}.png"),animations="disabled")
            with page.expect_response(lambda r:r.url.endswith("/five-room-divider/apply"),timeout=25000) as applied:
                save.click()
            assert applied.value.status==201,applied.value.text()
            expect(el("#revision")).to_have_attribute("data-revision","5",timeout=20000)
            expect(el("#five-room-divider-limit")).to_contain_text("6 of 8")
            page.wait_for_function("() => {const i=document.querySelector('#saved-split-plan-image');return i.complete&&i.naturalWidth>0;}")
            el("#saved-split-plan").screenshot(path=str(OUT/f"divider-saved-{width}.png"),animations="disabled")
            el("#open-export").click()
            with page.expect_download() as dl: el("#export-step").click()
            assert dl.value.suggested_filename=="archi-five-room-r5.step"
            step=Path(dl.value.path()).read_bytes()
            (OUT/f"followon-{width}-r5.step").write_bytes(step)
            (OUT/f"followon-{width}-r3.step").write_bytes(old_step)
            el("#open-history").click()
            expect(el("#history-panel")).to_contain_text("420 mm east")
            expect(el("#history-panel")).to_contain_text("90 mm west")
            el('[data-open-revision="4"]').click()
            expect(el("#revision")).to_have_attribute("data-revision","4")
            expect(tool).to_be_hidden()
            expect(el("#five-room-divider-limit")).to_be_hidden()
            el("#open-history").click() if el("#history-panel").is_hidden() else None
            el('[data-open-revision="3"]').click()
            expect(el("#revision")).to_have_attribute("data-revision","3")
            expect(tool).to_be_hidden()
            expect(el("#five-room-divider-limit")).to_be_hidden()
            el("#open-history").click() if el("#history-panel").is_hidden() else None
            el('[data-open-revision="1"]').click()
            expect(el("#revision")).to_have_attribute("data-revision","1")
            el("#workspace-sheets").click()
            expect(el("#sheet-image")).to_be_visible(timeout=25000)
            el("#sheet-image").screenshot(path=str(OUT/f"divider-archive-{width}.png"),animations="disabled")
            assert get(at+"/drawings/C101?revision=1").body()==old_sheet
            assert get(at+"/export/step?revision=3").body()==old_step
            assert get(at+"/export/step?revision=4").body()==r4_bytes
            assert get(at+"/export/step?revision=5").body()==step
            current=digests(store/pid)
            for name,value in before.items():
                if name.startswith("revision-"):assert current[name]==value
            el("#return-latest").click()
            expect(el("#revision")).to_have_attribute("data-revision","5")
            assert not errors,errors
            page.close()
        print("PASS Chromium 1440/390: targeted unit prompt, exact named English proposal, cancel/alteration no writes, signed save, archived R3 and R1 C101, native STEP download.")
    finally:
        server.terminate();server.wait(timeout=15);server.stdout.close()
