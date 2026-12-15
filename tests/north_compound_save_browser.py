"""Explicit atomic North room width and doorway save using real desktop and touch Chromium."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright,expect
from test_north_compound_review import REACHABLE as BASE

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

            def press(loc):
                if width==390:loc.tap(timeout=22000)
                else:loc.click(timeout=22000)
            def enter(s):
                with page.expect_response(lambda r:r.url.endswith("/north-edit-chat/propose"),timeout=30000) as ready:
                    chat.fill(s);press(preview)
                return checked(ready.value).json()
            read=enter("Make the Music Room 200 mm wider and center its doorway.")
            assert read["kind"]=="north_chat_compound_review" and "review_token" not in read
            expect(result).to_contain_text("Two-step review · no edits saved")
            expect(result).to_contain_text("4,215 mm")
            expect(result.get_by_role("button")).to_have_count(0)
            prepare=el("#north-compound-prepare")
            save=el("#north-compound-apply")
            expect(prepare).to_be_visible()
            expect(save).not_to_be_visible()
            assert files(store/pid)==before
            with page.expect_response(lambda r:r.url.endswith("/north-compound/prepare"),timeout=30000) as ready:
                press(prepare)
            packet=checked(ready.value).json()
            assert packet["committed"] is False and packet["operation"]["target_width_mm"]==8050
            expect(save).to_be_visible()
            expect(el("#north-chat-status")).to_contain_text("Nothing has been saved yet.")
            assert files(store/pid)==before
            out.mkdir(parents=True,exist_ok=True)
            el("#north-chat").screenshot(path=out/f"north-compound-confirm-{width}.png")
            with page.expect_response(lambda r:r.url.endswith("/north-compound/apply"),timeout=45000) as commit:
                press(save)
            live=checked(commit.value).json()
            assert live["revision"]==4
            expect(el("#revision")).to_have_attribute("data-revision","4",timeout=30000)
            expect(el("#north-chat-status")).to_contain_text("Saved both changes as revision 4.")
            expect(el("#north-compound-actions")).not_to_be_visible()
            el("#north-chat").screenshot(path=out/f"north-compound-saved-{width}.png")
            assert live["operation"]["type"]=="courtyard_north_compound_width_center"
            assert [r["revision"] for r in get(at+"/history").json()["revisions"]]==[4,3,2,1]
            assert live["project_features"]["north_divider_moves_remaining"]==7
            assert live["project_features"]["north_walk_door_moves_remaining"]==0
            new=live["model"]
            assert new["court"]==old_model["court"]
            room=next(r for r in new["rooms"] if r["id"]=="room_north_west")
            assert room["rect_mm"][2]-room["rect_mm"][0]==8050
            door=next(p for p in new["portals"] if p["id"]=="portal_north_west")
            assert door["station_mm"]==[3750,4680]
            assert get(at+"/export/step?revision=3").body()==old_step
            assert get(at+"/drawings/C101?revision=1").body()==old_plan
            after=files(store/pid)
            assert all(after[k]==v for k,v in before.items() if k.startswith("revision-"))
            assert len([q for q in paths if q.endswith("/north-compound/apply")])==1
            assert len([q for q in paths if q.endswith("/north-compound/prepare")])==1
            assert not any(q.endswith("/five-room-door/apply") or q.endswith("/five-room-divider/apply") for q in paths)
            page.goto(origin+"/?project="+pid)
            expect(el("#revision")).to_have_attribute("data-revision","4")
            expect(el("#north-compound-actions")).not_to_be_visible()
            assert not errors,errors
            ctx.close()
            print(f"{width}px trusted {'touch' if width==390 else 'desktop'}: read-only first, explicit review and single Save, one R4 with both changes, untouched archived assets and exact quota counts",flush=True)
        browser.close()
    finally:
        server.terminate();server.wait(timeout=15)
