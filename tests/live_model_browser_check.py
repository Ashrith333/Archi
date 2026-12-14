"""python -B orbit.py SOURCE CHROMIUM NEW_OUTPUT [--no-webgl]. Requires local Archi deps + Playwright.
No external models. Real loopback geometry, Chromium touch emulation (not physical phone).
"""
import ast, json, math, subprocess, sys, tempfile
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
src,chrome,out=map(lambda p:Path(p).resolve(),sys.argv[1:4])
assert __debug__ and sys.argv[4:] in ([],['--no-webgl'])
disabled='--no-webgl' in sys.argv
out.mkdir()
brief=next(ast.literal_eval(n.value) for n in ast.parse((src/'tests/test_project_chat.py').read_text()).body if isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None)=='BRIEF')
def mesh_stats(parts):
    assert len(parts)==5 and {p['layer'] for p in parts}=={'slab','north','east','west','south'}
    cloud=[]
    for p in parts:
        points=p['vertices']
        assert len(points)>=8 and len(p['triangles'])>=12
        assert all(len(v)==3 and all(math.isfinite(x) for x in v) for v in points)
        assert all(len(t)==3 and len(set(t))==3 and all(type(j)==int and 0<=j<len(points) for j in t) for t in p['triangles'])
        cloud.extend(points)
    bounds=[[min(a),max(a)] for a in zip(*cloud)]
    assert all(abs(a-b)<.01 for r,target in zip(bounds,[[0,8150],[0,5340],[-182,3140]]) for a,b in zip(r,target)),bounds
    return {'bounds_mm':bounds,'triangles':sum(len(p['triangles']) for p in parts)}
def rapid_presets(cx,page,stats,sample,x,y,dx,dy,top,front,iso):
    """Do not space out the first post-orbit tap: Chromium may suppress its click."""
    cdp=cx.new_cdp_session(page)
    page.evaluate("""()=>{
        window.presetTrace=[];
        for(const type of ['pointerdown','pointerup','pointercancel','click']){
            document.addEventListener(type,event=>{
                if(event.isTrusted)window.presetTrace.push([type,event.target.id,event.pointerType,performance.now()]);
            },{capture:true,passive:true});
        }
        const mutation=new MutationObserver(rows=>{
            for(const row of rows)if(row.target.getAttribute('aria-pressed')==='true')
                window.presetTrace.push(['selected',row.target.id]);
        });
        for(const key of ['iso','plan','front'])
            mutation.observe(document.getElementById('view-'+key),{attributes:true,attributeFilter:['aria-pressed']});
    }""")
    def touch(kind,u=0,v=0):
        points=[] if kind in ('End','Cancel') else [{'id':1,'x':u,'y':v}]
        cdp.send('Input.dispatchTouchEvent',{'type':'touch'+kind,'touchPoints':points})
    def center(key):
        r=page.locator('#view-'+key).bounding_box()
        return r['x']+r['width']/2,r['y']+r['height']/2
    stats['rapid']={}
    for key,want in [('plan',top),('front',front),('iso',iso)]:
        u,v=center(key)
        page.evaluate('window.presetTrace=[]')
        touch('Start',x,y)
        for i in range(1,9):touch('Move',x+dx*i/8,y+dy*i/8)
        touch('End')
        touch('Start',u,v)
        touch('End')
        expect(page.locator('#view-'+key)).to_have_attribute('aria-pressed','true',timeout=5000)
        assert sample('rapid_'+key)==want
        log=page.evaluate('window.presetTrace')
        stats['rapid'][key]=log
        assert [e[:3] for e in log if e[0] in ('pointerdown','pointerup')]==[
            ['pointerdown','geometry','touch'],['pointerup','geometry','touch'],
            ['pointerdown','view-'+key,'touch'],['pointerup','view-'+key,'touch']],log
        assert [e for e in log if e[0]=='selected']==[['selected','view-'+key]],log
    u,v=center('plan')
    for gesture in ('cancel','exit','return'):
        page.evaluate('window.presetTrace=[]')
        touch('Start',u,v)
        if gesture=='cancel':
            touch('Cancel')
        else:
            touch('Move',u+42,v)
            if gesture=='return':touch('Move',u,v)
            touch('End')
        log=page.evaluate('window.presetTrace')
        stats['rapid'][gesture]=log
        assert log[0][:3]==['pointerdown','view-plan','touch'] and not any(e[0]=='selected' for e in log),log
        if gesture=='cancel':assert any(e[0]=='pointercancel' for e in log),log
        assert sample(gesture)==iso
    cdp.detach()

