"""Selected divider workflow using real desktop and touch Chromium."""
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
            pick=el("#north-chat-wall"); chat=el("#north-chat-input")
            preview=el("#north-chat-preview"); result=el("#north-chat-review")
            save=result.locator("#five-room-divider-save")
            def press(loc):
                if width==390:
                    loc.tap(timeout=22000)
                else:
                    loc.click(timeout=22000)
            def enter(s):
                chat.fill(s);press(preview)
            # A wall reference only works after an explicit current selection.
            enter("Move this wall 50 mm west")
            expect(el("#north-chat-status")).to_contain_text("Select the North divider")
            assert not any(x.endswith("/north-edit-chat/propose") for x in paths)
            press(pick)
            expect(pick).to_have_attribute("aria-pressed","true")
            expect(el("#north-chat-wall-selection")).to_contain_text("Music Room / Guest Room · R3")
            for bad in ("Move this wall 50 mm south","Move this wall 50 mm west and move a door"):
                enter(bad)
                expect(el("#north-chat-status")).to_contain_text("Use one exact east/west offset")
                expect(save).to_have_count(0)
            assert not any(x.endswith("/north-edit-chat/propose") for x in paths)
            assert files(store/pid)==before
            def preview_move():
                with page.expect_response(lambda r:r.url.endswith("/north-edit-chat/propose"),timeout=30000) as observed:
                    enter("Move this wall 50 mm west")
                packet=checked(observed.value).json()
                assert observed.value.request.post_data_json["instruction"]=='Shift the divider between "Music Room" and "Guest Room" by 50 mm west.'
                assert packet["kind"]=="north_chat_preview" and packet["edit_kind"]=="divider"
                proposed=packet["result"]
                assert proposed["operation"]=={"type":"courtyard_north_divider_move","base_revision":3,"delta_mm":-50}
                assert proposed["changed_layers"]==[wall]
                assert {r["id"] for r in proposed["rooms"]}=={"room_north_west","room_north_east"}
                expect(result).to_contain_text("Selected interior divider: Music Room / Guest Room · R3")
                expect(result).to_contain_text("Both doors, the exterior and the open court stay fixed.")
                expect(save).to_be_visible()
                assert files(store/pid)==before
                return proposed
            preview_move()
            press(pick)
            expect(pick).to_have_attribute("aria-pressed","false")
            expect(save).to_have_count(0)
            assert files(store/pid)==before
            press(pick)
            review=preview_move()
            result.screenshot(path=str(out/f"selected-wall-preview-{width}.png"),animations="disabled")
            with page.expect_response(lambda r:r.url.endswith("/five-room-divider/apply"),timeout=30000) as applied:
                press(save)
            final=checked(applied.value).json()
            assert final["id"]==pid and final["revision"]==4 and final["policy"]["exterior_locked"] is True
            expect(el("#revision")).to_have_attribute("data-revision","4",timeout=22000)
            new=final["model"]
            oldwalls={w["id"]:w["rect_mm"] for w in old_model["walls"]}
            newwalls={w["id"]:w["rect_mm"] for w in new["walls"]}
            assert {k for k in oldwalls if oldwalls[k]!=newwalls[k]}=={wall}
            assert [q-p for p,q in zip(oldwalls[wall],newwalls[wall])]==[-50,0,-50,0]
            assert new["portals"]==old_model["portals"] and new["court"]==old_model["court"]
            assert [(r["id"],r["area_mm2"]) for r in new["rooms"][-2:]]==[(r["id"],r["area_mm2"]) for r in review["rooms"]]
            after=files(store/pid)
            assert checked(api.get(at)).json()["revision"]==4
            refused=api.post(at+"/five-room-divider/apply",data={"operation":review["operation"],"review_token":review["review_token"]})
            assert refused.status in (409,422),refused.text()
            assert after==files(store/pid)
            assert get(at+"/export/step?revision=3").body()==old_step
            assert get(at+"/drawings/C101?revision=1").body()==old_plan
            assert all(after[name]==digest for name,digest in before.items() if name.startswith("revision-"))
            page.reload()
            expect(el("#revision")).to_have_attribute("data-revision","4",timeout=22000)
            expect(pick).to_have_attribute("aria-pressed","false")
            press(el("#open-history"))
            press(el('[data-open-revision="3"]'))
            expect(el("#revision")).to_have_attribute("data-revision","3")
            expect(el("#north-chat")).to_be_hidden()
            assert not errors,errors
            print(f"PASS {width}: {'trusted touch' if width==390 else 'desktop'} R3→R4, signed North divider -50 mm, exact room areas, unchanged portals/court/exterior/history, no stale save",flush=True)
            ctx.close()
        browser.close()
    finally:
        server.terminate()
        server.wait(timeout=15)
        server.stdout.close()
