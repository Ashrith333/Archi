"""Real desktop/touch IFC4 download, reopened independently; optional native dependencies required."""
import hashlib
import json
import os
from pathlib import Path
import sys

import ifcopenshell
from ifcopenshell.util.placement import get_local_placement
from ifcopenshell.util.unit import calculate_unit_scale
from playwright.sync_api import expect, sync_playwright

from test_marked_stack_http import MarkedStackHTTP as Harness, files, packet
from test_ifc import settings, read_brep, volume
import cadquery as cq
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT

PATH = "/api/download-marked-stack-ifc"


def reopened(path):
    f = ifcopenshell.open(str(path))
    assert f.schema == "IFC4" and calculate_unit_scale(f) == .001
    rels = sorted(f.by_type("IfcRelContainedInSpatialStructure"),
                  key=lambda row: row.RelatingStructure.Elevation)
    assert len(rels) == 5 and len(f.by_type("IfcSlab")) == 5
    assert not f.by_type("IfcWall") and not f.by_type("IfcColumn")
    cut, = f.by_type("IfcRelVoidsElement")
    assert cut.RelatingBuildingElement == rels[1].RelatedElements[0]
    assert cut.RelatedOpeningElement == f.by_type("IfcOpeningElement")[0]
    tops, thicknesses = (0,2845,5875,9080,12010), (172.5,197,205.5,212,187)
    for i,(rel,top,t) in enumerate(zip(rels,tops,thicknesses)):
        storey=rel.RelatingStructure
        slab,=rel.RelatedElements
        assert storey.is_a("IfcBuildingStorey") and storey.Elevation==top
        assert slab.is_a("IfcSlab") and get_local_placement(slab.ObjectPlacement)[2,3]==top-t
        brep=read_brep(slab,settings())
        shape=cq.Shape.cast(brep)
        bb=shape.BoundingBox()
        assert len(shape.Solids())==1 and shape.isValid()
        got=(bb.xmin,bb.ymin,bb.zmin,bb.xmax,bb.ymax,bb.zmax)
        wanted=(0,0,top-t,8839.2,7924.8,top)
        assert max(abs(a-b) for a,b in zip(got,wanted))<.0001,(got,wanted)
        net=(8839.2*7924.8-(1778*2209.8 if i==1 else 0))*t
        assert abs(volume(brep)-net)<.05
        for x,y,void in ((5791.2,2222.5,i==1),(1694,5188,False)):
            s=BRepClass3d_SolidClassifier(brep,gp_Pnt(x,y,top-t/2),1e-5)
            assert s.State()==(TopAbs_OUT if void else TopAbs_IN)


