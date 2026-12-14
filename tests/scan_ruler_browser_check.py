"""Actual local scan-ruler acceptance with an original synthetic PDF fixture."""
import subprocess
from tempfile import TemporaryDirectory
from contextlib import contextmanager
from hashlib import sha256
import fitz
import sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect


def inspect_browser(root, chrome, pdf, out):
    assert __debug__ and urlsplit(root).hostname=='127.0.0.1'
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=chrome)
        api=pw.request.new_context(base_url=root)
        original=api.get('/api/projects').json()
        assert original=={"projects":[]}, original
        for width in (1440,390):
            mobile=width==390
            context=browser.new_context(viewport={'width':width,'height':844 if mobile else 900},
                                        has_touch=mobile,is_mobile=mobile)
            p=context.new_page(); errors=[];paths=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.on('request',lambda r:paths.append(r.url))
            p.goto(root+'/')
            entry=p.locator('#scan-ruler-entry a')
            expect(entry).to_be_visible()
            expect(entry).to_have_attribute('href','/ruler')
            p.goto(root+'/ruler')
            paths.clear()
            el=lambda key:p.locator('#ruler-'+key)
            def press(key):
                if mobile:el(key).tap()
                else:el(key).click()
            def place(x,y):
                el('x').fill(str(x));el('y').fill(str(y));el('place').press('Enter')
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth && innerWidth')==width
            if mobile:assert p.evaluate('navigator.maxTouchPoints>0')
            el('file').set_input_files(str(Path(pdf).resolve()))
            expect(el('surface')).to_be_visible()
            surface=el('surface')
            w,h=surface.evaluate('c=>[c.width,c.height]')
            assert w>=560 and h>=400, 'Use a sufficiently large preview grid'
            expect(el('measure')).to_be_disabled()
            surface.evaluate("c=>c.scrollIntoView({block:'center'})")
            b=surface.bounding_box()
            x,y=b['x']+b['width']/2,b['y']+b['height']/2
            if mobile:
                cdp=context.new_cdp_session(p)
                cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'id':1,'x':x,'y':y}]})
                cdp.send('Input.dispatchTouchEvent',{'type':'touchCancel','touchPoints':[]})
                cdp.detach()
                expect(el('active-point')).to_have_text('A1')
                p.touchscreen.tap(x,y)
            else:p.mouse.click(x,y)
            expect(el('active-point')).to_have_text('A2')
            press('undo');expect(el('active-point')).to_have_text('A1')
            place(30,30);place(430,30)
            el('a-length').fill('4');el('a-unit').select_option('m')
            place(500,80);place(500,380)
            el('b-length').fill('3100');el('b-unit').select_option('mm')
            press('check');expect(el('feedback')).to_contain_text('1%')
            expect(el('confirm')).to_be_disabled();expect(el('measure')).to_be_disabled()
            el('b-length').fill('3000')
            press('check');expect(el('review')).to_contain_text('10 mm/px')
            expect(el('measure')).to_be_disabled()
            press('confirm');expect(el('measure')).to_be_enabled()
            press('measure');place(100,100);place(250,300)
            expect(el('result')).to_have_attribute('data-mm','2500')
            press('fit');expect(el('result')).to_have_attribute('data-mm','2500')
            el('result').scroll_into_view_if_needed()
            p.screenshot(path=out/f'measured-{width}.png',full_page=True)
            press('zoom-in');expect(el('result')).to_have_attribute('data-mm','2500')
            press('change-scale');el('a-unit').select_option('ft')
            expect(el('measure')).to_be_disabled();expect(el('result')).to_be_hidden()
            press('clear');expect(surface).to_be_hidden()
            p.screenshot(path=out/f'cleared-{width}.png')
            assert not errors and all(url.startswith(root+'/') and not urlsplit(url).path.startswith('/api/projects') for url in paths)
            assert api.get('/api/projects').json()==original
            print('PASS preview, explicit confirmation, 2,500 mm, reset, no writes',width,flush=True)
            context.close()
        context=browser.new_context()
        blocked=context.new_page()
        blocked.add_init_script('''(() => {
            const original = HTMLCanvasElement.prototype.getContext;
            HTMLCanvasElement.prototype.getContext = function (kind, ...args) {
                if (kind === "2d") throw new DOMException("synthetic canvas unavailable", "NotSupportedError");
                return original.call(this, kind, ...args);
            };
        })()''')
        errors=[]; attempted=[]
        blocked.on('pageerror',lambda e:errors.append(str(e)))
        blocked.on('request',lambda r:attempted.append(r.url) if r.method=='POST' else None)
        blocked.goto(root+'/ruler')
        assert blocked.evaluate("""() => {
            try { document.createElement('canvas').getContext('2d'); return false; }
            catch (error) { return error.name === 'NotSupportedError'; }
        }""")
        blocked.locator('#ruler-file').set_input_files(str(pdf))
        expect(blocked.locator('#ruler-feedback')).to_contain_text('cannot display the scan')
        assert not errors and not attempted,(errors,attempted)
        assert api.get('/api/projects').json()==original
        context.close();browser.close()
        print('PASS canvas unavailable refused before touching file bytes',flush=True)


