"""Live local R2 compare response ordering. No mocked CAD, data or HTTP responses."""
import asyncio,os,sys,hashlib,json,tempfile
from pathlib import Path
from playwright.async_api import async_playwright,expect
from test_locked_layout_preview import BRIEF,ARGS,packet
ROOT=Path(os.environ["ARCHI_ROOT"])
OUT=Path(os.environ['OUTPUT'])
T=150000
# This probe observes the app consuming the unmodified response; its timer runs after
# request(), send(), submit handler and finally complete their microtasks. No sleeps.
PROBE="""() => {
  const read=Response.prototype.json;
  window.layoutReads=[];
  Response.prototype.json=async function(...args){
    const value=await read.apply(this,args);
    if (new URL(this.url).pathname.endsWith('/locked-layout-preview')) {
      const event=[value.id,value.revision,value.options?.length];
      setTimeout(()=>window.layoutReads.push(event),0);
    }
    return value;
  };
}"""
def stamp(store):
    return {str(f.relative_to(store)):(f.stat().st_ino,f.stat().st_mtime_ns,
        hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else None)
        for f in [store,*store.rglob('*')]}
async def check(browser,origin,a,b,width,out,store,before):
    phone=width==390
    opts=dict(viewport=dict(width=width,height=844 if phone else 900),has_touch=phone)
    if browser.browser_type.name!='firefox':opts['is_mobile']=phone
    page=await browser.new_page(**opts)
    page.set_default_timeout(T)
    await page.add_init_script('('+PROBE+')()')
    errors=[];posts=[];reads=[]
    page.on('pageerror',lambda exc:errors.append(str(exc)))
    page.on('request',lambda req:posts.append(req.url) if req.method=='POST' else None)
    loc=page.locator
    panel=loc('#locked-layout')
    cards=loc('#layout-options svg')
    status=loc('#layout-status')
    run=loc('#layout-run')
    async def press(s):
        node=loc(s)
        if phone:await node.tap()
        else:await node.click()
    async def revision(n):
        await expect(loc('#revision')).to_have_attribute('data-revision',str(n))
        await expect(loc('#open-history')).to_be_enabled()
        await expect(loc("#upload-button")).to_be_enabled()
    async def set_fields(args):
        if not await panel.evaluate('e=>e.open'):await press('#locked-layout > summary')
        for key,v in args.items():await loc(f'#locked-layout-form [name="{key}"]').fill(str(v))
        await expect(run).to_be_enabled()
        await expect(cards).to_have_count(0)
    async def arm():
        """Only intercept one older request; a newer one goes straight through."""
        await set_fields(ARGS)
        done=asyncio.get_running_loop().create_future()
        async def capture(route):
            try:
                assert route.request.method=='POST' and route.request.post_data_json['first_depth']==3200
                res=await route.fetch(timeout=T)
                assert res.status==200,await res.text()
                data=await res.json()
                assert data['native_verified'] and data['committed'] is False and data['id']==a
                row,=data['options']
                assert row['entry_order']==['Studio','Living'] and len(data['refused'])==1
                done.set_result((route,res))
            except Exception as exc:
                if not done.done():done.set_exception(exc)
                await route.abort()
        # Leave the route pending; fulfill explicitly only after the successor state is visible.
        await page.route(origin+'/api/projects/'+a+'/locked-layout-preview',capture,times=1)
        await press('#layout-run')
        held=await asyncio.wait_for(done,T/1000+5)
        await expect(run).to_be_disabled()
        return held
    async def consume(n):
        reads.append([a,2,n])
        await page.wait_for_function('n=>window.layoutReads.length>=n',arg=len(reads))
        assert await page.evaluate('window.layoutReads')==reads
    async def release(held):
        route,response=held
        await route.fulfill(response=response)
        await consume(1)
        await response.dispose()
        assert not errors,errors
        assert stamp(store)==before
    async def empty():
        await expect(cards).to_have_count(0)
        await expect(status).to_have_text('')
        await expect(loc('#layout-options')).to_have_text('')
        await expect(run).to_be_enabled()
    async def switch(pid):
        await press('#open-projects')
        async with page.expect_response(lambda r:r.url==origin+'/api/projects/'+pid) as ev:
            await press(f'#project-list button[data-project-id="{pid}"]')
        assert (await (await ev.value).json())['id']==pid
        await expect(loc('#project-library')).to_be_hidden()
        await revision(2)
        await expect(panel).to_be_visible()
    try:
        await page.goto(origin+'/?project='+a)
        await revision(2)
        held=await arm()
        await set_fields({'first_depth':2600,'second_depth':4250})
        await press('#layout-run')
        await consume(2)
        await expect(cards).to_have_count(2)
        await expect(status).to_contain_text('No changes saved.')
        snapshot=await loc('#layout-options').inner_html(),await status.text_content()
        await release(held)
        assert snapshot==(await loc('#layout-options').inner_html(),await status.text_content())
        await expect(cards).to_have_count(2)
        await expect(run).to_be_enabled()
        await loc('#layout-options').screenshot(path=out/'preserved.png')
        print('PASS newer two cards survive late one',out.name)
        held=await arm()
        await press('#open-history')
        await press('[data-open-revision="1"]')
        await revision(1)
        await expect(panel).to_be_hidden()
        await release(held)
        await empty()
        await expect(panel).to_be_hidden()
        await press('#return-latest')
        await revision(2)
        await expect(panel).to_be_visible()
        await empty()
        print('PASS history switch and return to latest',out.name)
        held=await arm()
        await switch(b)
        await release(held)
        await empty()
        await switch(a)
        await empty()
        held=await arm()
        await switch(b)
        await switch(a)
        await release(held)
        await empty()
        await set_fields({'first_depth':2600,'second_depth':4250,**{k:v for k,v in ARGS.items() if not k.endswith('_depth')}})
        await press('#layout-run')
        await consume(2)
        await expect(cards).to_have_count(2)
        assert posts==[origin+'/api/projects/'+a+'/locked-layout-preview']*6,posts
        assert not errors,errors
        assert stamp(store)==before
        print('PASS cross-project switch, same-project resume, fresh compare; no store changes',out.name)
    except Exception:
        try:await page.screenshot(path=out/'failure.png',timeout=5000)
        except Exception:pass
        raise
    finally:
        (out/'events.json').write_text(json.dumps(dict(posts=posts,expected_reads=reads,actual_reads=await page.evaluate('window.layoutReads'),errors=errors),indent=2))
        await page.close()
