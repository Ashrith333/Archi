"""Real local browser CSV and STEP download acceptance, synthetic PDF only."""
import argparse
from contextlib import contextmanager
import csv
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from opening_csv import HEADER
from sample_drawing import sample

def hash_bytes(data):
    return sha256(data).hexdigest()

def store_bytes(where):
    return {str(p.relative_to(where)): hash_bytes(p.read_bytes()) for p in where.rglob('*') if p.is_file()}

@contextmanager
def serve(checkout, store, log):
    app=checkout/'archi/app.py'
    cmd=[sys.executable,'-B',str(app),'--port','0','--data',str(store),'--enable-openings-csv']
    with log.open('w') as err:
        proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=err,text=True)
        try:
            line=proc.stdout.readline().strip()
            assert line.startswith('Studio CAD at http://127.0.0.1:'),line
            yield line.split()[-1]
        finally:
            proc.terminate()
            try: proc.wait(timeout=15)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            proc.stdout.close()

def validate_csv(data, pid, revision):
    stream=StringIO(data.decode('utf-8'),newline='')
    reader=csv.DictReader(stream,strict=True)
    assert tuple(reader.fieldnames)==HEADER
    rows={r['mark']:r for r in reader}
    assert set(rows)=={'D01','W01'} and len(data.splitlines())==3
    for row in rows.values():
        assert row['project_ref']=='project_'+pid and row['revision']==str(revision)
        assert row['source_kind']=='pdf'
    door,window=rows['D01'],rows['W01']
    assert door['host_wall']=='south' and door['station_datum']=='west_to_east'
    assert isinstance(door['center_mm'],str)
    assert list(map(Decimal,(door['center_mm'],door['jamb_min_mm'],door['jamb_max_mm'])))==(
        [1750,1325,2175] if revision==1 else [2050,1625,2475])
    assert list(map(Decimal,(door['width_mm'],door['base_above_ffl_mm'],door['head_above_ffl_mm'])))==[850,0,2050]
    assert window['host_wall']=='east' and window['station_datum']=='south_to_north'
    assert list(map(Decimal,(window['center_mm'],window['jamb_min_mm'],window['jamb_max_mm'],
                         window['width_mm'],window['base_above_ffl_mm'],window['head_above_ffl_mm'])))==[2200,1575,2825,1250,910,1960]

def check(browser, checkout, out, width):
    out.mkdir(mode=0o700)
    mobile=width==390
    receipt=dict(width=width,touch=mobile,bytes={},passed=False)
    with TemporaryDirectory() as t:
        store=Path(t)/'projects';store.mkdir(mode=0o700)
        with serve(checkout,store,out/'server.log') as origin:
            ctx=browser.new_context(viewport={'width':width,'height':844 if mobile else 900},
                                    is_mobile=mobile,has_touch=mobile,accept_downloads=True,
                                    service_workers='block')
            page=ctx.new_page(); page.set_default_timeout(90000)
            errors=[]; posts=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('request',lambda req:posts.append(req.url) if req.method=='POST' else None)
            def button(selector):
                node=page.locator(selector)
                if mobile:node.tap()
                else:node.click()
            def revision(n):
                expect(page.locator('#revision')).to_have_attribute('data-revision',str(n))
                expect(page.locator('#open-export')).to_be_enabled()
            def downloads(rev,label):
                if not page.locator('#export-panel').is_visible():button('#open-export')
                for ext,route in [('csv','openings-csv'),('step','step')]:
                    selector='#export-'+route
                    href=f'/api/projects/{pid}/export/{route}?revision={rev}'
                    expect(page.locator(selector)).to_have_attribute('href',href)
                    with page.expect_download() as event:button(selector)
                    file=event.value; raw=file.path().read_bytes()
                    assert file.failure() is None and file.url==origin+href,(file.url,href)
                    assert file.suggested_filename==(f'archi-r{rev}-exterior-openings.csv' if ext=='csv' else f'archi-r{rev}.step')
                    if ext=='csv':validate_csv(raw,pid,rev)
                    else:assert raw.startswith(b'ISO-10303-21;')
                    name=f'{label}.{ext}'
                    (out/name).write_bytes(raw);receipt['bytes'][name]=hash_bytes(raw)
            try:
                page.goto(origin+'/')
                initial=page.evaluate('()=>[innerWidth,document.documentElement.scrollWidth,navigator.maxTouchPoints]')
                assert initial[0]==initial[1]==width and bool(initial[2])==mobile
                page.locator('#pdf-file').set_input_files(dict(name='synthetic-workshop.pdf',mimeType='application/pdf',buffer=sample()))
                with page.expect_response(origin+'/api/projects') as imported:button('#upload-button')
                assert imported.value.status==201,imported.value.text()
                pid=imported.value.json()['id']
                receipt['id']=pid
                revision(1); old=store_bytes(store); downloads(1,'R1-before'); assert store_bytes(store)==old
                page.locator('#instruction').fill('Move D01 300 mm east')
                button('#plan-edit');expect(page.locator('#chat-save')).to_be_enabled()
                assert store_bytes(store)==old
                button('#chat-save');revision(2)
                latest=store_bytes(store)
                downloads(2,'R2')
                button('#open-history');button('[data-open-revision="1"]');revision(1)
                downloads(1,'R1-after')
                for ext in ('csv','step'):
                    assert (out/f'R1-before.{ext}').read_bytes()==(out/f'R1-after.{ext}').read_bytes()
                    assert (out/f'R1-before.{ext}').read_bytes()!=(out/f'R2.{ext}').read_bytes()
                assert store_bytes(store)==latest and not errors,errors
                assert [p.removeprefix(origin) for p in posts]==[
                    '/api/projects',f'/api/projects/{pid}/chat/propose',f'/api/projects/{pid}/chat/apply']
                page.locator('#export-openings-csv').scroll_into_view_if_needed()
                page.screenshot(path=out/'archived-export.png')
                receipt['passed']=True
                print('PASS exact archived and current browser CSV/STEP pair',width,flush=True)
            except Exception:
                page.screenshot(path=out/'failure.png')
                raise
            finally:
                (out/'results.json').write_text(json.dumps(receipt,indent=2)+'\n')
                ctx.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();checkout=Path(__file__).resolve().parents[1]
    assert __debug__ and not args.out.resolve().is_relative_to(checkout)
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
    expect.set_options(timeout=90000)
    with sync_playwright() as pw:
        path=str(args.chromium.resolve(strict=True))
        browser=pw.chromium.launch(executable_path=path)
        try:
            for width in (1440,390):
                check(browser,checkout,out/('desktop' if width==1440 else 'touch'),width)
        finally:browser.close()
