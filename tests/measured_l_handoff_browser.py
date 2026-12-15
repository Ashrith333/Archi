"""Real dual-browser local check for measured L intake without auto-transfer."""
import argparse
import base64
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "archi"))
import app
import measured_l_v2_app as lv
from test_measured_l_dxf_selection import MARKER, source
from test_measured_l_v2_experimental import PART


def snapshot(root):
    return {
        str(p.relative_to(root)): (
            hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "directory",
            p.stat().st_mtime_ns,
        )
        for p in root.rglob("*")
    }


received=[]
sent=[]
class Observer:
    def body(self,limit):
        payload=super().body(limit)
        received.append((self.path,payload))
        return payload
    def json(self,doc,status=200):
        if self.command=="POST":sent.append(doc)
        return super().json(doc,status)
class MainObserver(Observer,app.Handler):pass
class ArchiveObserver(Observer,lv.V2Handler):pass
def run(browser, width, main, archive, root, server, proof, file, variant):
    raw = file.read_bytes()
    changed = variant.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    alternate = hashlib.sha256(changed).hexdigest()
    assert digest != alternate
    label = fingerprint_label(digest)
    received.clear()
    sent.clear()
    touch=width==390
    ctx=browser.new_context(viewport={'width':width,'height':844 if touch else 920},has_touch=touch,is_mobile=touch)
    browserlog=[];errors=[]
    ctx.tracing.start(screenshots=True,snapshots=True,sources=False)
    def track(req):
        browserlog.append((req.method,req.url))
    ctx.on('request',track)
    def visit(origin,path):
        p=ctx.new_page()
        p.set_default_timeout(45000)
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.on('websocket',lambda w:errors.append(w.url))
        p.on('request',lambda req:errors.append('cross-origin '+req.url) if not req.url.startswith(origin+'/') else None)
        p.goto(origin+path,wait_until='networkidle')
        return p
    def act(p,selector):
        control=p.locator(selector)
        if touch:control.tap()
        else:control.click()
    def check(p,selector,kind):
        loc=p.locator(selector)
        expect(loc).to_be_visible()
        loc.scroll_into_view_if_needed()
        expect(loc).to_be_in_viewport()
        p.screenshot(path=proof/f"{width}-{kind}.png")
        layout=p.evaluate("() => [innerWidth,document.documentElement.scrollWidth,navigator.maxTouchPoints]")
        print(kind,layout,loc.inner_text())
        assert layout[0]==width and layout[1]<=width and bool(layout[2])==touch
    def posts():return [u for method,u in browserlog if method=='POST']
    before=snapshot(root)
    tickets=(set(server.l_reviews),set(server.l_edit_reviews))
    try:
        a=visit(main,'/')
        a.locator('#pdf-file').set_input_files(file)
        expect(a.locator('#protect-import')).not_to_be_checked()
        expect(a.locator('#inspect-dxf-button')).to_be_visible()
        assert not posts()
        with a.expect_response(main+'/api/dxf-inspection') as result:act(a,'#inspect-dxf-button')
        r=result.value
        assert r.status==200 and len(sent)==1 and sent[0]['committed']==False and sent[0]['whole_mm_rectangles']==[]
        assert received==[('/api/dxf-inspection',raw)]
        expect(a.locator('#measured-l-fingerprint')).to_have_text(label)
        assert len(ctx.pages)==1
        act(a,'#measured-l-instructions summary')
        ctx.grant_permissions(['clipboard-read','clipboard-write'],origin=main)
        act(a,'#measured-l-copy')
        expect(a.locator('#measured-l-copy-status')).to_have_text('Fingerprint copied. No file was sent.')
        copied=a.evaluate('navigator.clipboard.readText()')
        assert copied==digest
        check(a,'#measured-l-hint','main')
        expect(a.locator('#dxf-shell-controls')).to_be_hidden()
        expect(a.locator('#revision')).to_have_text('NO REVISION')
        assert all(url.startswith(main+'/') for _,url in browserlog)
        assert snapshot(root)==before
        b=visit(archive,'/measured-l-v2/workspace')
        act(b,'#source-picker summary')
        assert b.locator('#dxf-file').evaluate('e=>e.files.length')==0
        expect(b.locator('#dxf-form')).to_be_hidden()
        act(b,'#dxf-match-main')
        b.locator('#dxf-expected').fill(copied)
        b.locator('#dxf-file').set_input_files(file)
        assert posts()==[main+'/api/dxf-inspection']
        with b.expect_response(archive+'/measured-l-v2/inspect-dxf') as result:act(b,'#dxf-inspect')
        r=result.value
        assert r.status==200 and len(sent)==2 and sent[1]['source_sha256']==digest and len(sent[1]['contours'])==2
        assert len(received)==2 and base64.b64decode(json.loads(received[1][1])['dxf_base64'])==raw
        print('Verified both actual localhost POST bodies byte-for-byte against synthetic source')
        expect(b.locator('#dxf-status')).to_contain_text(label)
        expect(b.locator('#dxf-status')).to_contain_text('Original file matched')
        expect(b.locator('#dxf-form')).to_be_visible()
        b.locator('#dxf-expected').fill('0'*64)
        expect(b.locator('#dxf-form')).to_be_hidden()
        b.locator('#dxf-expected').fill(copied)
        expect(b.locator('#dxf-form')).to_be_hidden()
        with b.expect_response(archive+'/measured-l-v2/inspect-dxf'):
            act(b,'#dxf-inspect')
        expect(b.locator('#dxf-form')).to_be_visible()
        for id in ['dxf-inner','dxf-outer','dxf-height','dxf-slab']:
            expect(b.locator('#'+id)).to_have_value('')
        check(b,'#dxf-status','archive')
        a.locator('#pdf-file').set_input_files([])
        expect(a.locator('#measured-l-hint')).to_be_hidden()
        expect(a.locator('#measured-l-fingerprint')).to_have_text('')
        expect(b.locator('#dxf-status')).to_contain_text(label)
        b.locator('#dxf-file').set_input_files([])
        expect(b.locator('#dxf-status')).to_have_text('')
        b.locator('#dxf-file').set_input_files(variant)
        assert posts() == [main + '/api/dxf-inspection'] + [archive + '/measured-l-v2/inspect-dxf'] * 2
        with b.expect_response(archive + '/measured-l-v2/inspect-dxf') as result:
            act(b, '#dxf-inspect')
        assert result.value.status == 200
        assert sent[-1]['source_sha256'] == alternate
        assert sent[-1]['contours'] == sent[1]['contours']
        assert base64.b64decode(json.loads(received[-1][1])['dxf_base64']) == changed
        expect(b.locator('#dxf-status')).to_contain_text('Original file fingerprint does not match')
        expect(b.locator('#dxf-form')).to_be_hidden()
        assert alternate not in b.url and digest not in b.url
        assert posts() == [main + '/api/dxf-inspection'] + [archive + '/measured-l-v2/inspect-dxf'] * 3
        assert len(ctx.pages)==2 and not errors,errors
        assert snapshot(root)==before
        assert (set(server.l_reviews),set(server.l_edit_reviews))==tickets
        print('PASS',width,'Matched original then refused same-geometry byte change; no implicit request, writes or tickets')
        b.locator('#dxf-file').set_input_files(file)
        with b.expect_response(archive+'/measured-l-v2/inspect-dxf'):
            act(b,'#dxf-inspect')
        expect(b.locator('#dxf-form')).to_be_visible()
        b.locator('#dxf-outer').select_option('1')
        b.locator('#dxf-inner').select_option('2')
        b.locator('#dxf-height').fill('2810')
        b.locator('#dxf-slab').fill('150')
        with b.expect_response(archive+'/measured-l-v2/review-dxf') as review:
            act(b,'#dxf-review')
        assert review.value.status==200 and snapshot(root)==before
        expect(b.locator('#shell-confirm')).to_be_visible()
        with b.expect_response(archive+'/measured-l-v2/create') as made:
            act(b,'#shell-create')
        model=sent[-1]  # The create response immediately navigates this page.
        assert made.value.status==201 and model['exterior_locked'] and model['revision']==1
        expect(b.locator('#state')).to_contain_text('Revision 1')
        original={k:model[k] for k in ('measurements','exterior_locked','dxf_source')}
        url=b.url
        assert digest not in url
        def pinned(p, selector):
            route=p.locator(selector).get_attribute('href')
            response=ctx.request.get(archive+route)
            assert response.status==200
            return route,hashlib.sha256(response.body()).hexdigest()
        old=tuple(pinned(b,select) for select in ('#step','#dxf'))
        for key,val in PART.items():
            if key=='axis':b.locator('#axis').select_option(val)
            else:b.locator('#'+key).fill(str(val))
        with b.expect_response(lambda res:res.url.startswith(archive+'/measured-l-v2/p/') and res.url.endswith('/interior/propose')) as proposal:
            act(b,'#partition-review')
        assert proposal.value.status==200
        expect(b.locator('#plan-panel')).to_have_attribute('data-partition','preview')
        with b.expect_response(lambda res:res.url.startswith(archive+'/measured-l-v2/p/') and res.url.endswith('/interior/apply')) as saved:
            act(b,'#partition-save')
        updated=saved.value.json()
        assert saved.value.status==201 and updated['revision']==2 and updated['id']==model['id']
        assert {k:updated[k] for k in original}==original
        b.close()
        again=visit(archive,url.removeprefix(archive))
        expect(again.locator('#state')).to_contain_text('Revision 2 · Exterior locked')
        expect(again.locator('#plan-panel')).to_have_attribute('data-partition','saved')
        check(again,'#plan-panel','r2')
        for route,sha in old:
            got=ctx.request.get(archive+route)
            assert got.status==200 and hashlib.sha256(got.body()).hexdigest()==sha
        assert snapshot(root/'main')=={}
        assert all(digest not in req_url for _,req_url in browserlog)
        for route,payload in received:
            if route.endswith(('/inspect-dxf','/review-dxf','/create')):
                assert digest.encode() not in payload and alternate.encode() not in payload
        print('PASS',width,'Signed R1, protected R2 Preview/Save, reopened, old STEP+DXF byte-identical')
    except Exception:
        for i,p in enumerate(ctx.pages):
            print('FAIL',width,i,p.locator('body').inner_text()[:1800],errors)
            p.screenshot(path=proof/f"{width}-failure{i}.png")
        raise
    finally:
        (proof/f'{width}-requests.json').write_text(json.dumps({'errors':errors,'requests':browserlog},indent=2))
        ctx.tracing.stop(path=proof/f'{width}-trace.zip')
        ctx.close()

