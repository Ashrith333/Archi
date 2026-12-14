"""Usage: python -B chat_recovery_browser.py PATCHED_ROOT CHROMIUM OUTPUT_NEW_DIR. Loopback synthetic, no external calls."""
import ast, json, subprocess, sys, tempfile
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
src, chrome, out = map(lambda p:Path(p).resolve(),sys.argv[1:])
out.mkdir()
assert __debug__ and 'function recoverChatSave(' in (src/'archi/static/ui.js').read_text()
brief=next(ast.literal_eval(n.value) for n in ast.parse((src/'tests/test_project_chat.py').read_text()).body if isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None)=='BRIEF')
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    store=Path(tmp)/'projects';store.mkdir(mode=0o700)
    server=subprocess.Popen([sys.executable,'-B',str(src/'archi/app.py'),'--port','0','--data',str(store)],stdout=subprocess.PIPE,text=True)
    try:
        root=server.stdout.readline().strip().split()[-1]
        assert root.startswith('http://127.0.0.1:')
        api=pw.request.new_context(base_url=root,timeout=300000)
        browser=pw.chromium.launch(executable_path=str(chrome),timeout=300000,args=['--no-sandbox'])
        expect.set_options(timeout=300000)
        for width,fault in [(1440,'mesh'),(390,'lost'),(1440,'before')]:
            born=api.post('/api/projects/from-brief',data={'brief':brief}).json()
            path='/api/projects/'+born['id']
            mobile=width==390
            ctx=browser.new_context(viewport={'width':width,'height':844 if mobile else 900},is_mobile=mobile,has_touch=mobile)
            p=ctx.new_page();p.set_default_timeout(300000)
            errors=[];posts=[];injected=[];heads=[]
            p.on('pageerror',lambda err:errors.append(str(err)))
            def watch(r):
                if r.method=='POST':posts.append(r.url.split('/')[-1])
                if r.method=='GET' and r.url==root+path:heads.append(r.url)
            p.on('request',watch)
            p.goto(root+'/?project='+born['id'])
            el=p.locator
            def hit(sel):
                if mobile:el(sel).tap()
                else:el(sel).click()
            expect(el('#revision')).to_have_attribute('data-revision','1')
            assert p.evaluate('innerWidth')==width and (not mobile or p.evaluate('navigator.maxTouchPoints')>0)
            el('#instruction').fill('Move D31 100 mm east');hit('#plan-edit')
            expect(el('#chat-save')).to_be_enabled()
            def intercept(route):
                if fault=='lost':
                    # Complete the real write exactly once. Drop only its response.
                    response=route.fetch(timeout=300000)
                    assert response.status==201,response.status
                    injected.append(response.json()['revision'])
                else:injected.append(fault)
                route.abort('failed')
            p.route(root+path+('/export/mesh?revision=2' if fault=='mesh' else '/chat/apply'),intercept,times=1)
            if fault=='lost':
                hit('#exact-edit-panel summary')
                expect(el('#delta')).to_have_value('100')
                hit('#apply-edit')
            else:hit('#chat-save')
            expected='Saved as revision 2. Preview didn’t load. Load latest.' if fault=='mesh' else 'Save outcome unverified. Load latest and check History before retrying.'
            expect(el('#chat-status')).to_have_text(expected)
            assert injected==[2 if fault=='lost' else fault],injected
            expect(el('#chat-latest')).to_be_visible()
            expect(el('#instruction-preview')).to_be_hidden()
            expect(el('#chat-compare-save')).to_have_count(0)
            for sel in ['#plan-edit','#chat-save','#apply-edit']:expect(el(sel)).to_be_disabled()
            assert posts==['propose','apply'],posts
            n=1 if fault=='before' else 2
            doc=api.get(path).json()
            assert doc['revision']==n
            def center(d):return next(x['center'] for x in d['model']['openings'] if x['id']=='D31')
            assert center(doc)==center(born)+100*(n-1)
            p.screenshot(path=out/f'{fault}-{width}.png')
            before=len(heads)
            hit('#chat-latest')
            expect(el('#plan-edit')).to_be_enabled()
            expect(el('#revision')).to_have_attribute('data-revision',str(n))
            expect(el('#chat-latest')).to_be_hidden()
            expect(el('#chat-save')).to_be_disabled()
            expect(el('#instruction')).to_have_value('')
            assert len(heads)>before and posts==['propose','apply'] and not errors,(heads,posts,errors)
            assert api.get(path).json()['revision']==n
            (out/f'{fault}-{width}.json').write_text(json.dumps(dict(width=width,fault=fault,posts=posts,serverRevision=n,feedback=expected,reloadGets=len(heads)-before,errors=errors)))
            ctx.close()
        browser.close()
    finally:
        server.terminate();server.wait(timeout=60)
