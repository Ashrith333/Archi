"""Private saved North milestone using real desktop and touch Chromium."""
import argparse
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
        for width in (1440,390):
            ctx=browser.new_context(viewport={"width":width,"height":940 if width>400 else 844},
                                    has_touch=width==390,is_mobile=width==390)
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
            old_model=get(at).json()["model"]
            old_step=get(at+"/export/step?revision=3").body()
            old_plan=get(at+"/drawings/C101?revision=1").body()
            before=files(store/pid)
            def native(phrase,n):
                return post(at+"/north-edit-chat/propose",{"base_revision":n,"instruction":phrase})["result"]
            width_review=native("Make the Music Room 200 mm wider",3)
            post(at+"/five-room-divider/apply",{"operation":width_review["operation"],"review_token":width_review["review_token"]})
            pre4=files(store/pid)
            plan4=get(at+"/export/split-plan?revision=4").body()
            def press(loc):
                if width==390:loc.tap(timeout=27000)
                else:loc.click(timeout=27000)
            def history(page,n):
                page.goto(origin+"/?project="+pid)
                expect(page.locator("#revision")).to_have_attribute("data-revision",str(n),timeout=30000)
                press(page.locator("#open-history"))
                press(page.locator("#north-milestones summary"))
                expect(page.locator("#north-milestone-form")).to_be_visible()
            page=ctx.new_page()
            history(page,4)
            page.locator("#north-milestone-title").fill("Courtyard layout for review")
            page.locator("#north-milestone-rationale").fill("Confirm the clear widths & review <stage>.")
            press(page.get_by_role("button",name="Save milestone"))
            expect(page.locator("#north-milestone-status")).to_contain_text("Saved milestone for R4.")
            assert files(store/pid)==pre4
            ctx.close()
            door=native("Move the North walk doorway for Music Room 10 cm east",4)
            post(at+"/five-room-door/apply",{"operation":door["operation"],"review_token":door["review_token"]})
            pre5=files(store/pid)
            ctx=browser.new_context(viewport={"width":width,"height":940 if width>400 else 844},
                                    has_touch=width==390,is_mobile=width==390)
            page=ctx.new_page()
            history(page,5)
            link=page.get_by_role("link",name="Courtyard layout for review · R4")
            expect(link).to_have_attribute("href","/?project="+pid+"&revision=4")
            expect(page.locator("#north-milestone-list")).to_contain_text("Confirm the clear widths & review <stage>.")
            expect(page.locator("#north-milestone-list stage")).to_have_count(0)
            out.mkdir(parents=True,exist_ok=True)
            page.locator("#north-milestones").screenshot(path=out/f"north-milestone-{width}.png")
            press(link)
            expect(page.locator("#revision")).to_have_attribute("data-revision","4")
            assert page.url.endswith("?project="+pid+"&revision=4")
            press(page.locator("#open-history"))
            press(page.locator("#north-milestones summary"))
            expect(page.locator("#north-milestone-title")).to_have_value("Courtyard layout for review")
            page.locator("#north-milestone-title").fill("Review ready")
            press(page.get_by_role("button",name="Save milestone"))
            expect(page.get_by_role("link",name="Review ready · R4")).to_be_visible()
            press(page.get_by_role("button",name="Remove milestone"))
            expect(page.locator("#north-milestone-status")).to_contain_text("Removed milestone from R4.")
            expect(page.get_by_role("link",name="Review ready · R4")).to_have_count(0)
            # Actual server API record exceeds the old JS UTF-16 limits, but is valid in Unicode codepoints.
            endpoint=at+"/north-milestones"
            row=next(r for r in get(endpoint).json()["revisions"] if r["revision"]==4)
            text={"title":"🏡"*40+" review","rationale":"😀"*122+" rationale"}
            saved=post(endpoint,{"revision":4,"pin":row["pin"],"version":row["version"],"milestone":text})
            assert saved["row"]["milestone"]==text
            ctx.close()
            ctx=browser.new_context(viewport={"width":width,"height":940 if width>400 else 844},
                                    has_touch=width==390,is_mobile=width==390)
            page=ctx.new_page()
            history(page,5)
            expect(page.get_by_role("link",name=text["title"]+" · R4")).to_be_visible()
            expect(page.locator("#north-milestone-list")).to_contain_text(text["rationale"])
            page.locator("#north-milestone-revision").select_option("4")
            expect(page.locator("#north-milestone-title")).to_have_value(text["title"])
            expect(page.locator("#north-milestone-rationale")).to_have_value(text["rationale"])
            assert files(store/pid)==pre5
            assert get(at+"/export/split-plan?revision=4").body()==plan4
            assert get(at+"/export/step?revision=3").body()==old_step
            assert get(at+"/drawings/C101?revision=1").body()==old_plan
            print(f"PASS {width}: local R4 milestone survives a clean profile at R5, opens pinned R4, renames/removes; CAD unchanged.",flush=True)
            ctx.close()
        browser.close()
        api.dispose()
    finally:
        server.terminate()
        server.wait(timeout=40)
