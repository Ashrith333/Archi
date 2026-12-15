"""Read-only saved North revision comparison using real desktop and touch Chromium."""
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
            page=ctx.new_page();errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(origin+"/?project="+pid)
            el=page.locator
            expect(el("#revision")).to_have_attribute("data-revision","4",timeout=30000)
            def press(loc):
                if width==390:loc.tap(timeout=27000)
                else:loc.click(timeout=27000)
            def ask(phrase):
                with page.expect_response(lambda r:r.url.endswith("/north-edit-chat/propose"),timeout=45000) as ready:
                    el("#north-chat-input").fill(phrase)
                    press(el("#north-chat-preview"))
                return checked(ready.value).json()
            r=el("#north-chat-review")
            expect(el("#north-chat-guide")).to_contain_text("Typing a new request discards the unsaved preview or pending question")
            pending=ask("Make the Music Room 25 mm wider")["result"]
            assert pending["operation"]["delta_mm"]==25
            expect(r.get_by_role("button",name="Save divider move")).to_be_visible()
            el("#north-chat-input").fill("What changed since revision 3?")
            expect(r.get_by_role("button",name="Save divider move")).to_have_count(0)
            packet=ask("What changed since revision 3?")
            assert packet["kind"]=="north_chat_compare" and packet["result"]["to_revision"]==4
            expect(r).to_contain_text("Saved changes · R3 → R4")
            expect(r).to_contain_text("Shared divider: 200 mm east")
            expect(r).to_contain_text("7,850 mm → 8,050 mm clear east–west")
            expect(r).to_contain_text("Recorded exterior matches; recorded open court matches")
            expect(r.locator("button")).to_have_count(0)
            open4=r.get_by_role("link",name="Open R4")
            plan=r.get_by_role("link",name="View R4 plan")
            expect(open4).to_have_attribute("href","/?project="+pid+"&revision=4")
            expect(plan).to_have_attribute("href",at+"/export/split-plan?revision=4")
            assert files(store/pid)==pre4
            door=native("Move the North walk doorway for Music Room 10 cm east",4)
            post(at+"/five-room-door/apply",{"operation":door["operation"],"review_token":door["review_token"]})
            pre5=files(store/pid)
            assert get(plan.get_attribute("href")).body()==plan4
            press(open4)
            expect(el("#revision")).to_have_attribute("data-revision","4",timeout=30000)
            assert page.url.endswith("?project="+pid+"&revision=4")
            expect(el("#north-chat")).to_be_hidden()
            press(el("#return-latest"))
            expect(el("#revision")).to_have_attribute("data-revision","5",timeout=30000)
            later=ask("What changed since revision 3?")
            assert later["result"]["to_revision"]==5
            expect(r).to_contain_text("Music Room walk doorway: 100 mm east")
            expect(r).to_contain_text("Guest Room walk doorway: unchanged")
            expect(r).to_contain_text("Saved snapshots only. No change was made.")
            expect(r.locator("button")).to_have_count(0)
            assert get(at+"/export/step?revision=3").body()==old_step
            assert get(at+"/drawings/C101?revision=1").body()==old_plan
            assert files(store/pid)==pre5 and not errors,errors
            out.mkdir(parents=True,exist_ok=True)
            r.screenshot(path=out/f"north-saved-compare-{width}.png")
            print(f"PASS {width}: saved-only R3→R4/R5 comparison, pinned R4 deep link after R5, no Save or writes.",flush=True)
            ctx.close()
        browser.close()
        api.dispose()
    finally:
        server.terminate()
        server.wait(timeout=40)