def snapshot(root):
    return {p.relative_to(root).as_posix():sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}

def synthetic_scan():
    """A source drawing made entirely in memory, then inserted as one raster image."""
    with fitz.open() as original:
        page=original.new_page(width=800,height=600)
        ink=(.16,.21,.27); note=(.24,.31,.39); muted=(.58,.64,.68)
        page.draw_rect((42,82,467,453),color=ink,width=5)
        page.draw_rect((52,92,457,443),color=muted,width=1)
        for a,b in [((247,91),(247,233)),((247,285),(247,443)),
                    ((53,265),(193,265)),((245,265),(457,265)),
                    ((350,266),(350,319)),((350,370),(350,443))]:
            page.draw_line(a,b,color=ink,width=4)
        for a,b in [((30,30),(430,30)),((30,22),(30,74)),((430,22),(430,74)),
                    ((500,80),(500,380)),((478,80),(510,80)),((478,380),(510,380))]:
            page.draw_line(a,b,color=note,width=1)
        for x,y in [(30,30),(430,30),(500,80),(500,380)]:
            page.draw_line((x-3,y+4),(x+3,y-4),color=note,width=1)
        for point,text,size in [((192,23),"4000 mm",12),((514,240),"3000 mm",12),
            ((94,176),"Living",16),((302,176),"Studio",16),((98,355),"Entry",16),
            ((271,357),"Hall",14),((377,357),"Study",14),
            ((45,495),"SYNTHETIC SCAN / REFERENCE STUDY",14),
            ((45,519),"Known dimensions shown for ruler demonstration only.",11)]:
            page.insert_text(point,text,color=note,fontsize=size)
        raster=page.get_pixmap(alpha=False).tobytes("png")
    with fitz.open() as pdf:
        sheet=pdf.new_page(width=800,height=600)
        sheet.insert_image(sheet.rect,stream=raster)
        return pdf.tobytes(deflate=True)


def main():
    checkout=Path(__file__).resolve().parents[1]
    chrome,out=[Path(p).resolve() for p in sys.argv[1:]]
    if out.is_relative_to(checkout):raise ValueError("Keep evidence outside the checkout.")
    out.mkdir(parents=True,exist_ok=False)
    pdf=out/'synthetic-scan.pdf'
    pdf.write_bytes(synthetic_scan())
    with TemporaryDirectory() as tmp,(out/'server.log').open('w') as log:
        store=Path(tmp)/'projects';store.mkdir(mode=0o700)
        launch=[sys.executable,'-B',str(checkout/'archi/app.py'),'--port','0','--data',str(store),'--enable-scan-ruler']
        proc=subprocess.Popen(launch,stdout=subprocess.PIPE,stderr=log,text=True)
        try:
            line=proc.stdout.readline().strip()
            assert line.startswith("Studio CAD at http://127.0.0.1:"),line
            starting=snapshot(store)
            inspect_browser(line.split()[-1],str(chrome),pdf,out)
            assert snapshot(store)==starting
        finally:
            proc.terminate()
            try:proc.wait(timeout=15)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
            proc.stdout.close()

if __name__ == '__main__':
    main()
