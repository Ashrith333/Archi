"""Actual browser element-list selection against private synthetic loopback projects."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
from select import select
import subprocess
import sys
from playwright.sync_api import expect,sync_playwright
from v4_midpoint_http import drawing,DOORS,MOVE,PAIR,CENTER

ROOT=Path(__file__).resolve().parents[1]
TEXT="Move this door 50 mm west"
EXPECTED="Move doorway D65 50 mm west"


def run(out,width):
    out.mkdir(mode=0o700)
    store=out/"synthetic"
    store.mkdir(mode=0o700)
    proc=subprocess.Popen([sys.executable,"-B",str(ROOT/"archi/app.py"),"--port","0","--data",str(store)],
                          cwd=ROOT,env=dict(os.environ,STUDIO_ASTRA_VERIFY="0"),stdout=subprocess.PIPE,text=True)
    try:
        assert select([proc.stdout],[],[],120)[0]
        origin=proc.stdout.readline().strip().split()[-1]
        assert origin.startswith("http://127.0.0.1:")
        expect.set_options(timeout=25000)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],args=["--no-sandbox"])
            touch=width==390
            ctx=browser.new_context(viewport={"width":width,"height":844 if touch else 950},is_mobile=touch,has_touch=touch)
            page=ctx.new_page();page.set_default_timeout(25000)
            if touch:page.add_init_script("""window.taps=0;window.addEventListener('pointerdown',
               e=>{if(e.isTrusted&&e.pointerType==='touch')window.taps++},true);""")
            posts=[];errors=[]
            page.on("request",lambda r:posts.append((r.url,r.post_data_json)) if r.method=="POST" else None)
            page.on("pageerror",lambda e:errors.append(str(e)))
            el=page.locator
            def hit(k):
                if touch:el(k).tap()
                else:el(k).click()
            def upload():
                if not el("#source-section").is_visible():hit("#new-model")
                if not el("#upload-form").is_visible():hit("#mode-upload")
                el("#pdf-file").set_input_files({"name":"synthetic-locked-v4.dxf","mimeType":"application/dxf","buffer":drawing()})
                if not el("#protect-import").is_checked():el("#protect-import").check()
                with page.expect_response(lambda r:r.url==origin+"/api/projects" and r.request.method=="POST") as ev:hit("#upload-button")
                assert ev.value.status==201
                expect(el("#revision")).to_have_attribute("data-revision","1")
                return ev.value.json()["id"]
            def draft(text):
                el("#instruction").fill(text)
            def preview(route,n):
                with page.expect_response(route+"/chat/propose") as ev:hit("#plan-edit")
                assert ev.value.status==200 and ev.value.json()["revision"]==n
                expect(el("#chat-save")).to_be_visible()
                return ev.value.json()
            def commit(route,expected):
                with page.expect_response(route+"/chat/apply") as ev:hit("#chat-save")
                assert ev.value.status==expected
                return ev.value.json()
            def choose(mark,n):
                if not el("#opening-picker-target").is_visible():hit("#opening-picker summary")
                assert el('#opening-picker-target option[value="D41"]').is_disabled()
                el("#opening-picker-target").select_option(mark)
                expect(el("#selected-chat-door")).to_be_visible()
                expect(el("#selected-chat-door-label")).to_contain_text(mark)
                expect(el("#selected-chat-door-label")).to_contain_text("R"+str(n))
            def refuse(text,message):
                length=len(posts);draft(text);hit("#plan-edit")
                expect(el("#chat-status")).to_contain_text(message)
                expect(el("#instruction-preview")).to_be_hidden()
                assert len(posts)==length
            def snapshot(folder):
                return {p.relative_to(folder):(hashlib.sha256(p.read_bytes()).digest(),p.stat().st_mtime_ns)
                        for p in folder.rglob("*") if p.is_file()}
            page.goto(origin)
            pid=upload(); route=origin+"/api/projects/"+pid
            refuse(TEXT,"Choose an available interior doorway")
            for n,text in enumerate((*DOORS,MOVE,PAIR,CENTER),1):
                draft(text);preview(route,n)
                assert commit(route,201)["revision"]==n+1
                expect(el("#revision")).to_have_attribute("data-revision",str(n+1))
            r7=ctx.request.get(route).json()
            assert r7["revision"]==7 and r7["policy"]=={"exterior_locked":True}
            choose("D65",7)
            refuse("Move this door 50 mm north","along its partition")
            refuse(TEXT+" and unlock","one distance and compass direction")
            draft(TEXT)
            first=preview(route,7)
            assert posts[-1][1]=={"instruction":EXPECTED,"revision":7}
            assert first["operation"]["steps"][0]["opening"]=="D65"
            choose("D66",7)
            expect(el("#instruction-preview")).to_be_hidden()
            choose("D65",7)
            first=preview(route,7)
            before=len(posts)
            assert page.evaluate("innerWidth")==width
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            if touch:el("#selected-chat-door").scroll_into_view_if_needed()
            page.screenshot(path=out/"selected-door-preview.png",full_page=not touch)
            # A second local client legitimately advances the head. The first
            # selected review is now stale; the recorded token must not save.
            args={"instruction":"Move D66 75 mm north","revision":7}
            concurrent=ctx.request.post(route+"/chat/propose",data=args,headers={"Origin":origin})
            assert concurrent.status==200
            saved=ctx.request.post(route+"/chat/apply",data=dict(args,proposal_token=concurrent.json()["proposal_token"]),headers={"Origin":origin})
            assert saved.status==201 and saved.json()["revision"]==8
            mid=snapshot(store/pid)
            assert commit(route,409)["revision"]==8
            assert len(posts)==before+1 and snapshot(store/pid)==mid
            page.reload();expect(el("#revision")).to_have_attribute("data-revision","8")
            expect(el("#selected-chat-door")).to_be_hidden()
            choose("D65",8)
            draft(TEXT);preview(route,8)
            newest=commit(route,201)
            expect(el("#revision")).to_have_attribute("data-revision","9")
            model=deepcopy(saved.json()["model"])
            model["partitions"][0]["doorway"]["center"]-=50
            assert newest["model"]==model and newest["policy"]=={"exterior_locked":True}
            expect(el("#selected-chat-door")).to_be_hidden()
            page.reload()
            expect(el("#revision")).to_have_attribute("data-revision","9")
            assert ctx.request.get(route).json()["model"]==model
            assert ctx.request.get(route+"?revision=7").json()["model"]==r7["model"]
            choose("D65",9)
            refuse("Make this door 900 mm wide","one distance")
            refuse("Center this door and unlock","one distance")
            draft("Could you put this door in the middle of its divider?")
            center=preview(route,9)
            assert posts[-1][1]=={"instruction":"Center D65","revision":9}
            assert center["operation"]["type"]=="v4_door_recenter"
            if touch:el("#selected-chat-door").scroll_into_view_if_needed()
            page.screenshot(path=out/"selected-center-preview.png",full_page=not touch)
            step,=center["operation"]["steps"]
            assert (step["opening"],step["partition_id"],step["from_mm"],step["to_mm"])==("D65","P26",3705,4500)
            expected=deepcopy(model)
            expected["partitions"][0]["doorway"]["center"]=4500
            assert commit(route,201)["model"]==expected
            expect(el("#revision")).to_have_attribute("data-revision","10")
            expect(el("#selected-chat-door")).to_be_hidden()
            page.reload()
            expect(el("#revision")).to_have_attribute("data-revision","10")
            assert ctx.request.get(route).json()["model"]==expected
            assert ctx.request.get(route+"?revision=9").json()["model"]==model
            assert ctx.request.get(route).json()["policy"]=={"exterior_locked":True}
            before=snapshot(store/pid)
            choose("D65",10)
            assert upload()!=pid
            expect(el("#selected-chat-door")).to_be_hidden()
            refuse(TEXT,"Choose an available interior doorway")
            assert snapshot(store/pid)==before
            taps=page.evaluate("window.taps??0")
            if touch:assert taps>=3 and page.evaluate("navigator.maxTouchPoints")>0
            assert not errors,errors
            browser.close()
    finally:
        proc.terminate();proc.wait(timeout=60)
    print(json.dumps(dict(width=width,trusted_taps=taps,selected_door="D65",signed_stale_rejected=True,
                          model_reopen=True,project_change_clears_selection=True,protected_exterior=True, selected_center_r10=True)))


if __name__=="__main__":
    if not __debug__:raise SystemExit("Assertions required")
    run(Path(sys.argv[1]).resolve(),int(sys.argv[2]))
