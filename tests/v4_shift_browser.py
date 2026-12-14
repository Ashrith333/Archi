"""Synthetic V4 UI acceptance. Run: python -B tests/v4_shift_browser.py OUTPUT_NEW_DIR [--pair|--center|--repeat]"""
from pathlib import Path
from copy import deepcopy
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import ezdxf

ROOT=Path(__file__).resolve().parents[1]
MOVE="Move partition P26 250 mm north and keep doorway D65 on it."
DOORS=("Move doorway D65 180 mm east","Move doorway D65 75 mm west","Move doorway D66 150 mm north")
TIMEOUT=300000

def drawing():
    # Independently authored centimetre DXF. Do not use a generated project or a user file.
    d=ezdxf.new("R2010");d.units=5
    m=d.modelspace()
    def layer(name):
        if not d.layers.has_entry(name):d.layers.new(name)
        return {"layer":name}
    m.add_lwpolyline([(0,0),(900,0),(900,650),(0,650)],close=True,dxfattribs=layer("ARCHI_OUTLINE"))
    for name,a,b in [
        ("OPENING_D41",(290,0),(390,0)),("OPENING_W21",(900,400),(900,510)),
        ("PARTITION_P26",(20,300),(880,300)),("PARTITION_OPENING_D65",(310,300),(400,300)),
        ("PARTITION_P27",(625,306),(625,630)),("PARTITION_OPENING_D66",(625,420),(625,500))]:
        m.add_line(a,b,dxfattribs=layer("ARCHI_"+name))
    for i,note in enumerate(("ARCHI ENVELOPE V4","FFL=0","WALL_THICKNESS=20","WALL_HEIGHT=310","SLAB_THICKNESS=18",
            "OPENING D41 HOST=SOUTH HEIGHT=210 SILL=0","OPENING W21 HOST=EAST HEIGHT=110 SILL=90",
            "PARTITION P26 THICKNESS=12 HEIGHT=280","SPANNING_PARTITION P26","INTERIOR_DOOR D65 HOST=P26 HEIGHT=210",
            "PARTITION P27 THICKNESS=10 HEIGHT=260","BRANCH_PARTITION P27 HOST=P26","INTERIOR_DOOR D66 HOST=P27 HEIGHT=200")):
        m.add_text(note,dxfattribs={**layer("ARCHI_NOTES"),"insert":(25,25+i*12),"height":3})
    buf=io.StringIO();d.write(buf);return buf.getvalue().encode("ascii")