def view(browser,origin,touch,out):
    vp=390 if touch else 1440
    context=browser.new_context(viewport={"width":vp,"height":900},has_touch=touch,
                                is_mobile=touch,accept_downloads=True)
    page=context.new_page()
    E=page.locator
    hit=lambda selector: E(selector).tap() if touch else E(selector).click()
    pdf,manifest=files()
    wrong_pdf,wrong_manifest=files(footprint_defect="absent")
    errors=[]; downloaded=[]; requests=[]
    page.on("download",lambda d:downloaded.append(d))
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:requests.append((r.method,r.url)))
    def load(p,m):
        E("#stack-pdf").set_input_files({"name":"sample.pdf","mimeType":"application/pdf","buffer":p})
        E("#stack-manifest").set_input_files({"name":"review.json","mimeType":"application/json","buffer":m})
    def review(code):
        with page.expect_response(origin+"/api/review-marked-stack") as event:
            hit("#stack-review")
        assert event.value.status==code
    try:
        page.goto(origin+"/")
        hit('a[href="/review-marked-stack"]')
        load(wrong_pdf,wrong_manifest)
        review(422)
        expect(E("#stack-result")).to_be_hidden()
        expect(E("#stack-download")).to_be_disabled()
        assert not downloaded and not any(url.endswith(PATH) for _,url in requests)
        denied=context.request.post(origin+PATH,data=packet(wrong_pdf,wrong_manifest),
            headers={"Content-Type":"application/octet-stream","X-Archi-Confirm":"five-level-slab-ifc4"})
        assert denied.status==422 and "content-disposition" not in denied.headers
        load(pdf,manifest);review(200)
        expect(E("#stack-download")).to_be_enabled()
        assert not downloaded and not any(url.endswith(PATH) for _,url in requests)
        with page.expect_response(origin+PATH,timeout=25000) as r,page.expect_download(timeout=25000) as event:
            hit("#stack-download")
        reply=r.value
        assert reply.ok and reply.request.method=="POST"
        assert reply.request.headers["x-archi-confirm"]=="five-level-slab-ifc4"
        assert reply.headers["cache-control"]=="no-store"
        assert reply.headers["x-archi-pdf-sha256"]==hashlib.sha256(pdf).hexdigest()
        assert reply.headers["x-archi-manifest-sha256"]==hashlib.sha256(manifest).hexdigest()
        assert event.value.suggested_filename=="archi-five-level-slabs.ifc"
        dest=out/f"actual-download-{vp}.ifc"
        event.value.save_as(dest)
        assert dest.read_bytes()==reply.body()
        assert reply.headers["x-archi-ifc-sha256"]==hashlib.sha256(dest.read_bytes()).hexdigest()
        reopened(dest)
        receipt = json.loads(reply.headers["x-archi-ifc-readback"])
        assert receipt["bytes"] == len(dest.read_bytes())
        assert receipt["ifc_sha256"] == hashlib.sha256(dest.read_bytes()).hexdigest()
        assert [(l["level"], l["top_mm"], l["through_void"]) for l in receipt["slabs"]] == [
            ("L1","0",False), ("L2","2845",True), ("L3","5875",False), ("L4","9080",False), ("L5","12010",False)]
        expect(E("#stack-download-status")).to_contain_text("Reopened and verified 5 slab solids")
        expect(E("#stack-download-status")).to_contain_text("L5: 12010 mm")
        expect(E("#stack-download-status")).to_contain_text("No project was saved")
        page.screenshot(path=out/f"download-{vp}.png")

        # Remove or contradict only the exact readback header; valid raw IFC bytes
        # and input/output digests must not cause a browser download without it.
        headers = reply.headers
        base = {k:v for k,v in headers.items() if k != "x-archi-ifc-readback"}
        receipt["slabs"][1]["top_mm"]="2846"
        for forged in (base, {**base,"x-archi-ifc-readback":json.dumps(receipt)}):
            page.route(origin+PATH,lambda route:route.fulfill(status=200,headers=forged,body=dest.read_bytes()),times=1)
            hit("#stack-download")
            expect(E("#stack-download-status")).to_contain_text("readback does not match")
            assert len(downloaded)==1

        # Hold a genuine verified response, then change the selected files.
        # Its eventual arrival cannot initiate another browser download.
        held=[]
        def delay(route):
            held.append((route,route.fetch(timeout=25000)))
        page.route(origin+PATH,delay,times=1)
        hit("#stack-download")
        for _ in range(140):
            if held:
                break
            page.wait_for_timeout(25)
        assert len(held)==1 and held[0][1].ok
        load(wrong_pdf,wrong_manifest)
        try:
            held[0][0].fulfill(response=held[0][1])
        except Exception as exc:
            if "Invalid InterceptionId" not in str(exc):
                raise
        review(422)
        expect(E("#stack-download")).to_be_disabled()
        assert len(downloaded)==1 and not errors
        assert len([1 for method,url in requests if method=="POST" and url==origin+PATH])==4
        print(f"PASS {vp} {'touch' if touch else 'mouse'}: actual download reopens independently; stale and invalid refused.",flush=True)
    finally:
        context.close()


if __name__=="__main__":
    out=Path(sys.argv[1]);out.mkdir()
    Harness.setUpClass()
    try:
        before=Harness().snapshot()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"],args=["--no-sandbox"])
            for touch in (False,True):
                view(browser,Harness.origin,touch,out)
                assert Harness().snapshot()==before
            browser.close()
    finally:
        Harness.doClassCleanups()
