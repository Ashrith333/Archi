"""Real DOM previews, cancel, explicit Save and the resulting mixed workspace."""
import argparse
import hashlib
from pathlib import Path
import subprocess,sys,tempfile
from playwright.sync_api import sync_playwright,expect
from test_north_split_review_http import BASE
from test_dxf import read_step

if __name__!="__main__":
    raise RuntimeError("Run the standalone browser check as a script.")
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("--chromium",required=True,type=Path,help="Path to an installed Chromium executable")
p.add_argument("--output",required=True,type=Path,help="Directory for browser evidence screenshots")
args=p.parse_args()
HERE=args.output.resolve()
HERE.mkdir(parents=True,exist_ok=True)
APP=Path(__file__).resolve().parents[1]/"archi"/"app.py"
CHROME=args.chromium.resolve()

with tempfile.TemporaryDirectory() as td,sync_playwright() as pw:
    store=Path(td)/"store";store.mkdir(mode=0o700)
    def launch():
        app=subprocess.Popen([sys.executable,str(APP),"--port","0","--data",str(store)],stdout=subprocess.PIPE,text=True)
        origin=app.stdout.readline().strip().split()[-1]
        return app,origin,pw.request.new_context(base_url=origin)
    def post(api,url,d):
        hit=api.post(url,data=d);assert hit.ok,hit.text();return hit.json()
    def get(api,url):
        hit=api.get(url);assert hit.ok,hit.text();return hit
    def close(app): app.terminate();app.wait(timeout=15);app.stdout.close()
    def digests(root):
        return {str(f.relative_to(root)):hashlib.sha256(f.read_bytes()).hexdigest()
                for f in root.rglob("*") if f.is_file()}
    remember=[]
    app,origin,api=launch()
    try:
        browser=pw.chromium.launch(executable_path=str(CHROME),args=["--no-sandbox"])
        for width in (1440,390):
            reviewed=post(api,"/api/brief/preview",{"brief":BASE})
            project=post(api,"/api/projects/from-brief",{"brief":BASE,"review_token":reviewed["review_token"]})
            pid=project["id"];at="/api/projects/"+pid
            post(api,at+"/rules",{"revision":1,"exterior_locked":True})
            before={n:digests(store/pid/f"revision-{n}") for n in (1,2)}
            old_step=get(api,at+"/export/step?revision=1").body()
            old_pdf=get(api,at+"/export/drawing-set?revision=1").body()
            page=browser.new_page(viewport={"width":width,"height":940 if width>400 else 844},accept_downloads=True)
            errors=[];page.on("pageerror",lambda error:errors.append(str(error)))
            page.goto(origin+"/?project="+pid);el=page.locator
            expect(el("#revision")).to_have_attribute("data-revision","2",timeout=20000)
            form=el("#north-split")
            form.locator(":scope > summary").click()
            wanted={"center":8130,"thickness":180}
            for side,name,x in (("west","Music Room",6200),("east","Guest Room",10100)):
                wanted.update({side+"-name":name,side+"-center":x,side+"-width":930,side+"-height":2130,side+"-sill":0})
            for key,value in wanted.items():el("#split-"+key).fill(str(value))
            frozen=digests(store/pid)
            expect(el("#north-split-apply")).to_have_count(0)
            el("#north-split-submit").click()
            result=el("#north-split-result")
            expect(result).to_be_visible(timeout=20000)
            expect(result).to_contain_text("Unsaved concept")
            expect(result).to_contain_text("Other editing and restoring")
            expect(result).to_contain_text("Music Room")
            expect(el("#north-split-apply")).to_be_disabled()
            expect(el("#north-split-ack")).not_to_be_checked()
            acknowledgment=el("#north-split-result label span")
            expect(acknowledgment).to_contain_text("8 North divider moves, 1 walk doorway move. No restore.")
            caption=acknowledgment.bounding_box()
            assert caption["width"]>150 and caption["height"]<65,caption
            el("#north-split-ack").check()
            expect(el("#north-split-apply")).to_be_enabled()
            result.screenshot(path=str(HERE/f"approval-{width}.png"))
            el("#north-split-cancel").click()
            expect(result).to_be_hidden()
            expect(el("#north-split-status")).to_contain_text("Nothing was saved")
            assert frozen==digests(store/pid)
            # Changing any field discards the previously signed approval, even if reverted.
            el("#north-split-submit").click()
            expect(el("#north-split-apply")).to_be_visible(timeout=20000)
            el("#split-west-center").fill("6210")
            expect(el("#north-split-apply")).to_have_count(0)
            el("#split-west-center").fill("6200")
            el("#north-split-submit").click()
            expect(el("#north-split-apply")).to_be_visible(timeout=20000)
            assert frozen==digests(store/pid)
            expect(el("#north-split-apply")).to_be_disabled()
            el("#north-split-ack").check()
            expect(el("#north-split-apply")).to_be_enabled()
            with page.expect_response(lambda r:r.url.endswith("/north-split-review/apply"),timeout=25000) as applied:
                el("#north-split-apply").click()
            assert applied.value.status==201,applied.value.text()
            expect(el("#revision")).to_have_attribute("data-revision","3",timeout=20000)
            expect(form).to_be_hidden()
            expect(el("#five-room-door")).to_be_visible()
            expect(el("#workspace-sheets")).to_be_hidden()
            page.wait_for_function("() => {const i=document.querySelector('#saved-split-plan-image');return i.complete&&i.naturalWidth>0;}")
            el("#saved-split-plan").screenshot(path=str(HERE/f"saved-{width}.png"))
            el("#workspace-model").click()
            expect(el("#geometry")).to_have_attribute("data-parts","21")
            el("#open-export").click()
            with page.expect_download() as dl:el("#export-step").click()
            assert dl.value.suggested_filename=="archi-five-room-r3.step"
            native=Path(dl.value.path()).read_bytes()
            assert len(read_step(native,Path(td)))==21
            el("#open-history").click()
            el('[data-open-revision="1"]').click()
            expect(el("#revision")).to_have_attribute("data-revision","1")
            el("#workspace-sheets").click()
            expect(el("#sheet-image")).to_be_visible(timeout=22000)
            el("#sheet-image").screenshot(path=str(HERE/f"archive-{width}.png"))
            el("#return-latest").click()
            expect(el("#revision")).to_have_attribute("data-revision","3")
            assert before=={n:digests(store/pid/f"revision-{n}") for n in (1,2)}
            remember.append((at,native,old_pdf,old_step))
            assert not errors,errors
            page.close()
    finally:close(app)
    app,origin,api=launch()
    try:
        for at,native,old_pdf,old_step in remember:
            assert get(api,at).json()["checks"]["solids"]==21
            assert get(api,at+"/export/step?revision=3").body()==native
            assert get(api,at+"/export/step?revision=1").body()==old_step
            assert get(api,at+"/export/drawing-set?revision=1").body()==old_pdf
        print("PASS 1440/390: preview cancel/changed form no writes; explicit signed Save; exact STEP; archived C101; restart reopens saved and prior assets unchanged.")
    finally:close(app)
