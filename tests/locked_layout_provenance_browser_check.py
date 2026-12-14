"""Explicit integration gate; only temporary loopback stores created by this test."""
import hashlib,json,os,shutil,subprocess,sys,tempfile
from contextlib import contextmanager
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

ROOT=Path(os.environ["ARCHI_ROOT"]).resolve()
sys.path[:0]=[str(ROOT/"archi"),str(ROOT/"tests")]
from test_locked_corridor_preview import BAYS,BRIEF
from test_locked_layout_preview import ARGS
TIME=150000
OUT=Path(sys.argv[1]).resolve()
OUT.mkdir(parents=True,exist_ok=True)

@contextmanager
def app(pw,folder):
    args=[sys.executable,str(ROOT/"archi/app.py"),"--port","0","--data",str(folder),
          "--enable-locked-layout-preview","--enable-locked-corridor-preview"]
    with (OUT/"local-server.log").open("a") as log:
        proc=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=log,text=True,cwd=ROOT)
        try:
            line=proc.stdout.readline().strip()
            assert "http://127.0.0.1:" in line,line
            origin=line.split()[-1]
            api=pw.request.new_context(base_url=origin,timeout=TIME)
            try:yield origin,api
            finally:api.dispose()
        finally:
            proc.terminate()
            try:proc.wait(timeout=15)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
            proc.stdout.close()

def digest(folder):
    # Detect equivalent-byte rewrites as well as additions, deletions and content changes.
    return {str(p.relative_to(folder)):(p.stat().st_ino,p.stat().st_mtime_ns,
            hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None) for p in folder.rglob("*")}

def checked(r,code):
    assert r.status==code,(r.status,r.text()[:256])
    return r.json()

def browser_gate(pw,store,pid,foreign_step):
    with app(pw,store) as (origin,api):
        path="/api/projects/"+pid
        before=digest(store)
        meta=checked(api.get(path),200)
        caps=meta["project_features"]
        two=caps["locked_layout_preview"]["fingerprint"]
        three=caps["locked_corridor_preview"]["fingerprint"]
        assert two!=three
        payloads=[dict(ARGS,revision=2,fingerprint=two,entry="D01",first_depth=4000,second_depth=3650),
                  dict(revision=2,fingerprint=three,entry="D01",bays=BAYS)]
        selectors=[("#locked-layout","#layout-run","#layout-options","#layout-status",path+"/locked-layout-preview"),
                   ("#corridor-preview","#corridor-run","#corridor-plan","#corridor-status",path+"/locked-corridor-preview")]
        for row,body,other in zip(selectors,payloads,(three,two)):
            reply=checked(api.post(row[-1],data=dict(body,fingerprint=other)),422)
            assert "error" in reply and not ({"outlines","options","native_verified"} & reply.keys())
        assert digest(store)==before
        print("PASS: both foreign capability fingerprints rejected (422); storage unchanged",flush=True)
        browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],args=["--enable-unsafe-swiftshader"])
        page=browser.new_page(viewport={"width":1440,"height":900})
        page.set_default_timeout(TIME);expect.set_options(timeout=TIME)
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        el=page.locator
        try:
            page.goto(origin+"/?project="+pid)
            expect(el("#revision")).to_have_attribute("data-revision","2")
            for panel,*_ in selectors:
                expect(el(panel+" > summary")).to_be_visible()
                el(panel+" > summary").click()
                expect(el(panel+"[open]")).to_be_visible()
            for key in ARGS:
                el(f'#locked-layout-form [name="{key}"]').fill(str(payloads[0][key]))
            for i,bay in enumerate(BAYS,1):
                for k in ("label","run","station"):
                    el(f'#corridor-form [name="{k}{i}"]').fill(str(bay["id" if k=="label" else k]))
            def submit(slot,ok):
                panel,button,target,status,route=selectors[slot]
                if el(panel).get_attribute("open") is None:el(panel+" > summary").click()
                with page.expect_response(origin+route) as event:el(button).click()
                reply=checked(event.value,200 if ok else 422)
                if ok:
                    assert reply["committed"] is False and reply["native_verified"] is True
                    assert reply["revision"]==2 and reply["fingerprint"]==(two,three)[slot]
                    expect(el(target+" svg")).to_have_count(1 if slot else 2)
                else:
                    assert "error" in reply and not ({"outlines","options","native_verified"} & reply.keys())
                    expect(el(status)).to_have_text(reply["error"])
                    expect(el(target+" svg")).to_have_count(0)
            for slot in (0,1):submit(slot,True)
            assert digest(store)==before
            print("PASS: both current controls visible and both legitimate requests passed",flush=True)
            data=store/pid
            prior=data/"revision-1"/"revision.json"
            active=data/"revision-2"/"model.step"
            backup={p:p.read_bytes() for p in (prior,active)}
            altered=json.loads(backup[prior])
            old=altered["source"]["sha256"]
            altered["source"]["sha256"]=("e" if old[0]!="e" else "d")+old[1:]
            assert foreign_step and foreign_step!=backup[active]
            for reason,file,replacement in [
                    ("R1 source hash drift",prior,json.dumps(altered).encode()),
                    ("R2 valid but foreign STEP",active,foreign_step),
                    ("R2 empty STEP",active,b"")]:
                # Only the ephemeral cloned store is modified. Snapshot AFTER injected fault.
                file.write_bytes(replacement)
                try:
                    injected=digest(store)
                    for slot in (0,1):submit(slot,False)
                    assert digest(store)==injected
                    print("PASS:",reason,"both 422, no stale SVG or file changes",flush=True)
                finally:file.write_bytes(backup[file])
            assert not errors,errors
            assert {k:v[2] for k,v in digest(store).items()}=={k:v[2] for k,v in before.items()}
        except Exception:
            page.screenshot(path=OUT/"diagnostic.png",timeout=10000)
            raise
        finally:browser.close()

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as temp,sync_playwright() as pw:
        clean=Path(temp)/"clean";clean.mkdir(mode=0o700)
        copy=Path(temp)/"fault-injection"
        with app(pw,clean) as (_,api):
            def create(text):
                return checked(api.post("/api/projects/from-brief",data={"brief":text}),201)["id"]
            pid=create(BRIEF)
            checked(api.post("/api/projects/"+pid+"/rules",data=dict(revision=1,exterior_locked=True)),201)
            other=create(BRIEF.replace("6.35 m","6.45 m"))
            foreign=(clean/other/"revision-1"/"model.step").read_bytes()
        original=digest(clean)
        shutil.copytree(clean,copy)
        browser_gate(pw,copy,pid,foreign)
        assert digest(clean)==original
        print("PASS: pristine synthetic fixture remained untouched")
