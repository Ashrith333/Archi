"""Trusted input on desktop and native-emulated touch for exact L alternatives."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
import re
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"archi"))
from test_measured_l_dxf_selection import choose
from test_measured_l_handoff_sources import source
from test_measured_l_experimental import call
from test_measured_l_v2_experimental import APP,V2,snapshot


def check(browser,width,proof,unit,dimensions,reflection,axis,last,bad):
    touch=width==390
    first,second=2050,2280
    display_axis="Y" if axis=="x" else "X"
    actual_part={"axis":axis,"start_mm":920,"end_mm":last,"centerline_mm":1900,
                 "thickness_mm":121,"height_mm":2300}
    case=f"{width}-{unit}"
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        store=Path(tmp)/"store"
        def launch():
            proc=subprocess.Popen([sys.executable,str(APP),"--data",str(store)],
                                  stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            def close():
                proc.terminate()
                proc.wait(timeout=15)
                proc.stdout.close()
            stack.callback(close)
            uri=proc.stdout.readline().strip()
            assert uri.startswith("http://127.0.0.1:")
            return uri
        origin=launch()
        def call_json(route,body=None,expect_code=200,server=None):
            status,data,_=call(server or origin,route,body)
            assert status==expect_code,(route,status,data[:200])
            return json.loads(data)
        dxf=choose(source(*dimensions,reflect=reflection))
        reviewed=call_json(V2+"/review-dxf",dxf)
        r1=call_json(V2+"/create",{"dxf":dxf,"ticket":reviewed["ticket"]},201)
        tail="/p/"+r1["id"]; api=V2+tail
        assert r1["dxf_source"]["source_length_unit"]==unit
        part={"revision":1,"partition":actual_part}
        ticket=call_json(api+"/interior/propose",part)["ticket"]
        r2=call_json(api+"/interior/apply",{**part,"ticket":ticket},201)
        original=snapshot(store)
        all_before={k:sha256(call(origin,api+k)[1]).hexdigest()
                    for k in ("/r/1/step","/r/1/plan-dxf","/r/2/step")}
        ctx=browser.new_context(viewport={"width":width,"height":844 if touch else 920},
                                is_mobile=touch,has_touch=touch)
        stack.callback(ctx.close)
        handlers=[]; cross=[]; posts=[]
        uri=origin+V2+"/workspace"+tail
        p=ctx.new_page()
        p.set_default_timeout(45000)
        p.on("pageerror",lambda e:handlers.append(str(e)))
        p.on("request",lambda req:(cross.append(req.url) if not req.url.startswith(origin+"/") else
                                    posts.append(req.url) if req.method=="POST" else None))

        def act(selector):
            node=p.locator(selector)
            node.tap() if touch else node.click()

        p.goto(uri,wait_until="networkidle")
        expect(p.locator("#state")).to_contain_text("Revision 2")
        act("#move-options summary")
        q=p.locator("#move-options-instruction")
        valid=f"Compare P01 at {display_axis} {first} mm or {display_axis} {second} mm"
        q.fill(f"Compare P01 at {display_axis} {first} mm or {display_axis} {bad} mm")
        with p.expect_response(origin+api+"/interior/compare-options") as refused:
            act("#move-options-submit")
        assert refused.value.status==422
        expect(p.locator("#status")).to_contain_text("Option B")
        expect(p.locator("#move-options-result")).to_be_hidden()
        expect(p.locator("#partition-confirm")).to_be_hidden()
        q.fill(valid)
        with p.expect_response(origin+api+"/interior/compare-options") as reviewed:
            act("#move-options-submit")
        assert reviewed.value.status==200
        expect(p.locator("#move-options-result")).to_be_visible()
        expect(p.locator("#move-option-a")).to_contain_text(f"{first} mm")
        expect(p.locator("#move-option-b")).to_contain_text(f"{second} mm")
        result=reviewed.value.json()
        assert "ticket" not in result and result["committed"] is False and result["revision"]==2
        def coordinates(path):
            return [(float(x),float(y)) for x,y in re.findall(r"[ML](-?[0-9]+(?:\.[0-9]+)?) (-?[0-9]+(?:\.[0-9]+)?)",path)]
        def corners(b):
            x,y,_,X,Y,h=b
            return [(x,-y),(X,-y),(X,-Y),(x,-Y)]
        ox,oy=r2["source_origin_mm"]
        shell=[(x-ox,oy-y) for part in ("outer","inner") for x,y in r2["measurements"][part]]
        panes=[]
        for key,option in zip(("a","b"),result["options"]):
            prefix="#move-option-"+key+"-"
            viewbox=p.locator(prefix+"plot").get_attribute("viewBox")
            scale=p.locator(prefix+"plot").evaluate("e=>e.getCTM().a")
            assert coordinates(p.locator(prefix+"shell").get_attribute("d"))==shell
            assert coordinates(p.locator(prefix+"saved").get_attribute("d"))==corners(r2["change"]["bounds_mm"])
            assert coordinates(p.locator(prefix+"target").get_attribute("d"))==corners(option["bounds_mm"])
            assert float(option["bounds_mm"][0 if axis=="y" else 1])%1==.5
            panes.append((viewbox,scale))
        assert panes[0][0]==panes[1][0] and 0<panes[0][1] and abs(panes[0][1]-panes[1][1])<1e-8
        w=max(x for x,y in shell);d=-min(y for x,y in shell)
        expect(p.locator("#move-options-dimensions")).to_contain_text(f"{w:,} × {d:,} mm")
        expect(p.locator("#partition-confirm")).to_be_hidden()
        assert snapshot(store)==original
        p.locator("#move-options-result").scroll_into_view_if_needed()
        p.screenshot(path=proof/f"{case}-comparison.png")
        at_start=posts.copy()
        if reflection:
            act("#history summary")
            act("#show-r1")
            expect(p.locator("#move-options")).to_be_hidden()
            assert all(p.locator(f"#move-option-{key}-target").get_attribute("d") is None for key in ("a","b"))
            act("#show-r2")
            expect(p.locator("#state")).to_contain_text("Revision 2 · Exterior locked · Latest")
            expect(p.locator("#move-options-result")).to_be_hidden()
            q.fill(valid)
            with p.expect_response(origin+api+"/interior/compare-options"):
                act("#move-options-submit")
            expect(p.locator("#move-options-result")).to_be_visible()
            at_start.append(origin+api+"/interior/compare-options")
        q.fill(valid+"?")
        expect(p.locator("#move-options-result")).to_be_hidden()
        for key in ("a","b"):
            assert p.locator(f"#move-option-{key}-target").get_attribute("d") is None
        assert posts==at_start and set(posts)=={origin+api+"/interior/compare-options"}
        if reflection:
            # Force an inconsistent read-only receipt on this synthetic local browser only.
            url=origin+api+"/interior/compare-options"
            def drift(route):
                response=route.fetch(); body=response.json()
                body["options"][1]["bounds_mm"][3]+=.5
                route.fulfill(response=response,json=body)
            p.route(url,drift)
            with p.expect_response(url):act("#move-options-submit")
            expect(p.locator("#status")).to_contain_text("Neither option can be previewed")
            expect(p.locator("#move-options-result")).to_be_hidden()
            assert all(p.locator(f"#move-option-{key}-target").get_attribute("d") is None for key in ("a","b"))
            p.unroute(url,drift)
        with p.expect_response(origin+api+"/interior/compare-options"):
            act("#move-options-submit")
        with p.expect_response(origin+api+"/interior/propose") as fresh:
            act("#preview-option-b")
        assert fresh.value.status==200
        expect(p.locator("#partition-confirm")).to_be_visible()
        expect(p.locator("#partition-summary")).to_contain_text(f"centerline {second} mm")
        assert snapshot(store)==original

        # Touch also proves the selected preview is dropped after a competing local save.
        if touch:
            other=launch()
            plan={"revision":2,"centerline_mm":first}
            other_ticket=call_json(api+"/interior/propose",plan,server=other)["ticket"]
            call_json(api+"/interior/apply",{**plan,"ticket":other_ticket},201,server=other)
        with p.expect_response(origin+api+"/interior/apply") as apply:
            act("#partition-save")
        assert apply.value.status==(409 if touch else 201)
        expect(p.locator("#state")).to_contain_text("Revision 3 · Exterior locked")
        expect(p.locator("#partition-confirm")).to_be_hidden()
        expect(p.locator("#move-options")).to_be_hidden()
        got=first if touch else second
        expect(p.locator("#partition-summary")).to_contain_text(f"centerline {got} mm")
        p.reload(wait_until="networkidle")
        expect(p.locator("#state")).to_contain_text("Revision 3")
        expect(p.locator("#partition-summary")).to_contain_text(f"centerline {got} mm")
        n=snapshot(store)
        assert set(n)-set(original)=={r1["id"]+".r3.json"}
        assert all(n[k]==v for k,v in original.items())
        assert all(sha256(call(origin,api+k)[1]).hexdigest()==h for k,h in all_before.items())
        assert not handlers and not cross,(handlers,cross)
        layout=p.evaluate("() => [innerWidth,document.documentElement.scrollWidth,navigator.maxTouchPoints]")
        assert layout[0]==width and layout[1]<=width and bool(layout[2])==touch
        p.screenshot(path=proof/f"{case}-reopened.png")
        act("#history summary")
        act("#show-r2")
        expect(p.locator("#state")).to_contain_text("Revision 2 · Exterior locked · Archived, read-only")
        expect(p.locator("#move-options")).to_be_hidden()
        expect(p.locator("#partition-confirm")).to_be_hidden()
        expect(p.locator("#partition-summary")).to_contain_text("centerline 1900 mm")
        assert all(p.locator(f"#move-option-{key}-target").get_attribute("d") is None for key in ("a","b"))
        print(f"PASS {case}: shared actual SVG scale, signed origin, exact footprints/half-mm, invalid option and stale/history reset; one R3, prior bytes unchanged.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chromium",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    where=a.out.resolve()
    assert not where.is_relative_to(ROOT)
    where.mkdir(parents=True)
    with sync_playwright() as pw:
        br=pw.chromium.launch(executable_path=str(a.chromium.resolve(strict=True)),headless=True,
                             args=["--disable-dev-shm-usage"])
        try:
            for args in (
                (1440,"mm",(10200,7400,6300,3950,200,4,1),False,"x",7600,6000),
                (390,"cm",(9800,7750,6100,3820,190,5,10),True,"y",4600,11200),
                (1440,"m",(11800,8350,7200,4280,220,6,1000),False,"x",6800,11000),
            ):check(br,args[0],where,*args[1:])
        finally:
            br.close()
