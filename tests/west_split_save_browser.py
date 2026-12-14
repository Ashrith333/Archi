"""Real desktop/mobile browser for explicit view/export only West Split Save."""
import argparse
from pathlib import Path
import subprocess,sys,tempfile
from playwright.sync_api import sync_playwright,expect
from test_north_split_review_http import BASE

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("--chromium",required=True);p.add_argument("--output",type=Path,required=True)
o=p.parse_args();o.output.mkdir(parents=True,exist_ok=True)
APP=Path(__file__).resolve().parents[1]/"archi"/"app.py"
with tempfile.TemporaryDirectory() as t,sync_playwright() as pw:
  store=Path(t)/"data";store.mkdir(mode=0o700)
  service=subprocess.Popen([sys.executable,str(APP),"--port","0","--data",str(store)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
  try:
    root=service.stdout.readline().strip().split()[-1]
    api=pw.request.new_context(base_url=root)
    browser=pw.chromium.launch(executable_path=o.chromium,args=["--no-sandbox"])
    def post(route,data):
        r=api.post(route,data=data);assert r.ok,r.text();return r.json()
    def digest():return {f:f.read_bytes() for f in store.rglob("*") if f.is_file()}
    def locked(brief):
      review=post("/api/brief/preview",{"brief":brief})
      born=post("/api/projects/from-brief",{"brief":brief,"review_token":review["review_token"]})
      post("/api/projects/"+born["id"]+"/rules",{"revision":1,"exterior_locked":True})
      return born["id"]
    for width in (1440,390):
      pid=locked(BASE)
      page=browser.new_page(viewport={"width":width,"height":900 if width==1440 else 844})
      errors=[];page.on("pageerror",lambda err:errors.append(str(err)))
      page.goto(root+"/?project="+pid);el=page.locator
      expect(el("#revision")).to_have_attribute("data-revision","2")
      expect(el("#north-split")).to_be_visible()
      expect(el("#west-split")).to_be_visible()
      expect(el("#west-split-form")).to_be_hidden()
      el("#west-split > summary").click()
      expect(el("#west-split-guide")).to_contain_text("4500–7800")
      for key,value in {"center":"6150","thickness":"180",
                        "south-name":"Reading Room","south-center":"5300","south-width":"900","south-head":"2100",
                        "north-name":"Craft Studio","north-center":"7000","north-width":"900","north-head":"2100"}.items():
          el("#west-split-"+key).fill(value)
      before=digest()
      with page.expect_response(lambda r:r.url.endswith("/west-split-review")) as response:
        el("#west-split-preview").click()
      payload=response.value.json();assert payload["section"]["plane"]["coordinate_mm"]==1000 and not payload["committed"]
      assert "review_token" not in payload
      result=el("#west-split-result")
      expect(result).to_contain_text("Reading Room")
      expect(result).to_contain_text("Craft Studio")
      expect(result).to_contain_text("4850–5750")
      expect(result).to_contain_text("6550–7450")
      expect(el("#west-split-apply")).to_have_count(0)
      expect(result.locator("[data-west-opening]")).to_have_count(2)
      expect(result.locator("[data-west-layer='room_divider_west_split']")).to_have_count(1)
      expect(el("#revision")).to_have_attribute("data-revision","2")
      assert before==digest()
      assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
      result.screenshot(path=str(o.output/f"west-split-preview-{width}.png"),animations="disabled")
      el("#west-split-south-center").fill("4450")
      expect(result).to_be_hidden()
      el("#west-split-preview").click()
      expect(el("#west-split-status")).to_contain_text("jamb")
      expect(result).to_be_hidden()
      assert before==digest()
      expect(el("#north-split")).to_be_visible()
      old=api.get("/api/projects/"+pid+"/drawings/C101?revision=1").body()
      el("#west-split-south-center").fill("5300")
      el("#west-split-preview").click()
      expect(el("#west-split-prepare")).to_be_visible()
      with page.expect_response(lambda r:r.url.endswith("/west-split-save/prepare")) as check:
        el("#west-split-prepare").click()
      assert check.value.ok,check.value.text()
      ack=el("#west-split-save-ack");save=el("#west-split-apply")
      expect(ack).not_to_be_checked()
      expect(save).to_be_disabled()
      assert before==digest()
      result.screenshot(path=str(o.output/f"west-save-ack-{width}.png"),animations="disabled")
      ack.check()
      expect(save).to_be_enabled()
      with page.expect_response(lambda r:r.url.endswith("/west-split-save/apply"),timeout=30000) as response:
        save.click()
      assert response.value.status==201,response.value.text()
      expect(el("#revision")).to_have_attribute("data-revision","3")
      expect(el("#five-room-divider")).to_be_hidden()
      expect(el("#plan-form")).to_be_hidden()
      expect(el("#workspace-sheets")).to_be_hidden()
      el("#workspace-plan").click()
      expect(el("#saved-split-plan-title")).to_contain_text("West split plan")
      expect(el("#saved-split-plan-rooms")).to_contain_text("West covered walk")
      page.wait_for_function("() => document.querySelector('#saved-split-plan-image').naturalWidth>0")
      el("#saved-split-plan").screenshot(path=str(o.output/f"west-saved-plan-{width}.png"),animations="disabled")
      el("#open-export").click()
      expect(el("#export-split-plan-dxf")).to_be_hidden()
      expect(el("#export-split-plan-a3")).to_be_hidden()
      expect(el("#export-step")).to_be_visible()
      el("#open-history").click()
      expect(el("#history-panel")).to_contain_text("West")
      el('[data-open-revision="1"]').click()
      expect(el("#revision")).to_have_attribute("data-revision","1")
      el("#workspace-sheets").click()
      expect(el("#sheet-image")).to_be_visible()
      assert api.get("/api/projects/"+pid+"/drawings/C101?revision=1").body()==old
      assert not errors,errors
      page.close()
      print(width,"West preview, prepare, unchecked consent, saved native plan and legacy History PASS")
    pid=locked(BASE.replace("entrance south","entrance west"))
    page=browser.new_page(viewport={"width":390,"height":844})
    page.goto(root+"/?project="+pid)
    expect(page.locator("#revision")).to_have_attribute("data-revision","2")
    expect(page.locator("#west-split")).to_be_hidden()
    expect(page.locator("#north-split")).to_be_visible()
    print("West exterior entrance hides only the unsupported West option")
  finally:service.terminate();service.wait(timeout=12);service.stdout.close()