def exercise(browser,url,out,width,pair=False,center=False,repeat=False):
    from playwright.sync_api import expect
    touch=width==390
    ctx=browser.new_context(viewport={"width":width,"height":844 if touch else 950},is_mobile=touch,has_touch=touch)
    page=ctx.new_page();page.set_default_timeout(TIMEOUT)
    errors=[];posts=[];taps=[];captures=[]
    if touch:
        page.add_init_script("""
          window.tapProof=[];
          document.addEventListener("pointerdown",e=>window.tapProof.push({
            trusted:e.isTrusted,type:e.pointerType,points:navigator.maxTouchPoints,
            target:e.target.closest("button,input")?.id
          }),true);
        """)
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:posts.append(r.url.rsplit("/",1)[-1]) if r.method=="POST" else None)
    el=page.locator
    def hit(selector):
        if touch:
            count,points=page.evaluate("()=>[window.tapProof.length,navigator.maxTouchPoints]")
            assert points>0
            el(selector).tap()
            observed=page.evaluate("n=>window.tapProof.slice(n)",count)
            assert len(observed)==1 and observed[0]==dict(trusted=True,type="touch",points=points,target=selector[1:]),(selector,observed)
            taps.extend(observed)
        else:el(selector).click()
    def snap(stage):
        assert page.evaluate("innerWidth")==width
        assert not touch or page.evaluate("navigator.maxTouchPoints")>0
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        # The full-page override in Chromium headless 151 can clear touch emulation.
        if touch:el("#instruction-preview" if stage.endswith("unsaved") else "#chat-status").scroll_into_view_if_needed()
        page.screenshot(path=out/f"{stage}-{width}.png",full_page=not touch)
        current=page.evaluate("()=>[innerWidth,navigator.maxTouchPoints]")
        captures.append(dict(stage=stage,width=current[0],touchPoints=current[1]))
        assert current[0]==width and (not touch or current[1]>0),captures
    def revision(n):
        expect(el("#revision")).to_have_attribute("data-revision",str(n))
        current=ctx.request.get(at,timeout=TIMEOUT).json()
        assert current["revision"]==n and current["policy"]["exterior_locked"] is True
        return current["model"]
    def plan(instruction,n):
        el("#instruction").fill(instruction)
        with page.expect_response(at+"/chat/propose") as ev:hit("#plan-edit")
        assert ev.value.status==200,ev.value.status
        result=ev.value.json()
        assert result["committed"] is False and result["revision"]==n
        expect(el("#chat-draft-heading")).to_contain_text(f"Not saved · Based on revision {n}")
        expect(el("#chat-save")).to_be_enabled()
        return result
    def save(n):
        with page.expect_response(at+"/chat/apply") as ev:hit("#chat-save")
        assert ev.value.status==201 and ev.value.json()["revision"]==n
        expect(el("#chat-status")).to_contain_text(f"Saved as revision {n}.")
        expect(el("#instruction-preview")).to_be_hidden()
        return revision(n)
    def canvas():
        return hashlib.sha256(el("#geometry").evaluate("c=>c.toDataURL()").encode()).hexdigest()
    try:
        page.goto(url+"/")
        if not el("#upload-form").is_visible():hit("#mode-upload")
        el("#pdf-file").set_input_files({"name":"locked-v4.dxf","mimeType":"application/dxf","buffer":drawing()})
        if not el("#protect-import").is_checked():hit("#protect-import")
        with page.expect_response(url+"/api/projects") as ev:hit("#upload-button")
        assert ev.value.status==201,ev.value.status
        at=url+"/api/projects/"+ev.value.json()["id"]
        first=revision(1)
        for n,phrase in enumerate(DOORS,1):
            assert plan(phrase,n)["operation"]["type"]=="partition_doorway_move"
            saved=save(n+1)
        p={x["id"]:x for x in saved["partitions"]}
        assert (p["P26"]["doorway"]["center"],p["P27"]["doorway"]["center"])==(3655,4750)
        assert saved["openings"]==first["openings"]
        preview=plan(MOVE,4)
        assert preview["operation"]["type"]=="v4_spanning_shift"
        expect(el("#instruction-preview-text")).to_have_text("Move P26 250 mm north with doorway D65.")
        expect(el("#preview-change")).to_contain_text("P27 shortens by 250 mm")
        expect(el("#preview-change")).to_contain_text("D66 stays in place")
        expect(el("#preview-change")).to_contain_text("exterior stays locked and unchanged")
        expect(el("#proposal-badge")).to_be_visible()
        assert set(el("#geometry").get_attribute("data-preview-layers").split(","))=={"partition_p26","partition_p27"}
        snap("unsaved")
        proposed=canvas()
        hit("#preview-toggle");expect(el("#proposal-badge")).to_be_hidden()
        before=canvas();assert before!=proposed
        hit("#preview-toggle");expect(el("#proposal-badge")).to_be_visible()
        assert canvas()==proposed
        hit("#chat-cancel")
        expect(el("#instruction-preview")).to_be_hidden()
        assert revision(4)==saved and posts.count("apply")==3
        assert plan(MOVE,4)["operation"]==preview["operation"]
        assert revision(4)==saved
        expected=deepcopy(saved)
        changed={x["id"]:x for x in expected["partitions"]}
        assert changed["P26"]["centerline"]==3000 and changed["P27"]["start"]==3060
        changed["P26"]["centerline"]=3250;changed["P27"]["start"]=3310
        assert save(5)==expected
        expect(el("#chat-compare-save")).to_have_text("Compare revisions 4 → 5")
        snap("saved")
        page.reload()
        assert revision(5)==expected
        expect(el("#chat-turns")).to_contain_text("P26")
        assert ctx.request.get(at+"?revision=4",timeout=TIMEOUT).json()["model"]==saved
        assert posts==["projects"]+["propose","apply"]*3+["propose","propose","apply"],posts
        assert not errors,errors
        (out/f"receipt-{width}.json").write_text(json.dumps(dict(width=width,trueTouchEmulation=touch,
            posts=posts,taps=taps,captures=captures,previewCanvas=proposed,priorCanvas=before,hostCenter=3250,branchStart=3310,revision=5,errors=errors)))
        if pair:
            instruction="Move D65 10 cm east and D66 150 mm north."
            reverse="Move D66 150 mm north and D65 10 cm east."
            rows=["D65 on P26: 100 mm east · X 3655 → 3755 mm","D66 on P27: 150 mm north · Y 4750 → 4900 mm"]
            def pair_preview(text,ordered):
                result=plan(text,5)
                assert result["operation"]["type"]=="v4_door_pair"
                expect(el("#preview-members li")).to_have_text([f"{i}. {r}" for i,r in enumerate(ordered,1)])
                expect(el("#chat-save")).to_have_text("Save both moves")
                expect(el("#chat-cancel")).to_have_text("Dismiss preview")
                expect(el("#proposal-badge")).to_be_visible()
                assert set(el("#geometry").get_attribute("data-preview-layers").split(","))=={"partition_p26","partition_p27"}
                assert revision(5)==expected and posts.count("apply")==4
            pair_preview(reverse,rows[::-1])
            hit("#chat-cancel")
            expect(el("#instruction-preview")).to_be_hidden()
            expect(el("#chat-status")).to_contain_text("Not saved.")
            assert revision(5)==expected and posts.count("apply")==4
            el("#instruction").fill("Move D65 10 cm east and D66 2 m north.")
            with page.expect_response(at+"/chat/propose") as bad:hit("#plan-edit")
            assert bad.value.status==422 and "proposal_token" not in bad.value.json()
            expect(el("#plan-edit")).to_be_enabled()
            expect(el("#instruction-preview")).to_be_hidden()
            expect(el("#chat-save")).to_be_disabled()
            assert revision(5)==expected and posts.count("apply")==4
            pair_preview(instruction,rows)
            snap("pair-unsaved")
            def inspect_centers(stations):
                # Independently decode the two teal disks, not DOM attributes or mesh color.
                dots=el("#geometry").evaluate("""c=>{
                  const w=c.width,h=c.height,d=c.getContext("2d").getImageData(0,0,w,h).data;
                  const points=[[],[]];
                  for(let i=0;i<d.length;i+=4)if(d[i]===0&&d[i+1]===120&&d[i+2]===109&&d[i+3]===255){
                    const x=(i/4)%w+.5,y=Math.floor(i/4/w)+.5;
                    points[x<w/2?0:1].push([x,y]);
                  }
                  const k=.74*Math.min(w,h)/Math.hypot(9000,6500);
                  return points.map(ps=>{
                    const avg=i=>ps.reduce((a,p)=>a+p[i],0)/ps.length;
                    return [ps.length,4500+(avg(0)-w/2)/k,3250-(avg(1)-h/2)/k];
                  });
                }""")
                for (count,x,y),(a,b) in zip(dots,stations,strict=True):
                    assert count>100 and abs(x-a)<12 and abs(y-b)<12,(dots,stations)
                return dots
            moved_dots=inspect_centers([(3755,3250),(6250,4900)])
            pair_pixels=canvas()
            hit("#preview-toggle");expect(el("#proposal-badge")).to_be_hidden()
            saved_dots=inspect_centers([(3655,3250),(6250,4750)])
            assert canvas()!=pair_pixels
            hit("#preview-toggle");expect(el("#proposal-badge")).to_be_visible()
            assert canvas()==pair_pixels
            final=deepcopy(expected)
            parts={x["id"]:x for x in final["partitions"]}
            parts["P26"]["doorway"]["center"]=3755
            parts["P27"]["doorway"]["center"]=4900
            assert save(6)==final
            expect(el("#chat-compare-save")).to_have_text("Compare revisions 5 → 6")
            snap("pair-saved")
            page.reload()
            assert revision(6)==final and not errors,errors
            assert ctx.request.get(at+"?revision=5",timeout=TIMEOUT).json()["model"]==expected
            assert posts[-4:]==["propose","propose","propose","apply"] and posts.count("apply")==5,posts
            (out/f"pair-receipt-{width}.json").write_text(json.dumps(dict(width=width,trueTouchEmulation=touch,
                posts=posts,taps=taps,captures=captures,previewCanvas=pair_pixels,centers=[3755,4900],
                beforeDots=saved_dots,afterDots=moved_dots,revision=6,invalidStatus=bad.value.status,errors=errors)))
            if center:
                text="Could you centre the door on the longer divider?"
                preview=plan(text,6)
                assert preview["operation"]["type"]=="v4_door_center"
                expect(el("#preview-members li")).to_have_text(["1. D65 on P26: 745 mm east · X 3755 → 4500 mm"])
                expect(el("#chat-save")).to_have_text("Save centered doorway")
                assert revision(6)==final
                snap("center-unsaved")
                def midpoint_dot(expected):
                    actual=el("#geometry").evaluate("""c=>{
                      const w=c.width,h=c.height,d=c.getContext("2d").getImageData(0,0,w,h).data;
                      let count=0,x=0,y=0;
                      for(let i=0;i<d.length;i+=4)if(d[i]===0&&d[i+1]===120&&d[i+2]===109&&d[i+3]===255){
                        count++;x+=(i/4)%w+.5;y+=Math.floor(i/4/w)+.5;
                      }
                      const k=.74*Math.min(w,h)/Math.hypot(9000,6500);
                      return [count,4500+(x/count-w/2)/k,3250-(y/count-h/2)/k];
                    }""")
                    count,x,y=actual
                    assert count>100 and abs(x-expected)<12 and abs(y-3250)<12,actual
                    return actual
                after_dot=midpoint_dot(4500)
                pixels=canvas()
                hit("#preview-toggle")
                before_dot=midpoint_dot(3755)
                assert canvas()!=pixels
                hit("#preview-toggle")
                assert canvas()==pixels
                centered=deepcopy(final)
                centered["partitions"][0]["doorway"]["center"]=4500
                assert save(7)==centered
                expect(el("#chat-compare-save")).to_have_text("Compare revisions 6 → 7")
                snap("center-saved")
                page.reload()
                assert revision(7)==centered and not errors,errors
                assert ctx.request.get(at+"?revision=6",timeout=TIMEOUT).json()["model"]==final
                assert posts[-2:]==["propose","apply"] and posts.count("apply")==6
                (out/f"center-receipt-{width}.json").write_text(json.dumps(dict(width=width,
                    trueTouchEmulation=touch,centers=[4500,4900],revision=7,errors=errors,
                    before_dot=before_dot,after_dot=after_dot)))
                if repeat:
                    hit("#open-context")
                    el("#context-occupants").fill("8")
                    with page.expect_response(lambda r:r.url==at+"/context" and r.request.method=="POST") as ev:
                        hit("#context-save")
                    assert ev.value.status==201 and revision(8)==centered
                    page.reload()
                    expect(el("#chat-context")).to_contain_text("revision 15")
                    account=deepcopy(centered)
                    requests=[("Move D65 10 cm west",0,4400),("Move D66 75 mm north",1,4975)]
                    for i,(line,k,station) in enumerate(requests[::-1] if touch else requests,8):
                        result=plan(line,i)
                        assert result["operation"]["type"]=="v4_door_offset"
                        expect(el("#chat-save")).to_have_text("Save doorway move")
                        assert revision(i)==account
                        snap(f"offset-{i}-unsaved")
                        account["partitions"][k]["doorway"]["center"]=station
                        assert save(i+1)==account
                    assert plan("Center D66",10)["operation"]["type"]=="v4_door_recenter"
                    account["partitions"][1]["doorway"]["center"]=4805
                    assert save(11)==account
                    snap("repeat-saved")
                    page.reload()
                    assert revision(11)==account and not errors,errors
                    assert ctx.request.get(at+"?revision=7",timeout=TIMEOUT).json()["model"]==centered
                    assert posts.count("apply")==9
                    (out/f"repeat-{width}.json").write_text(json.dumps(dict(width=width,touch=touch,
                        revision=11,centers=[4400,4805],posts=posts,taps=taps,errors=errors)))
    except Exception:
        page.screenshot(path=out/f"error-{width}.png",full_page=not touch,timeout=10000)
        raise
    finally:ctx.close()

if __name__=="__main__":
    from playwright.sync_api import expect, sync_playwright
    assert __debug__
    assert sys.argv[2:] in ([],["--pair"],["--center"],["--repeat"])
    out=Path(sys.argv[1]).resolve();out.mkdir()
    with tempfile.TemporaryDirectory() as temp,sync_playwright() as pw:
        store=Path(temp)/"projects";store.mkdir(mode=0o700)
        server=subprocess.Popen([sys.executable,"-B",str(ROOT/"archi/app.py"),"--port","0","--data",str(store)],
                                stdout=subprocess.PIPE,text=True)
        try:
            origin=server.stdout.readline().strip().split()[-1]
            assert origin.startswith("http://127.0.0.1:")
            expect.set_options(timeout=TIMEOUT)
            browser=pw.chromium.launch(executable_path=os.environ.get("ARCHI_CHROMIUM","/usr/bin/chromium"),timeout=TIMEOUT,args=["--no-sandbox"])
            for width in (1440,390):exercise(browser,origin,out,width,pair=bool(sys.argv[2:]),center=bool(set(sys.argv[2:])&{"--center","--repeat"}),repeat="--repeat" in sys.argv[2:])
            browser.close()
        finally:
            server.terminate();server.wait(timeout=60)

