"""Standalone local V10 race check. Never substitute responses; only delay delivery."""
import asyncio,sys,os,json,tempfile,hashlib
from pathlib import Path
from playwright.async_api import async_playwright,expect
from test_scan_preflight import source

out=Path(os.environ['OUTPUT'])
root=Path(__file__).resolve().parents[1]
assert __debug__ and not out.resolve().is_relative_to(root)
assert out.is_dir() and not any(out.iterdir())
OBSERVER='() => {\n  // Local test only: make cancellation ineffective. No changes to CAD or network data.\n  window.settled = [];\n  window.cancelCalls = 0;\n  AbortController.prototype.abort = function() { window.cancelCalls++; };\n  const invoke = Session.prototype.invoke;\n  Session.prototype.invoke = async function(...args){\n    try { return await invoke.apply(this,args); }\n    finally {\n      window.settled.push({source:this.info?.source ?? null,\n        scale:this.review?.data?.primary_mm_per_pixel ?? null,\n        digest:this.review?.data?.review_digest ?? null,\n        accepted:this.accepted,reading:this.reading?.approximate_length_mm ?? null});\n    }\n  };\n}\n'
T=90000
def stamp(store):
    return {str(p.relative_to(store)):(p.stat().st_ino,p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None)
            for p in [store,*store.rglob('*')]}

async def scenario(browser,url,width,store,baseline,first,fresh):
    touch=width==390
    page=await browser.new_page(viewport=dict(width=width,height=844 if touch else 900),is_mobile=touch,has_touch=touch)
    page.set_default_timeout(T)
    errors=[];requests=[]
    page.on('pageerror',lambda err:errors.append(str(err)))
    page.on('request',lambda req:requests.append(req))
    el=lambda k:page.locator('#ruler-'+k)
    async def press(k):
        if touch:await el(k).tap()
        else:await el(k).click()
    async def place(x,y):
        await el('x').fill(str(x));await el('y').fill(str(y));await el('place').press('Enter')
    async def selected(payload):
        await el('file').set_input_files(dict(name='same-name.pdf',mimeType='application/pdf',buffer=payload))
    async def delay(endpoint,action):
        ready=asyncio.get_running_loop().create_future()
        async def hold(route):
            try:
                response=await route.fetch(timeout=T)
                assert response.status==200,await response.text()
                ready.set_result((route,response))
            except Exception as e:
                if not ready.done():ready.set_exception(e)
                await route.abort()
        await page.route(url+'/api/ruler/'+endpoint,hold,times=1)
        await action()
        return await asyncio.wait_for(ready,95)
    async def state(index,expected):
        await page.wait_for_function("n=>window.settled.length>=n",arg=index)
        events=await page.evaluate("window.settled")
        assert len(events)==index and events[-1]==expected,(events,expected)
        assert stamp(store)==baseline
    async def release(held,index,expected):
        route,response=held
        await route.fulfill(response=response)
        await state(index,expected)
        await response.dispose()
        await expect(el('feedback')).to_have_text('')
    async def grid():
        await expect(el('grid')).to_contain_text('900 × 640 px')
        assert await el('surface').evaluate('c=>[c.width,c.height]')==[900,640]
        await expect(el('surface')).to_be_visible()
    async def cleared():
        await expect(el('grid')).to_contain_text('No model or project created')
        for key in ['surface','review','result','scale']:await expect(el(key)).to_be_hidden()
        assert await el('result').get_attribute('data-mm') is None
        assert await el('surface').evaluate('c=>[c.width,c.height]')==[1,1]
        await expect(el('measure')).to_be_disabled()
    try:
        await page.goto(url+'/ruler')
        if touch:assert await page.evaluate('navigator.maxTouchPoints>0')
        await page.evaluate(OBSERVER)
        empty=dict(source=None,scale=None,digest=None,accepted=False,reading=None)
        old=await delay('preview',lambda:selected(first))
        async with page.expect_response(url+'/api/ruler/preview') as received:await selected(fresh)
        preview=await received.value
        assert preview.status==200 and preview.request.post_data_buffer==fresh
        identity=preview.headers['x-archi-scan-source']
        assert identity!=old[1].headers['x-archi-scan-source'] and old[0].request.post_data_buffer==first
        sheet={**empty,'source':identity}
        await state(1,sheet);await grid()
        await release(old,2,sheet);await grid()
        await expect(el('active-point')).to_have_text('A1')
        print('PASS delayed old 800x600 preview discarded; same filename fresh 900x640 identity retained',width)
        await place(30,30);await place(430,30);await place(500,80);await place(500,380)
        await el('a-length').fill('4');await el('a-unit').select_option('m')
        await el('b-length').fill('3000');await el('b-unit').select_option('mm')
        old=await delay('check',lambda:press('check'))
        rejected=await old[1].json()
        assert rejected['primary_mm_per_pixel']=='10' and old[0].request.post_data_json['source']==identity
        await el('a-length').fill('8');await el('b-length').fill('6000')
        async with page.expect_response(url+'/api/ruler/check') as response:await press('check')
        review=await response.value
        assert review.status==200 and review.request.post_data_json['source']==identity
        data=await review.json()
        assert data['primary_mm_per_pixel']=='20' and data['review_digest']!=rejected['review_digest']
        verified={**sheet,'scale':'20','digest':data['review_digest']}
        await state(3,verified)
        await expect(el('measure')).to_be_disabled()
        await press('confirm');await press('measure');await place(100,100);await place(250,300)
        latest={**verified,'accepted':True,'reading':'5000'}
        await state(4,latest)
        await release(old,5,latest);await grid()
        await expect(el('result')).to_have_attribute('data-mm','5000')
        await expect(el('review')).to_contain_text('20 mm/px')
        await el('result').scroll_into_view_if_needed()
        await page.screenshot(path=out/f'fresh-{width}.png')
        print('PASS delayed 10 mm/px review discarded; confirmed 20 mm/px reading 5000 retained',width)
        await press('measure');await place(100,100)
        old=await delay('measure',lambda:place(400,100))
        assert (await old[1].json())['approximate_length_mm']=='6000'
        await press('clear');await cleared();await release(old,6,empty);await cleared()
        old=await delay('preview',lambda:selected(first))
        await press('clear');await release(old,7,empty);await cleared()
        await page.screenshot(path=out/f'cleared-{width}.png')
        assert await page.evaluate('window.cancelCalls')>=4
        assert all(req.url.startswith(url+'/') and '/api/projects' not in req.url for req in requests)
        posts=[r for r in requests if r.method=='POST']
        assert [r.url.rsplit('/',1)[1] for r in posts]==['preview','preview','check','check','measure','measure','preview']
        for req in posts[4:6]:
            body=req.post_data_json
            assert body['sheet']['source']==identity and body['review_digest']==data['review_digest'] and body['accepted'] is True
        assert not errors,errors
        print('PASS stale reading + preview after clear ignored; no automatic project calls or store writes',width)
    except Exception:
        await page.screenshot(path=out/f'failure-{width}.png',timeout=5000)
        raise
    finally:
        report=dict(events=await page.evaluate('window.settled'),errors=errors,requests=[(r.method,r.url) for r in requests])
        (out/f'events-{width}.json').write_text(json.dumps(report,indent=2))
        await page.close()

