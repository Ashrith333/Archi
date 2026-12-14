"""Usage: python -B acceptance.py PATCHED_ROOT CHROMIUM OUTPUT_NEW_DIR. Loopback synthetic, no external calls."""
import ast, json, subprocess, sys, tempfile
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
src, chrome, out = map(lambda p:Path(p).resolve(),sys.argv[1:])
out.mkdir()
assert __debug__ and 'function savedChatReceipt(' in (src/'archi/static/ui.js').read_text()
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
        for width in (1440,390):
            res=api.post('/api/projects/from-brief',data={'brief':brief});assert res.ok,res.text()
            born=res.json();path='/api/projects/'+born['id']
            mobile=width==390
            context=browser.new_context(viewport={'width':width,'height':844 if mobile else 900},
                                        is_mobile=mobile,has_touch=mobile)
            page=context.new_page()
            page.set_default_timeout(300000)
            errors=[];posts=[]
            page.on('pageerror',lambda err:errors.append(str(err)))
            page.on('request',lambda r:posts.append(r.url.rsplit('/',1)[-1]) if r.method=='POST' else None)
            page.goto(root+'/?project='+born['id'])
            el=page.locator
            def activate(selector):
                target=el(selector)
                if mobile:target.tap()
                else:target.click()
            checks={}
            def workspace(stage):
                size=page.evaluate("""() => {
                    const main=document.querySelector('main');
                    const box=main.getBoundingClientRect();
                    return {width:innerWidth, touch:navigator.maxTouchPoints, document:document.documentElement.scrollWidth,
                            left:box.left, right:box.right, client:main.clientWidth, content:main.scrollWidth};
                }""")
                checks[stage]=size
                assert size['width']==width and (not mobile or size['touch']>0),(stage,size)
                assert size['document']<=width+1 and size['left']>=-1 and size['right']<=width+1,(stage,size)
                assert 0<size['client'] and size['content']<=size['client']+1,(stage,size)
            def revision(n):
                expect(el('#revision')).to_have_attribute('data-revision',str(n))
                assert api.get(path).json()['revision']==n
            revision(1)
            el('#instruction').fill('Move D31 100 mm east')
            activate('#plan-edit')
            expect(el('#chat-draft-heading')).to_contain_text('Not saved · Based on revision 1')
            expect(el('#chat-compare-save')).to_have_count(0)
            activate('#preview-toggle')
            expect(el('#chat-draft-heading')).to_be_visible()
            workspace('draft')
            page.screenshot(path=out/f'draft-{width}.png')
            activate('#chat-cancel')
            expect(el('#instruction-preview')).to_be_hidden()
            revision(1)
            el('#instruction').fill('Move D31 100 mm east')
            activate('#plan-edit')
            expect(el('#chat-save')).to_be_enabled()
            activate('#chat-save')
            expect(el('#chat-compare-save')).to_have_text('Compare revisions 1 → 2')
            expect(el('#instruction-preview')).to_be_hidden()
            revision(2)
            el('#chat-compare-save').scroll_into_view_if_needed()
            workspace('saved')
            page.screenshot(path=out/f'saved-{width}.png')
            with page.expect_response(lambda r:'/compare?from_revision=1&to_revision=2' in r.url) as evt:
                activate('#chat-compare-save')
            measured=evt.value.json()
            assert measured['from_revision']==1 and measured['to_revision']==2
            assert measured['totals']['added_mm3']>0 and measured['totals']['removed_mm3']>0
            expect(el('#compare-status')).to_contain_text('Revision 1 → 2')
            revision(2)
            workspace('compare')
            page.screenshot(path=out/f'compare-{width}.png')
            assert posts==['propose','propose','apply'],posts
            activate('[data-open-revision="1"]')
            expect(el('#revision')).to_have_attribute('data-revision','1')
            expect(el('#chat-compare-save')).to_have_count(0)
            expect(el('#plan-edit')).to_be_disabled()
            assert api.get(path).json()['revision']==2
            activate('#return-latest')
            revision(2)
            if not el('#history-panel').is_visible(): activate('#open-history')
            if not el('#restore-revision').is_visible(): activate('#restore-tools summary')
            el('#restore-revision').fill('1')
            activate('#restore')
            revision(3)
            assert api.get(path).json()['model']==born['model']
            assert posts==['propose','propose','apply','restore'] and not errors,(posts,errors)
            page.reload();revision(3)
            expect(el('#chat-compare-save')).to_have_count(0)
            workspace('reloaded')
            (out/f'result-{width}.json').write_text(json.dumps(dict(width=width,mobile=mobile,checks=checks,posts=posts,restored_revision=3,errors=errors,totals=measured['totals'])))
            context.close()
        browser.close()
    finally:
        server.terminate();server.wait(timeout=60)
