"""Actual browser path from an annotated PNG crop to editable IFC4 and a saved revision."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading

from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"archi"))
import app
from raster_pair_crop_fixture import fixture,C,G,SOURCE_G
from test_ifc_partition_pair_import import IfcPartitionPairImport as IfcReader


def check(browser,width,output):
    touch=width==390
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        store=Path(tmp)
        server=stack.enter_context(app.Server(("127.0.0.1",0),app.Handler))
        server.data=store
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        stack.callback(thread.join);stack.callback(server.shutdown)
        origin=f"http://127.0.0.1:{server.server_port}"
        ctx=browser.new_context(viewport={"width":width,"height":844 if touch else 940},is_mobile=touch,has_touch=touch)
        stack.callback(ctx.close)
        p=ctx.new_page()
        p.set_default_timeout(45000)
        cross=[];errors=[]
        p.on("pageerror",lambda error:errors.append(str(error)))
        p.on("request",lambda req:cross.append(req.url) if not req.url.startswith(origin+"/") else None)
        def act(selector):
            c=p.locator(selector)
            c.tap() if touch else c.click()
        def read(route):
            r=ctx.request.get(origin+route)
            assert r.status==200,(route,r.status)
            return r.body()
        p.add_init_script("""window.renderedArchiDoorIds=[];
          const draw=CanvasRenderingContext2D.prototype.fillText;
          CanvasRenderingContext2D.prototype.fillText=function(value,...where){
            if(this.canvas.id==="raster-bim-overlay"&&/^D0[12]$/.test(value))
              renderedArchiDoorIds.push(value);
            return draw.call(this,value,...where);
          };""")
        p.goto(origin,wait_until="networkidle")
        act("#raster-bim-panel > summary")
        p.locator("#raster-bim-profile").select_option("pair")
        png=fixture()
        p.locator("#raster-bim-file").set_input_files({"name":"synthetic-floor-plan.png","mimeType":"image/png","buffer":png})
        with p.expect_response(origin+"/api/raster-bim-pair/inspect") as refused:
            act("#raster-bim-inspect")
        assert refused.value.status==422
        act("#raster-bim-crop-controls > summary")
        act("#raster-bim-crop-preview-button")
        canvas=p.locator("#raster-bim-crop-source")
        expect(canvas).to_be_visible()
        def select():
            box=canvas.bounding_box()
            for px,py in ((235,203),(31,39)):
                position={"x":box["width"]*px/280,"y":box["height"]*py/240}
                canvas.tap(position=position) if touch else canvas.click(position=position)
            for side,v in zip(("left","top","right","bottom"),C):
                expect(p.locator("#raster-bim-crop-"+side)).to_have_value(str(v))
        select()
        # Switching profiles must discard both current selection and the preview.
        p.locator("#raster-bim-profile").select_option("single")
        expect(canvas).to_be_hidden()
        expect(p.locator("#raster-bim-crop-left")).to_have_value("")
        p.locator("#raster-bim-profile").select_option("pair")
        act("#raster-bim-crop-preview-button")
        expect(canvas).to_be_visible()
        select()
        crop_help=p.locator("#raster-bim-crop-help")
        right=p.locator("#raster-bim-crop-right")
        right.fill("236")
        expect(crop_help).to_contain_text("31, 39, 236, 203")
        expect(crop_help).not_to_contain_text("31, 39, 235, 203")
        right.fill("")
        expect(crop_help).to_contain_text("Enter four valid pixel bounds")
        right.fill("235")
        with p.expect_response(origin+"/api/raster-bim-pair/inspect") as result:
            act("#raster-bim-inspect")
        assert result.value.status==200
        evidence=result.value.json()
        assert not evidence["measured"] and not evidence["committed"] and "model" not in evidence
        assert evidence["source_sha256"]==sha256(png).hexdigest()
        assert evidence["reviewed_crop"]["crop_px"]==C and evidence["gaps_px"]==G
        expect(p.locator("#raster-bim-overlay")).to_be_visible()
        expect(p.locator("#raster-bim-overlay")).to_have_attribute("data-gap",",".join(map(str,SOURCE_G[0]))
        )
        expect(p.locator("#raster-bim-overlay")).to_have_attribute("data-second-gap",",".join(map(str,SOURCE_G[1])))
        expect(p.get_by_role("img",name="Original image with observed shell, partition traces, and two labeled doorway gaps D01 and D02")).to_be_visible()
        assert p.evaluate("window.renderedArchiDoorIds")==["D01","D02"]
        first=p.get_by_role("checkbox",name="Confirm doorway D01, horizontal partition, image x 91–110, y 99–105 pixels.")
        second=p.get_by_role("checkbox",name="Confirm doorway D02, vertical partition, image x 197–203, y 116–137 pixels.")
        aria=p.locator("#raster-bim-evidence").aria_snapshot()
        assert 0<=aria.find("D01, horizontal")<aria.find("D02, vertical")<aria.find("Review calibrated BIM")
        expect(p.locator("#raster-bim-status")).to_contain_text("has not been measured or saved")
        assert not list(store.iterdir())

        p.locator("#raster-bim-width").fill("9000")
        p.locator("#raster-bim-depth").fill("7100")
        if touch:
            first.tap()
        else:
            p.locator("#raster-bim-vertical > summary").focus()
            p.keyboard.press("Tab")
            expect(first).to_be_focused()
            p.keyboard.press("Space")
        expect(first).to_be_checked()
        expect(second).not_to_be_checked()
        act("#raster-bim-review")
        expect(p.locator("#raster-bim-status")).to_contain_text("Confirm each")
        expect(p.locator("#raster-bim-reviewed")).to_be_hidden()
        if touch:
            second.tap()
        else:
            first.focus()
            p.keyboard.press("Tab")
            expect(second).to_be_focused()
            p.keyboard.press("Space")
            p.keyboard.press("Tab")
            expect(p.locator("#raster-bim-review")).to_be_focused()
        expect(second).to_be_checked()
        with p.expect_response(origin+"/api/raster-bim-pair/review") as refused:
            act("#raster-bim-review")
        assert refused.value.status==422
        expect(p.locator("#raster-bim-status")).to_contain_text("different scales")
        expect(p.locator("#raster-bim-reviewed")).to_be_hidden()
        assert not list(store.iterdir())
        p.locator("#raster-bim-depth").fill("7000")
        with p.expect_response(origin+"/api/raster-bim-pair/review") as review:
            act("#raster-bim-review")
        assert review.value.status==200
        expect(p.locator("#raster-bim-dimensions")).to_contain_text("both axes 50 mm per pixel")
        assert not list(store.iterdir())
        p.locator("#raster-bim-depth").fill("7001")
        expect(p.locator("#raster-bim-reviewed")).to_be_hidden()
        p.locator("#raster-bim-depth").fill("7000")
        with p.expect_response(origin+"/api/raster-bim-pair/review"):
            act("#raster-bim-review")
        expect(p.locator("#raster-bim-reviewed")).to_be_visible()
        p.locator("#raster-bim-overlay").scroll_into_view_if_needed()
        p.screenshot(path=output/f"{width}-pixel-evidence.png")
        assert not list(store.iterdir())

        with p.expect_response(origin+"/api/projects/from-raster-bim-pair-review") as created:
            act("#raster-bim-create")
        assert created.value.status==201
        r1=created.value.json()
        assert (r1["revision"],r1["source"]["kind"],r1["policy"]["exterior_locked"])==(1,"raster",True)
        assert r1["source"]["raster_bim"]["reviewed_crop"]==evidence["reviewed_crop"]
        assert r1["model"]["partitions"][1]["doorway"]["center"]==3325
        pid=r1["id"]; at="/api/projects/"+pid
        expect(p.locator("#revision")).to_contain_text("1")
        old={s:read(at+s) for s in ("/export/step?revision=1","/drawings/orthogonal/A101.pdf?revision=1",
                                    "/export/ifc?revision=1")}
        raw1=old["/export/ifc?revision=1"]
        f,walls1,open1=IfcReader.readback(raw1)
        assert f.schema=="IFC4" and {"P01","P02"}==set(walls1) and {"D01","D02"}==set(open1)
        act("#partition-tools > summary")
        p.locator("#partition-mode").select_option("move")
        p.locator("#partition-choice").select_option("P02")
        p.locator("#partition-shift").fill("125")
        with p.expect_response(origin+at+"/partitions/P02/doorway") as edit:
            act("#partition-apply")
        assert edit.value.status==201
        r2=edit.value.json()
        assert r2["revision"]==2 and r2["source"]==r1["source"]
        assert r2["policy"]["exterior_locked"] and r2["model"]["partitions"][1]["doorway"]["center"]==3450
        expect(p.locator("#revision")).to_contain_text("2")
        page=p.url
        p.close()
        p=ctx.new_page()
        p.goto(page,wait_until="networkidle")
        expect(p.locator("#revision")).to_contain_text("2")
        assert int(p.locator("#revision").inner_text().split()[-1])==2
        p.screenshot(path=output/f"{width}-saved-native.png")
        assert r2["model"]["partitions"][1]["doorway"]["id"]=="D02"
        for s,prior in old.items():
            now=read(at+s)
            assert prior.split(b"DATA;\n",1)[1]==now.split(b"DATA;\n",1)[1] if "ifc" in s else prior==now
        raw2=read(at+"/export/ifc?revision=2")
        if width==1440:
            (output/"Synthetic Top-down Plan.png").write_bytes(png)
            (output/"Archi Raster Source R1.ifc").write_bytes(raw1)
            (output/"Archi Raster Doorway Edited R2.ifc").write_bytes(raw2)
        _,walls2,open2=IfcReader.readback(raw2)
        assert walls2["P02"].GlobalId==walls1["P02"].GlobalId
        assert open2["D02"].RelatedOpeningElement.GlobalId==open1["D02"].RelatedOpeningElement.GlobalId
        assert open2["D02"].RelatingBuildingElement.GlobalId==walls2["P02"].GlobalId
        p=ctx.new_page()
        p.goto(origin,wait_until="networkidle")
        p.locator("#pdf-file").set_input_files({"name":"native-raster-bim-r2.ifc","mimeType":"application/octet-stream","buffer":raw2})
        with p.expect_response(origin+"/api/projects") as imported:
            act("#upload-button")
        assert imported.value.status==201
        roundtrip=imported.value.json()
        assert roundtrip["id"]!=pid and roundtrip["source"]["kind"]=="ifc"
        assert roundtrip["model"]["partitions"][1]["doorway"]["center"]==3450
        assert roundtrip["source"]["ifc"]["partition_global_ids"]["P02"]==walls2["P02"].GlobalId
        assert not cross and not errors,(cross,errors)
        print(f"PASS {width}: named canvas marks and matching ordered accessible controls, dual confirmation, calibrated create, typed edit/reopen, IFC re-import; archives intact.")


if __name__=="__main__":
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--chromium",type=Path,required=True)
    arg.add_argument("--out",type=Path,required=True)
    a=arg.parse_args();out=a.out.resolve()
    assert not out.is_relative_to(ROOT)
    out.mkdir(parents=True)
    with sync_playwright() as p:
        br=p.chromium.launch(executable_path=str(a.chromium.resolve(strict=True)),headless=True,
                             args=["--disable-dev-shm-usage"])
        try:
            for width in (1440,390):check(br,width,out)
        finally:br.close()
