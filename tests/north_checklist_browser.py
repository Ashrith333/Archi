"""Portable Studio Review Checklist using real desktop and touch Chromium."""
import argparse
import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright,expect
from test_north_split_review_http import BASE

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("--chromium",type=Path,required=True)
p.add_argument("--output",type=Path,required=True)
opts=p.parse_args()
out=opts.output.resolve()
app=Path(__file__).resolve().parents[1]/"archi"/"app.py"
wall="room_divider_north_split"

def files(root):
    return {str(f.relative_to(root)):sha256(f.read_bytes()).hexdigest()
            for f in root.rglob("*") if f.is_file()}

def checked(r):
    assert r.ok,(r.status,r.text()[:700])
    return r

with tempfile.TemporaryDirectory() as td,sync_playwright() as pw:
    store=Path(td)/"projects"
    server=subprocess.Popen([sys.executable,"-B",str(app),"--port","0","--data",str(store),"--enable-north-room-composer"],
                            stdout=subprocess.PIPE,text=True)
    try:
        line=server.stdout.readline().strip()
        origin=line.split()[-1].rstrip("/")
        assert origin.startswith("http://127.0.0.1:"),line
        api=pw.request.new_context(base_url=origin)
        browser=pw.chromium.launch(executable_path=str(opts.chromium.resolve()),args=["--no-sandbox"])
        def post(path,body): return checked(api.post(path,data=body)).json()
        def get(path): return checked(api.get(path))
        def split():
            project=post("/api/brief/preview",{"brief":BASE})
            head=post("/api/projects/from-brief",{"brief":BASE,"review_token":project["review_token"]})
            pid=head["id"];at="/api/projects/"+pid
            post(at+"/rules",{"revision":1,"exterior_locked":True})
            head=get(at).json()
            params={"revision":2,"fingerprint":head["project_features"]["north_split_review"]["fingerprint"],
                    "divider":{"center_mm":8130,"thickness_mm":180},"rooms":[
                        {"name":name,"door":{"center_mm":x,"clear_width_mm":930,"height_mm":2130,"sill_mm":0}}
                        for name,x in (("Music Room",6200),("Guest Room",10100))]}
            checked_split=post(at+"/north-split-review",params)
            post(at+"/north-split-review/apply",{"draft":params,"review_token":checked_split["review_token"],"acknowledge_read_only":True})
            return pid,at
        out.mkdir(parents=True,exist_ok=True)
        for width in (1440,390):
            pid,at=split()
            w=post(at+"/north-edit-chat/propose",{"base_revision":3,"instruction":"Make the Music Room 200 mm wider"})["result"]
            post(at+"/five-room-divider/apply",{"operation":w["operation"],"review_token":w["review_token"]})
            other,other_at=split()
            immutable=files(store)
            plan4=get(at+"/export/split-plan?revision=4").body()
            plan3=get(other_at+"/export/split-plan?revision=3").body()
            def press(loc):
                if width==390:loc.tap(timeout=27000)
                else:loc.click(timeout=27000)
            def open_checklist(project,rev):
                ctx=browser.new_context(viewport={"width":width,"height":940 if width>400 else 844},
                                        has_touch=width==390,is_mobile=width==390,accept_downloads=True)
                page=ctx.new_page()
                page.goto(origin+"/?project="+project)
                expect(page.locator("#revision")).to_have_attribute("data-revision",str(rev),timeout=30000)
                press(page.locator("#open-history"))
                panel=page.locator("#north-checklist")
                press(panel.locator("summary"))
                expect(panel.locator("#north-checklist-selected")).to_have_value(str(rev),timeout=15000)
                return ctx,panel
            ctx,panel=open_checklist(pid,4)
            raw=panel.locator("#north-checklist-template"); shown=panel.locator("#north-checklist-result")
            action=panel.get_by_role("button",name="Run saved revision checklist")
            expect(action).to_be_disabled()
            press(panel.get_by_role("button",name="Use starter checklist"))
            expect(shown.locator("li")).to_have_count(0)
            press(action)
            expect(shown).to_contain_text("Unknown · Recorded exterior and court match baseline")
            expect(shown).to_contain_text("No baseline selected.")
            expect(shown).to_contain_text("Fail · Minimum clear")
            expect(shown).to_contain_text("Pass · Minimum geometric span")
            panel.locator("#north-checklist-baseline").select_option("3")
            expect(shown.locator("li")).to_have_count(0)
            press(action)
            expect(shown).to_contain_text("Saved R4 · baseline R3")
            expect(shown).to_contain_text("Exterior matches; open court matches.")
            expect(shown).to_contain_text("Music Room 8,050 mm; Guest Room 7,690 mm")
            expect(shown).to_contain_text("Music Room 930 mm; Guest Room 930 mm")
            expect(shown.get_by_role("link",name="View pinned R4 plan")).to_have_attribute(
                "href",at+"/export/split-plan?revision=4")
            invariant=json.loads(raw.input_value())
            template=out/f"portable-{width}.json"
            with panel.page.expect_download(timeout=20000) as capture:
                press(panel.get_by_role("button",name="Download JSON"))
            capture.value.save_as(template)
            assert json.loads(template.read_text())==invariant and pid not in template.read_text()
            panel.screenshot(path=out/f"studio-checklist-{width}.png")
            ctx.close()
            ctx,panel=open_checklist(other,3)
            padded=out/f"portable-padded-{width}.json"
            canon=template.read_text()
            padded.write_text(canon+"\t"*(2830-len(canon)))
            too_large=out/f"portable-over-limit-{width}.json"
            too_large.write_text(canon+" "*3000)
            panel.locator("#north-checklist-file").set_input_files(too_large)
            expect(panel.locator("#north-checklist-status")).to_contain_text("no larger than 3,000 bytes")
            shown=panel.locator("#north-checklist-result")
            panel.locator("#north-checklist-file").set_input_files(padded)
            expect(panel.locator("#north-checklist-status")).to_contain_text("Checklist imported.")
            expect(shown.locator("li")).to_have_count(0)
            press(panel.get_by_role("button",name="Run saved revision checklist"))
            expect(shown).to_contain_text("Music Room 7,850 mm; Guest Room 7,890 mm")
            expect(shown).to_contain_text("Pass · Minimum clear")
            expect(shown.get_by_role("link",name="View pinned R3 plan")).to_have_attribute(
                "href",other_at+"/export/split-plan?revision=3")
            assert get(other_at+"/export/split-plan?revision=3").body()==plan3
            assert get(at+"/export/split-plan?revision=4").body()==plan4
            assert immutable==files(store)
            ctx.close()
            print(f"{width}px trusted {'touch' if width==390 else 'desktop'}: explicit checklist, baseline, measures, portable independent import, pinned plans and all model/store bytes unchanged",flush=True)
        browser.close()
    finally:
        server.terminate();server.wait(timeout=15)
