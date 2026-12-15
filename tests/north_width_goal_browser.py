"""Measured North room width workflow using real desktop and touch Chromium."""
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
            page=ctx.new_page(); errors=[]; paths=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.on("request",lambda r:paths.append(r.url) if r.method=="POST" else None)
            page.goto(origin+"/?project="+pid)
            el=page.locator
            expect(el("#revision")).to_have_attribute("data-revision","3",timeout=22000)
            expect(el("#north-chat")).to_be_visible()
            chat=el("#north-chat-input")
            preview=el("#north-chat-preview"); result=el("#north-chat-review")
            save=result.locator("#five-room-divider-save")
            def press(loc):
                if width==390:loc.tap(timeout=22000)
                else:loc.click(timeout=22000)
            def enter(s):
                with page.expect_response(lambda r:r.url.endswith("/north-edit-chat/propose"),timeout=30000) as ready:
                    chat.fill(s);press(preview)
                return checked(ready.value).json()
            bad=enter("Make Music Room and Guest Room 200 mm wider")
            assert bad["kind"]=="north_chat_no_action" and not bad["committed"]
            expect(save).to_have_count(0)
            good=enter("Make the Music Room 200 mm wider")
            assert good.get("result",{}).get("operation",{}).get("delta_mm")==200,good
            assert good["width_goal"]==dict(room_id="room_north_west",room_name="Music Room",from_mm=7850,to_mm=8050)
            expect(result).to_contain_text("Clear width target: Music Room")
            expect(result).to_contain_text("7,850 → 8,050 mm clear east–west")
            expect(result).to_contain_text("7,890 → 7,690 mm clear east–west")
            expect(result).to_contain_text("22.137 → 22.701 m²")
            expect(result).to_contain_text("Move the North divider 200 mm east")
            expect(result).to_contain_text("Both doors, the exterior and the open court stay fixed.")
            expect(save).to_be_visible()
            assert files(store/pid)==before
            out.mkdir(parents=True,exist_ok=True)
            result.screenshot(path=out/f"north-width-goal-{width}.png")
            chat.fill("Make the Music Room 8.0 m wide")
            expect(save).to_have_count(0)
            exact=enter("Make the Music Room 8.0 m wide")
            assert exact["width_goal"]["to_mm"]==8000 and exact["result"]["operation"]["delta_mm"]==150
            with page.expect_response(lambda r:r.url.endswith("/five-room-divider/apply"),timeout=40000) as applied:
                press(save)
            assert applied.value.status==201, applied.value.text()
            expect(el("#revision")).to_have_attribute("data-revision","4",timeout=27000)
            current=get(at).json()["model"]
            assert get(at+"/export/step?revision=3").body()==old_step
            assert get(at+"/drawings/C101?revision=1").body()==old_plan
            assert current["portals"]==old_model["portals"] and current["court"]==old_model["court"]
            assert [w for w in current["walls"] if w["id"]!=wall]==[w for w in old_model["walls"] if w["id"]!=wall]
            assert current["rooms"][-2]["rect_mm"][2]-current["rooms"][-2]["rect_mm"][0]==8000
            assert not errors,errors
            print(f"PASS {width}: width sentence previews both rooms, edit clears approval, signed Save uses exact new width; prior files unchanged.",flush=True)
            ctx.close()
        browser.close()
        api.dispose()
    finally:
        server.terminate()
        server.wait(timeout=40)
