"""Desktop/touch: upload annotated PNG, inspect explicit region, review, edit and verify typed IFC."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import threading

from playwright.sync_api import expect,sync_playwright

import app
from test_raster_crop import CROP,sheet
from test_ifc_partition_pair_import import IfcPartitionPairImport as IfcReader

def check(browser,width,out):
    touch=width==390
    with TemporaryDirectory() as tmp,ExitStack() as stack:
        store=Path(tmp)
        server=stack.enter_context(app.Server(("127.0.0.1",0),app.Handler))
        server.data=store
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        stack.callback(thread.join);stack.callback(server.shutdown)
        origin=f"http://127.0.0.1:{server.server_port}"
        context=browser.new_context(viewport={"width":width,"height":900},is_mobile=touch,has_touch=touch)
        stack.callback(context.close)
        page=context.new_page()
        page.set_default_timeout(20000)
        errors=[];cross=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.on("request",lambda req:cross.append(req.url) if not req.url.startswith(origin+"/") else None)
        def act(sel):
            control=page.locator(sel)
            control.tap() if touch else control.click()
        def post(sel,route,status):
            with page.expect_response(origin+route) as response:
                act(sel)
            assert response.value.status==status,(response.value.status,response.value.text())
            return response.value.json()
        def read(path):
            r=context.request.get(origin+path)
            assert r.ok,(path,r.status)
            return r.body()
        img,pixels=sheet()
        page.goto(origin,wait_until="networkidle")
        act("#raster-bim-panel > summary")
        page.locator("#raster-bim-file").set_input_files({"name":"reviewed-region.png","mimeType":"image/png","buffer":img})
        inspect="/api/raster-bim/inspect"
        post("#raster-bim-inspect",inspect,422)
        act("#raster-bim-crop-controls > summary")
        source=page.locator("#raster-bim-crop-source")
        form=page.locator("#raster-bim-file")
        help_text=page.locator("#raster-bim-crop-help")
        def png_file(name,data=img):
            form.set_input_files({"name":name,"mimeType":"image/png","buffer":data})
        # An unrelated/non-PNG file never displays a screenshot-like preview.
        png_file("not-a-plan.png",b"JPEG"+b"x"*80)
        act("#raster-bim-crop-preview-button")
        expect(help_text).to_contain_text("Choose a simple supported PNG")
        expect(source).to_be_hidden()
        # Replacing the original during async decode must discard the old preview.
        page.evaluate("""() => {
          const decode=window.createImageBitmap;
          window.createImageBitmap=(...args)=>new Promise((resolve,reject)=>{
            window.releaseCropDecode=()=>decode(...args).then(resolve,reject);
          });
          window.restoreCropDecode=()=>{window.createImageBitmap=decode};
        }""")
        png_file("stale.png")
        act("#raster-bim-crop-preview-button")
        page.wait_for_function("() => typeof window.releaseCropDecode==='function'")
        png_file("reviewed-region.png")
        page.evaluate("""async () => {await window.releaseCropDecode();window.restoreCropDecode();
          await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));}""")
        expect(source).to_be_hidden()
        act("#raster-bim-crop-preview-button")
        expect(source).to_be_visible()
        expect(source).to_have_attribute("width","570")
        assert not list(store.iterdir())
        def point(x,y):
            box=source.bounding_box()
            raw=source.evaluate("c=>[c.width,c.height]")
            position={"x":x*box["width"]/raw[0],"y":y*box["height"]/raw[1]}
            source.tap(position=position) if touch else source.click(position=position)
        def bounds():
            return [page.get_by_label(side+" (px)",exact=True).input_value() for side in ("Left","Top","Right","Bottom")]
        point(CROP[2],CROP[3]) # reverse order also works
        expect(help_text).to_contain_text("First corner")
        act("#raster-bim-inspect")
        expect(page.locator("#raster-bim-status")).to_contain_text("Select the opposite corner")
        point(CROP[2]-3,CROP[3]-3)
        expect(help_text).to_contain_text("at least 30")
        assert bounds()==["","","",""]
        point(CROP[0],CROP[1])
        expect(help_text).to_contain_text("Selected region:")
        assert all(abs(int(b)-e)<=2 for b,e in zip(bounds(),CROP)),(bounds(),CROP)
        # Pixel precision remains available to keyboard users on all screen sizes.
        for side,bound in zip(("Left","Top","Right","Bottom"),CROP):
            page.get_by_label(side+" (px)",exact=True).fill(str(bound))
        source.scroll_into_view_if_needed()
        page.screenshot(path=out/(str(width)+"-before-inspection-selection.png"))
        evidence=post("#raster-bim-inspect",inspect,200)
        assert not evidence["committed"] and evidence["source_sha256"]==sha256(img).hexdigest()
        assert evidence["reviewed_crop"]["crop_pixels_sha256"]==sha256(pixels).hexdigest()
        canvas=page.locator("#raster-bim-overlay")
        expect(canvas).to_have_attribute("data-gap","249,167,287,173")
        expect(canvas).to_have_attribute("data-crop",",".join(map(str,CROP)))
        expect(canvas).to_have_attribute("width","570")
        expect(page.locator("#raster-bim-legend")).to_contain_text("Everything outside purple is excluded.")
        canvas.scroll_into_view_if_needed()
        page.screenshot(path=out/(str(width)+"-full-source-overlay.png"))
        page.locator("#raster-bim-width").fill("10000")
        page.locator("#raster-bim-depth").fill("7100")
        act("#raster-bim-confirm")
        review="/api/raster-bim/review"
        post("#raster-bim-review",review,422)
        page.locator("#raster-bim-depth").fill("7000")
        post("#raster-bim-review",review,200)
        expect(page.locator("#raster-bim-dimensions")).to_contain_text("both axes 25 mm per pixel")
        point(CROP[0]-1,CROP[1])
        expect(help_text).to_contain_text("First corner")
        expect(page.locator("#raster-bim-evidence")).to_be_hidden()
        expect(page.locator("#raster-bim-create")).to_be_disabled()
        assert not list(store.iterdir())
        point(CROP[2],CROP[3])
        for side,bound in zip(("Left","Top","Right","Bottom"),CROP):
            page.get_by_label(side+" (px)",exact=True).fill(str(bound))
        post("#raster-bim-inspect",inspect,200)
        act("#raster-bim-confirm")
        post("#raster-bim-review",review,200)
        one=post("#raster-bim-create","/api/projects/from-raster-bim-review",201)
        assert one["revision"]==1 and one["policy"]["exterior_locked"]
        assert one["source"]["sha256"]==sha256(img).hexdigest()
        assert one["source"]["raster_bim"]["reviewed_crop"]==evidence["reviewed_crop"]
        expect(page.locator("#revision")).to_contain_text("1")
        at="/api/projects/"+one["id"]
        r1_ifc=read(at+"/export/ifc?revision=1")
        r1_step=read(at+"/export/step?revision=1")
        act("#partition-tools > summary")
        page.locator("#partition-mode").select_option("move")
        page.locator("#partition-choice").select_option("P01")
        page.locator("#partition-shift").fill("125")
        two=post("#partition-apply",at+"/partitions/P01/doorway",201)
        assert two["revision"]==2 and two["source"]==one["source"]
        assert two["model"]["partitions"][0]["doorway"]["center"]==5150
        expect(page.locator("#revision")).to_contain_text("2")
        page.reload(wait_until="networkidle")
        expect(page.locator("#revision")).to_contain_text("2")
        assert read(at+"/export/step?revision=1")==r1_step
        assert read(at+"/export/ifc?revision=1").split(b"DATA;",1)[1]==r1_ifc.split(b"DATA;",1)[1]
        r2_ifc=read(at+"/export/ifc?revision=2")
        f,walls,openings=IfcReader.readback(r2_ifc)
        assert f.schema=="IFC4" and set(walls)=={"P01"} and set(openings)=={"D01"}
        assert openings["D01"].RelatingBuildingElement.GlobalId==walls["P01"].GlobalId
        page.goto(origin,wait_until="networkidle")
        page.locator("#pdf-file").set_input_files({"name":"edited.ifc","mimeType":"application/octet-stream","buffer":r2_ifc})
        three=post("#upload-button","/api/projects",201)
        assert three["id"]!=one["id"] and three["model"]["partitions"]==two["model"]["partitions"]
        assert not errors and not cross,(errors,cross)
        (out/(str(width)+"-edited.ifc")).write_bytes(r2_ifc)
        print(f"PASS {width} {'touch' if touch else 'mouse'}: pointer crop, async stale refusal, recalibration, revisions, IFC export/reimport",flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    assert not args.out.resolve().is_relative_to(Path(__file__).resolve().parents[1])
    args.out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=str(args.chromium.resolve(strict=True)),args=["--disable-dev-shm-usage"])
        try:
            for width in (1440,390):check(browser,width,args.out)
        finally:browser.close()
