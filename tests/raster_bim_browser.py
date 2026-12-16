"""Actual browser path from a synthetic PNG to editable IFC4 and a saved revision."""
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
from raster_bim_fixture import image_bytes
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
        p.goto(origin,wait_until="networkidle")
        act("#raster-bim-panel > summary")
        png=image_bytes()
        p.locator("#raster-bim-file").set_input_files({"name":"synthetic-floor-plan.png","mimeType":"image/png","buffer":png})
        with p.expect_response(origin+"/api/raster-bim/inspect") as result:
            act("#raster-bim-inspect")
        assert result.value.status==200
        evidence=result.value.json()
        assert not evidence["measured"] and not evidence["committed"] and "model" not in evidence
        assert evidence["source_sha256"]==sha256(png).hexdigest()
        expect(p.locator("#raster-bim-overlay")).to_be_visible()
        expect(p.locator("#raster-bim-overlay")).to_have_attribute("data-gap","206,135,244,141")
        expect(p.locator("#raster-bim-status")).to_contain_text("has not been measured or saved")
        assert not list(store.iterdir())

        p.locator("#raster-bim-width").fill("10000")
        p.locator("#raster-bim-depth").fill("7100")
        p.locator("#raster-bim-confirm").check()
        with p.expect_response(origin+"/api/raster-bim/review") as refused:
            act("#raster-bim-review")
        assert refused.value.status==422
        expect(p.locator("#raster-bim-status")).to_contain_text("different scales")
        expect(p.locator("#raster-bim-reviewed")).to_be_hidden()
        assert not list(store.iterdir())
        p.locator("#raster-bim-depth").fill("7000")
        with p.expect_response(origin+"/api/raster-bim/review") as review:
            act("#raster-bim-review")
        assert review.value.status==200
        expect(p.locator("#raster-bim-dimensions")).to_contain_text("both axes 25 mm per pixel")
        assert not list(store.iterdir())
        p.locator("#raster-bim-depth").fill("7001")
        expect(p.locator("#raster-bim-reviewed")).to_be_hidden()
        p.locator("#raster-bim-depth").fill("7000")
        with p.expect_response(origin+"/api/raster-bim/review"):
            act("#raster-bim-review")
        expect(p.locator("#raster-bim-reviewed")).to_be_visible()
        p.locator("#raster-bim-overlay").scroll_into_view_if_needed()
        p.screenshot(path=output/f"{width}-pixel-evidence.png")
        assert not list(store.iterdir())

        with p.expect_response(origin+"/api/projects/from-raster-bim-review") as created:
            act("#raster-bim-create")
        assert created.value.status==201
        r1=created.value.json()
        assert (r1["revision"],r1["source"]["kind"],r1["policy"]["exterior_locked"])==(1,"raster",True)
        assert r1["model"]["partitions"][0]["doorway"]["center"]==5025
        pid=r1["id"]; at="/api/projects/"+pid
        expect(p.locator("#revision")).to_contain_text("1")
        old={s:read(at+s) for s in ("/export/step?revision=1","/drawings/orthogonal/A101.pdf?revision=1",
                                    "/export/ifc?revision=1")}
        raw1=old["/export/ifc?revision=1"]
        f,walls1,open1=IfcReader.readback(raw1)
        assert f.schema=="IFC4" and {"P01"}==set(walls1) and {"D01"}==set(open1)
        act("#partition-tools > summary")
        p.locator("#partition-mode").select_option("move")
        p.locator("#partition-choice").select_option("P01")
        p.locator("#partition-shift").fill("125")
        with p.expect_response(origin+at+"/partitions/P01/doorway") as edit:
            act("#partition-apply")
        assert edit.value.status==201
        r2=edit.value.json()
        assert r2["revision"]==2 and r2["source"]==r1["source"]
        assert r2["policy"]["exterior_locked"] and r2["model"]["partitions"][0]["doorway"]["center"]==5150
        expect(p.locator("#revision")).to_contain_text("2")
        page=p.url
        p.close()
        p=ctx.new_page()
        p.goto(page,wait_until="networkidle")
        expect(p.locator("#revision")).to_contain_text("2")
        assert int(p.locator("#revision").inner_text().split()[-1])==2
        p.screenshot(path=output/f"{width}-saved-native.png")
        assert r2["model"]["partitions"][0]["doorway"]["id"]=="D01"
        for s,prior in old.items():
            now=read(at+s)
            assert prior.split(b"DATA;\n",1)[1]==now.split(b"DATA;\n",1)[1] if "ifc" in s else prior==now
        raw2=read(at+"/export/ifc?revision=2")
        if width==1440:
            (output/"Synthetic Top-down Plan.png").write_bytes(png)
            (output/"Archi Raster Source R1.ifc").write_bytes(raw1)
            (output/"Archi Raster Doorway Edited R2.ifc").write_bytes(raw2)
        _,walls2,open2=IfcReader.readback(raw2)
        assert walls2["P01"].GlobalId==walls1["P01"].GlobalId
        assert open2["D01"].RelatedOpeningElement.GlobalId==open1["D01"].RelatedOpeningElement.GlobalId
        assert open2["D01"].RelatingBuildingElement.GlobalId==walls2["P01"].GlobalId
        p=ctx.new_page()
        p.goto(origin,wait_until="networkidle")
        p.locator("#pdf-file").set_input_files({"name":"native-raster-bim-r2.ifc","mimeType":"application/octet-stream","buffer":raw2})
        with p.expect_response(origin+"/api/projects") as imported:
            act("#upload-button")
        assert imported.value.status==201
        roundtrip=imported.value.json()
        assert roundtrip["id"]!=pid and roundtrip["source"]["kind"]=="ifc"
        assert roundtrip["model"]["partitions"][0]["doorway"]["center"]==5150
        assert roundtrip["source"]["ifc"]["partition_global_ids"]["P01"]==walls2["P01"].GlobalId
        assert not cross and not errors,(cross,errors)
        print(f"PASS {width}: exact raster evidence, unequal axis refusal, calibrated review/create, typed edit/reopen and independent IFC re-import; archived bytes/data intact.")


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