def exercise(browser,api,root,born,width,stats):
    mobile=width==390
    cx=browser.new_context(viewport={'width':width,'height':844 if mobile else 900},is_mobile=mobile,has_touch=mobile)
    page=cx.new_page();page.set_default_timeout(120000)
    errors=[];writes=[]
    page.on('pageerror',lambda err:errors.append(str(err)))
    page.on('request',lambda r:writes.append(r.method) if r.method!='GET' else None)
    path='/api/projects/'+born['id']
    with page.expect_response(lambda r:r.url==root+path+'/export/mesh?revision=1') as resp:
        page.goto(root+'/?project='+born['id'])
    assert resp.value.ok
    stats.update(mesh_stats(resp.value.json()))
    el=page.locator
    canvas=el('#geometry')
    expect(canvas).to_have_attribute('data-ready','true')
    expect(canvas).to_have_attribute('data-parts','5')
    expect(el('#view-layer-count')).to_have_text('5 / 5 VISIBLE')
    expect(el('#empty-view')).to_be_hidden();expect(el('#no-layers')).to_be_hidden()
    def press(selector):
        loc=el(selector)
        if mobile:loc.tap()
        else:loc.click()
        expect(loc).to_have_attribute('aria-pressed','true',timeout=5000)
    press('#workspace-model')
    expect(canvas).to_be_visible()
    stats.update(page.evaluate("""()=>({width:innerWidth,touch:navigator.maxTouchPoints,
      webgl:!!document.createElement('canvas').getContext('webgl'),webgl2:!!document.createElement('canvas').getContext('webgl2')})"""))
    assert stats['width']==width and (not mobile or stats['touch']>0)
    if disabled:assert not stats['webgl'] and not stats['webgl2']
    def sample(key):
        item=canvas.evaluate("""c=>{
          const ctx=c.getContext('2d'),d=ctx.getImageData(0,0,c.width,c.height).data;
          let solid=0,h=2166136261,colors=new Set;
          for(let i=0;i<d.length;i+=4){
            if(d[i+3]>245){solid++;colors.add((d[i]<<16)|(d[i+1]<<8)|d[i+2])}
            h=Math.imul(h^((d[i]<<24)|(d[i+1]<<16)|(d[i+2]<<8)|d[i+3]),16777619);
          }
          return {hash:h>>>0,solid,colors:colors.size,total:c.width*c.height};
        }""")
        stats[key]=item
        assert .01*item['total']<item['solid']<.9*item['total'] and item['colors']>=2,(key,item)
        return item['hash']
    press('#view-iso');iso=sample('iso')
    canvas.evaluate("""c=>{c.scrollIntoView({block:'center'});window.pointerProof=[];
      for(const name of ['pointerdown','pointermove','pointerup']) c.addEventListener(name,e=>{
        if(e.isTrusted)window.pointerProof.push([e.type,e.pointerType]);});}""")
    b=canvas.bounding_box()
    x,y=b['x']+b['width']/2,b['y']+b['height']/2
    dx,dy=min(84,b['width']*.20),min(48,b['height']*.16)
    if mobile:
        cdp=cx.new_cdp_session(page)
        for i in range(10):
            cdp.send('Input.dispatchTouchEvent',{'type':'touchStart' if i==0 else 'touchEnd' if i==9 else 'touchMove',
                'touchPoints':[] if i==9 else [{'id':1,'x':x+i*dx/8,'y':y+i*dy/8}]})
        cdp.detach()
    else:
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+dx,y+dy,steps=8);page.mouse.up()
    for preset in ('iso','plan','front'): expect(el('#view-'+preset)).to_have_attribute('aria-pressed','false')
    stats['pointer']=page.evaluate('window.pointerProof')
    assert all([n,'touch' if mobile else 'mouse'] in stats['pointer'] for n in ('pointerdown','pointermove','pointerup'))
    orbit=sample('orbit');assert orbit!=iso
    page.screenshot(path=out/f'orbit-{width}.png')
    press('#view-plan');top=sample('top')
    press('#view-front');front=sample('front')
    assert len({iso,orbit,top,front})==4
    press('#view-iso');assert sample('reset')==iso
    if not mobile:
        canvas.press('ArrowRight');assert sample('keyboard')!=iso
        el('#view-plan').press('Enter');assert sample('keyboard_top')==top
    else:
        rapid_presets(cx,page,stats,sample,x,y,dx,dy,top,front,iso)
    assert not writes and not errors,(writes,errors)
    assert api.get(path).json()['revision']==1
    stats['passed']=True
    cx.close()
with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    store=Path(tmp)/'projects';store.mkdir(mode=0o700)
    server=subprocess.Popen([sys.executable,'-B',str(src/'archi/app.py'),'--port','0','--data',str(store)],stdout=subprocess.PIPE,text=True)
    try:
        root=server.stdout.readline().strip().split()[-1]
        assert root.startswith('http://127.0.0.1:')
        api=pw.request.new_context(base_url=root,timeout=300000)
        created=api.post('/api/projects/from-brief',data={'brief':brief})
        assert created.ok,created.text()
        born=created.json()
        browser=pw.chromium.launch(executable_path=str(chrome),args=['--no-sandbox']+(['--disable-webgl','--disable-webgl2'] if disabled else []),timeout=300000)
        expect.set_options(timeout=120000)
        for width in (1440,390):
            receipt={'passed':False,'disable_webgl_requested':disabled}
            try:exercise(browser,api,root,born,width,receipt)
            finally:(out/f'orbit-{width}.json').write_text(json.dumps(receipt,indent=2))
        broken=browser.new_page()
        broken.route('**/export/mesh?*',lambda r:r.fulfill(status=503,json={'error':'Synthetic mesh temporarily unavailable'}))
        broken.goto(root+'/?project='+born['id'])
        status=broken.locator('#status')
        expect(status).to_have_attribute('data-error','true')
        expect(status).to_have_text('Synthetic mesh temporarily unavailable')
        expect(status).to_be_visible()
        assert broken.locator('#geometry').get_attribute('data-ready')!='true'
        (out/'mesh-503.json').write_text(json.dumps({'error':status.inner_text(),'simulated':True}))
        browser.close()
    finally:
        server.terminate();server.wait(timeout=60)