async def main():
    expect.set_options(timeout=T)
    first=source(size=(800,600))
    fresh=source(size=(900,640),gray=True)
    (out/'A.pdf').write_bytes(first);(out/'B.pdf').write_bytes(fresh)
    with tempfile.TemporaryDirectory() as t,(out/'server.log').open('w') as log:
        store=Path(t)/'projects';store.mkdir(mode=0o700)
        server=await asyncio.create_subprocess_exec(sys.executable,'-B',str(root/'archi/app.py'),'--port','0','--data',str(store),'--enable-scan-ruler',stdout=asyncio.subprocess.PIPE,stderr=log)
        try:
            line=(await asyncio.wait_for(server.stdout.readline(),180)).decode().strip()
            assert line.startswith('Studio CAD at http://127.0.0.1:'),line
            url=line.split()[-1]
            async with async_playwright() as pw:
                api=await pw.request.new_context(base_url=url,timeout=T)
                assert await (await api.get('/api/projects')).json()=={'projects':[]}
                before=stamp(store)
                browser=await pw.chromium.launch(executable_path=os.environ['ARCHI_CHROMIUM'])
                print('Chromium',browser.version)
                try:
                    for width in (1440,390):
                        await scenario(browser,url,width,store,before,first,fresh)
                        assert await (await api.get('/api/projects')).json()=={'projects':[]}
                        assert stamp(store)==before
                finally:await browser.close();await api.dispose()
        finally:
            if server.returncode is None:
                server.terminate()
                try:await asyncio.wait_for(server.wait(),15)
                except asyncio.TimeoutError:server.kill();await server.wait()
if __name__=='__main__':asyncio.run(main())