def fingerprint_label(digest):
    return "File SHA-256: " + " ".join(digest[i:i+8] for i in range(0, len(digest), 8))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", required=True, type=Path, help="Path to installed Chromium")
    parser.add_argument("--out", required=True, type=Path, help="A new directory for synthetic receipts")
    args = parser.parse_args()
    chromium = args.chromium.resolve(strict=True)
    proof = args.out.resolve()
    if proof.is_relative_to(ROOT):
        parser.error("Keep local test output outside the repository.")
    proof.mkdir(parents=True, exist_ok=False)
    file = proof / "synthetic.dxf"
    variant = proof / "synthetic-same-geometry.dxf"
    raw = source()
    file.write_bytes(raw)
    variant.write_bytes(raw.replace(MARKER, b"Same visible drawings, intentionally distinct bytes"))
    expect.set_options(timeout=45000)
    with ExitStack() as stack:
        root=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        data=root/'main';data.mkdir(mode=0o700)
        leased=stack.enter_context(lv.writable_store(root/'archive',experimental=True,shared=True))
        archive=lv.Archive(leased)
        stack.callback(archive.close)
        main=stack.enter_context(app.Server(('127.0.0.1',0),MainObserver))
        main.data=data
        archive_server=stack.enter_context(lv.Server(('127.0.0.1',0),ArchiveObserver))
        archive_server.l_archive=archive
        archive_server.l_signing_key=secrets.token_bytes(32)
        archive_server.l_reviews={};archive_server.l_edit_reviews={};archive_server.l_u_reviews={};archive_server.l_u_partition_reviews={}
        archive_server.l_lock=threading.Lock()
        for server in [main,archive_server]:
            t=threading.Thread(target=server.serve_forever,daemon=True)
            t.start()
            stack.callback(t.join)
            stack.callback(server.shutdown)
        p=stack.enter_context(sync_playwright())
        browser=p.chromium.launch(executable_path=str(chromium),headless=True,args=['--disable-dev-shm-usage'])
        stack.callback(browser.close)
        for width in (1440,390):
            run(browser,width,f'http://127.0.0.1:{main.server_port}',f'http://127.0.0.1:{archive_server.server_port}',root,archive_server,proof,file,variant)


if __name__ == "__main__":
    main()
