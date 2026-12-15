"""Trusted desktop and touch selected IFC-origin doorway midpoint review."""
import argparse
from hashlib import sha256
from pathlib import Path
from select import select
import subprocess
import sys
import tempfile

from playwright.sync_api import expect,sync_playwright
from test_ifc_partition_import import make_partition_source
from test_ifc_partition_pair_import import METER_P79

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("--chromium",type=Path,required=True)
p.add_argument("--output",type=Path,required=True)
opt=p.parse_args();out=opt.output.resolve();out.mkdir(parents=True,exist_ok=True)
app=Path(__file__).resolve().parents[1]/"archi"/"app.py"

def checked(rs):
    assert rs.ok,(rs.status,rs.text()[:600])
    return rs

def files(root):
    return {str(p.relative_to(root)):sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}

original=make_partition_source(extra_parts=(METER_P79,))
with tempfile.TemporaryDirectory() as td,sync_playwright() as pw:
    store=Path(td)/"projects"
    proc=subprocess.Popen([sys.executable,"-B",str(app),"--port","0","--data",str(store)],
                          stdout=subprocess.PIPE,text=True)
    try:
        assert select([proc.stdout],[],[],120)[0]
        origin=proc.stdout.readline().strip().split()[-1]
        assert origin.startswith("http://127.0.0.1:")
        browser=pw.chromium.launch(executable_path=str(opt.chromium.resolve()),args=["--no-sandbox"])
        for width in (1440,390):
            touch=width==390
            def context():
                return browser.new_context(viewport={"width":width,"height":844 if touch else 950},
                                               is_mobile=touch,has_touch=touch)
            ctx=context();page=ctx.new_page()
            if touch:page.add_init_script("window.taps=0;window.addEventListener('pointerdown',e=>{if(e.isTrusted&&e.pointerType==='touch')window.taps++},true);")
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            el=page.locator
            def hit(s):
                if touch:el(s).tap(timeout=30000)
                else:el(s).click(timeout=30000)
            page.goto(origin)
            if not el("#source-section").is_visible():hit("#new-model")
            if not el("#upload-form").is_visible():hit("#mode-upload")
            el("#pdf-file").set_input_files({"name":"synthetic-imported-pair.ifc","mimeType":"application/octet-stream","buffer":original})
            with page.expect_response(lambda r:r.url==origin+"/api/projects" and r.request.method=="POST",timeout=45000) as captured:
                hit("#upload-button")
            first=checked(captured.value).json()
            pid=first["id"];route=origin+"/api/projects/"+pid
            assert first["revision"]==1 and first["source"]["kind"]=="ifc" and first["policy"]["exterior_locked"] is True
            origin_step=checked(ctx.request.get(route+"/export/step?revision=1")).body()
            origin_ifc=checked(ctx.request.get(route+"/export/ifc?revision=1")).body().split(b"DATA;\n",1)[1]
            frozen=files(store/pid)
            for n,mark,host,axis,before,after in ((1,"D47","P47","east–west (X)","2,300","2,475"),
                                                      (2,"D79","P79","north–south (Y)","3,480","3,515")):
                expect(el("#revision")).to_have_attribute("data-revision",str(n),timeout=25000)
                if not el("#opening-picker-target").is_visible():hit("#opening-picker summary")
                assert el('#opening-picker-target option[value="D03"]').is_disabled()
                el("#opening-picker-target").select_option(mark)
                expect(el("#selected-chat-door-label")).to_contain_text(mark)
                expect(el("#selected-chat-door-label")).to_contain_text("R"+str(n))
                old=files(store/pid)
                el("#instruction").fill("Center this door")
                with page.expect_response(route+"/chat/propose",timeout=35000) as proposed:
                    hit("#plan-edit")
                review=checked(proposed.value).json()
                assert review["kind"]=="ifc_partition_center_review" and review["operation"]["opening"]==mark and review["operation"]["partition_id"]==host
                expect(el("#instruction-preview")).to_contain_text(mark+" on "+host)
                expect(el("#instruction-preview")).to_contain_text(axis)
                expect(el("#instruction-preview")).to_contain_text(before+" mm → "+after+" mm")
                expect(el("#chat-save")).to_have_text("Save centered doorway")
                assert files(store/pid)==old
                el("#instruction-preview").screenshot(path=out/f"ifc-center-{host}-{width}.png")
                with page.expect_response(route+"/chat/apply",timeout=35000) as accepted:
                    hit("#chat-save")
                saved=checked(accepted.value).json()
                if touch:assert page.evaluate("window.taps")>0
                assert saved["revision"]==n+1
                expect(el("#revision")).to_have_attribute("data-revision",str(n+1))
                expect(el("#selected-chat-door")).to_be_hidden()
                page.goto(route.replace("/api/projects/","/?project="))
                expect(el("#revision")).to_have_attribute("data-revision",str(n+1))
            assert not errors,errors
            assert checked(ctx.request.get(route+"/export/step?revision=1")).body()==origin_step
            assert checked(ctx.request.get(route+"/export/ifc?revision=1")).body().split(b"DATA;\n",1)[1]==origin_ifc
            end=files(store/pid);assert all(end[k]==v for k,v in frozen.items() if k.startswith("revision-"))
            ctx.close()
            ctx=context();last=ctx.new_page();last.goto(route.replace("/api/projects/","/?project="))
            expect(last.locator("#revision")).to_have_attribute("data-revision","3")
            reopened=checked(ctx.request.get(route)).json()
            assert {r["doorway"]["id"]:r["doorway"]["center"] for r in reopened["model"]["partitions"]}=={"D47":2475,"D79":3515}
            ctx.close()
            print(f"{width}px trusted {'touch' if touch else 'desktop'}: selected exact IFC X/Y hosts, Preview then Save each, reopened R3, same R1 STEP/IFC and archived manifest bytes",flush=True)
        browser.close()
    finally:
        proc.terminate();proc.wait(timeout=15)