async def main():
    engines=sys.argv[1:] or ['chromium']
    assert all(e in ['chromium','webkit','firefox'] for e in engines)
    expect.set_options(timeout=T)
    with tempfile.TemporaryDirectory() as tmp,(OUT/'server.log').open('w') as log:
        store=Path(tmp)/'projects';store.mkdir(mode=0o700)
        server=await asyncio.create_subprocess_exec(sys.executable,str(ROOT/'archi/app.py'),'--port','0','--data',str(store),'--enable-locked-layout-preview',stdout=asyncio.subprocess.PIPE,stderr=log)
        try:
            line=(await asyncio.wait_for(server.stdout.readline(),180)).decode().strip()
            assert 'http://127.0.0.1:' in line,line
            origin=line.split()[-1]
            async with async_playwright() as pw:
                api=await pw.request.new_context(base_url=origin,timeout=T)
                async def create():
                    r=await api.post('/api/projects/from-brief',data={'brief':BRIEF})
                    assert r.status==201,await r.text()
                    pid=(await r.json())['id']
                    locked=await api.post('/api/projects/'+pid+'/rules',data=dict(revision=1,exterior_locked=True))
                    assert locked.status==201,await locked.text()
                    return pid,packet(await locked.json())
                a,payload=await create();b,_=await create()
                assert a!=b
                before=stamp(store)
                for engine in engines:
                    args={}
                    if engine=='chromium':args.update(executable_path=os.environ['ARCHI_CHROMIUM'],args=['--enable-unsafe-swiftshader'])
                    browser=await getattr(pw,engine).launch(**args)
                    try:
                        print(engine,browser.version)
                        for width in (1440,390):
                            folder=OUT/f'{engine}-{width}';folder.mkdir()
                            await check(browser,origin,a,b,width,folder,store,before)
                    finally:await browser.close()
                assert before==stamp(store)
                # Intentional, separate write after the entire no-change window.
                prefix='/api/projects/'+a
                context=dict(approach_side=None,approach_basis='unknown',occupants=4,measurement_basis='concept')
                r=await api.post(prefix+'/context',data=dict(revision=2,context=context))
                assert r.status==201 and (await r.json())['revision']==3,await r.text()
                after=stamp(store)
                stale=await api.post(prefix+'/locked-layout-preview',data=payload)
                assert stale.status==422,await stale.text()
                assert [x['revision'] for x in (await (await api.get(prefix+'/history')).json())['revisions']]==[3,2,1]
                assert after==stamp(store)
                print('PASS old R2 request rejected after separate explicit R3 context write; no R4')
                await api.dispose()
        finally:
            if server.returncode is None:
                server.terminate()
                try:await asyncio.wait_for(server.wait(),15)
                except asyncio.TimeoutError:server.kill();await server.wait()
if __name__=='__main__':asyncio.run(main())
