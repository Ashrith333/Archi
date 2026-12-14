"""Both measured wing orientations on actual desktop and mobile Chromium."""
import argparse
from pathlib import Path
import subprocess,sys,tempfile
from playwright.sync_api import sync_playwright,expect
from test_north_split_review_http import BASE
from test_oriented_wing_review import CASES

ap=argparse.ArgumentParser()
ap.add_argument("--chromium",required=True);ap.add_argument("--output",required=True,type=Path)
o=ap.parse_args();o.output.mkdir(parents=True,exist_ok=True)
app=Path(__file__).resolve().parents[1]/"archi"/"app.py"
with tempfile.TemporaryDirectory() as t,sync_playwright() as pw:
  store=Path(t)/"data";store.mkdir(mode=0o700)
  proc=subprocess.Popen([sys.executable,str(app),"--port","0","--data",str(store)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
  try:
    root=proc.stdout.readline().strip().split()[-1]; api=pw.request.new_context(base_url=root)
    browser=pw.chromium.launch(executable_path=o.chromium,args=["--no-sandbox"])
    def post(route,d):
        r=api.post(route,data=d);assert r.ok,r.text();return r.json()
    def lock(brief):
        source=post("/api/brief/preview",{"brief":brief})
        born=post("/api/projects/from-brief",{"brief":brief,"review_token":source["review_token"]})
        post("/api/projects/"+born["id"]+"/rules",{"revision":1,"exterior_locked":True})
        return born["id"]
    pid=lock(BASE.replace("entrance south","entrance west"))
    bad=lock(BASE.replace("entrance south","entrance east"))
    def frozen():return {p:p.read_bytes() for p in store.rglob("*") if p.is_file()}
    for width in (1440,390):
      page=browser.new_page(viewport={"width":width,"height":900 if width==1440 else 844})
      errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
      page.goto(root+"/?project="+pid);el=page.locator
      expect(el("#revision")).to_have_attribute("data-revision","2")
      expect(el("#north-split")).to_be_visible()
      old=api.get("/api/projects/"+pid+"/drawings/C101?revision=1").body()
      initial=frozen()
      el("#oriented-wing > summary").click()
      picker=el("#oriented-wing-choice")
      for wing in ("east","south"):
        axis,c,t,rows=CASES[wing]
        picker.select_option(wing)
        expect(el("#oriented-wing-guide")).to_contain_text(axis.upper()+" increases")
        expect(el("#oriented-wing-center")).to_have_value("")
        def put(k,v):el("#oriented-wing-"+k).fill(str(v))
        put("center",c);put("thickness",t)
        for i,(x,w,h,name) in enumerate(rows,1):
          for k,v in {"name":name,"door":x,"width":w,"head":h}.items():put(k+"-"+str(i),v)
        with page.expect_response(lambda r:r.url.endswith("/oriented-wing-review")) as resp:
          el("#oriented-wing-preview").click()
        data=resp.value.json();assert data["axis"]==axis and data["section"]["plane"]["coordinate_mm"]==1000
        assert "review_token" not in data and not data["committed"]
        result=el("#oriented-wing-result")
        expect(result).to_contain_text("Unsaved "+wing.title()+" split")
        expect(result).to_contain_text("no Save or export")
        expect(result.locator("[data-wing-opening]")).to_have_count(2)
        expect(result.locator("[data-wing-layer='room_divider_"+wing+"_split']")).to_have_count(1)
        assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
        result.screenshot(path=str(o.output/f"{wing}-split-{width}.png"),animations="disabled")
        assert initial==frozen()
        put("door-1",1000)
        expect(result).to_be_hidden()
        el("#oriented-wing-preview").click()
        expect(el("#oriented-wing-status")).to_contain_text("jamb")
        assert initial==frozen()
      assert api.get("/api/projects/"+pid+"/drawings/C101?revision=1").body()==old
      page.goto(root+"/?project="+bad)
      expect(el("#revision")).to_have_attribute("data-revision","2")
      el("#oriented-wing > summary").click()
      expect(el("#oriented-wing-choice option")).to_have_count(1)
      expect(el("#oriented-wing-choice")).to_have_value("south")
      assert not errors,errors
      print(width,"East/Y and South/X native previews, no writes, conflict unavailable; C101 unchanged")
      page.close()
  finally:proc.terminate();proc.wait(timeout=15);proc.stdout.close()
