"""Synthetic localhost desktop and touch proof for separately approved partial STEP."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json

from OCP.BRepCheck import BRepCheck_Analyzer
from playwright.sync_api import expect, sync_playwright

from test_dxf import read_step, cad_box, intersections, mm3
from test_measured_l_experimental import call
from test_measured_l_hosted_review import source, enc, MeasuredLHostedReview
from test_measured_l_v2_experimental import V2, snapshot


def check(browser,width,out):
    touch=width==390
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        store=root/"vault"
        helper=MeasuredLHostedReview()
        proc,origin=helper.process(store)
        try:
            def request(path,data=None,status=200):
                result=call(origin,V2+path,data)
                assert result[0]==status,result[:2]
                return result[1]
            def project(raw):
                dxf={"dxf_base64":enc(raw),"outer_index":1,"inner_index":2,"height":2800,"slab":175}
                ticket=json.loads(request("/review-dxf",dxf))["ticket"]
                return "/p/"+json.loads(request("/create",{"dxf":dxf,"ticket":ticket},201))["id"]
            raw=source()
            competing=source("junction")
            valid,junction=project(raw),project(competing)
            archive=snapshot(store)
            original=request(valid+"/r/1/step")
            context=browser.new_context(viewport={"width":width,"height":900},is_mobile=touch,has_touch=touch,
                                        accept_downloads=True)
            page=context.new_page()
            errors=[]; external=[]; requests=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.on("request",lambda req:external.append(req.url) if not req.url.startswith(origin+"/") else requests.append(req.url))
            get=page.locator
            def tap(k):
                (get(k).tap if touch else get(k).click)()
            def opened(path):
                page.goto(origin+V2+"/workspace"+path)
                expect(get("#state")).to_contain_text("Revision 1")
                tap("#hosted-partial summary")
            def upload(data):
                get("#hosted-file").set_input_files({"name":"fixture.dxf","mimeType":"application/dxf","buffer":data})
                tap("#hosted-inspect")
            def fill():
                get("#hosted-first").select_option("4")
                get("#hosted-second").select_option("3")
                get("#hosted-height").fill("2700")
                get("#hosted-door-height").fill("2100")
            opened(valid)
            upload(competing)
            expect(get("#hosted-status")).to_contain_text("exact reviewed geometry-only DXF")
            expect(get("#hosted-picks")).to_be_hidden()
            upload(raw)
            expect(get("#hosted-picks")).to_be_visible()
            expect(get("#hosted-first option[value='3']")).to_contain_text("#3 · PARTITIONS")
            fill()
            tap("#hosted-review")
            expect(get("#hosted-summary")).to_contain_text("950 × 2100")
            expect(get("#hosted-unresolved")).to_contain_text("#5")
            expect(get("#hosted-download")).to_be_disabled()
            tap("#hosted-approve")
            expect(get("#hosted-download")).to_be_enabled()
            get("#hosted-height").fill("2699")
            expect(get("#hosted-result")).to_be_hidden()
            get("#hosted-height").fill("2700")
            tap("#hosted-review")
            expect(get("#hosted-result")).to_be_visible()
            upload(competing)
            expect(get("#hosted-result")).to_be_hidden()
            expect(get("#hosted-status")).to_contain_text("exact reviewed geometry-only DXF")
            assert sum(x.endswith("/hosted-partial/step") for x in requests)==0
            upload(raw)
            expect(get("#hosted-picks")).to_be_visible()
            fill()
            tap("#hosted-review")
            expect(get("#hosted-result")).to_be_visible()
            assert get("#hosted-pieces rect").count()==2
            assert get("#hosted-gap").get_attribute("width")=="950"
            assert page.evaluate("() => document.documentElement.scrollWidth === innerWidth")
            get("#hosted-result").scroll_into_view_if_needed()
            page.screenshot(path=out/f"{width}-partial-review.png")
            tap("#hosted-approve")
            with page.expect_download() as event:
                tap("#hosted-download")
            download=event.value
            assert download.suggested_filename=="measured-l-partial-hosted-preview.step"
            dest=out/f"{width}-partial-preview.step"
            download.save_as(dest)
            expect(get("#hosted-status")).to_contain_text("No revision was saved")
            expect(get("#hosted-result")).to_be_hidden()
            parent=read_step(original,root)
            solids=read_step(dest.read_bytes(),root)
            assert (len(parent),len(solids))==(2,3)
            assert all(BRepCheck_Analyzer(item,True).IsValid() for item in solids)
            for existing in parent:
                assert sum(abs(intersections(item,existing)-mm3(existing))<1 for item in solids)==1
            for sample,occupied in ((cad_box(7250,3530,100,8100,3670,2000),False),
                                    (cad_box(7250,3530,2200,8100,3670,2650),True),
                                    (cad_box(1800,6010,100,2500,6140,2000),False)):
                assert abs(sum(intersections(item,sample) for item in solids)-(mm3(sample) if occupied else 0))<1
            assert request(valid+"/r/1/step")==original
            opened(junction)
            upload(competing)
            expect(get("#hosted-picks")).to_be_visible()
            fill()
            tap("#hosted-review")
            expect(get("#hosted-status")).to_contain_text("touches or crosses")
            expect(get("#hosted-result")).to_be_hidden()
            assert snapshot(store)==archive
            opened(valid)
            upload(raw)
            expect(get("#hosted-picks")).to_be_visible()
            fill()
            tap("#hosted-review")
            expect(get("#hosted-result")).to_be_visible()
            tap("#hosted-approve")
            update={"revision":1,"partition":{"axis":"x","start_mm":430,"end_mm":1980,
                    "centerline_mm":500,"thickness_mm":120,"height_mm":2300}}
            ticket=json.loads(request(valid+"/interior/propose",update))["ticket"]
            request(valid+"/interior/apply",{**update,"ticket":ticket},201)
            r2=snapshot(store)
            blocked=[]
            page.on("download",lambda d:blocked.append(d.suggested_filename))
            with page.expect_response(origin+V2+valid+"/hosted-partial/step") as refused:
                tap("#hosted-download")
            assert refused.value.status==409
            expect(get("#hosted-status")).to_contain_text("only available at the sealed R1 head")
            expect(get("#hosted-result")).to_be_hidden()
            page.reload()
            expect(get("#state")).to_contain_text("Revision 2")
            expect(get("#hosted-partial")).to_be_hidden()
            assert not blocked
            assert snapshot(store)==r2 and request(valid+"/r/1/step")==original
            assert not errors and not external,(errors,external)
            print(f"PASS {width} {'touch' if touch else 'mouse'}: exact DXF, explicit approval, stale control, junction refusal, unchanged archive and independent STEP {sha256(dest.read_bytes()).hexdigest()}")
            context.close()
        finally:
            helper.stop(proc)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--chromium",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=str(args.chromium),args=["--disable-dev-shm-usage"])
        try:
            for width in (1440,390):check(browser,width,args.out)
        finally:
            browser.close()
