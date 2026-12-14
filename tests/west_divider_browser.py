"""Actual two-confirm West move and historical views at desktop and narrow widths."""
import argparse
from pathlib import Path
import subprocess,sys,tempfile
from playwright.sync_api import sync_playwright,expect
from test_north_split_review_http import BASE
from test_west_split_review import PACKET

p=argparse.ArgumentParser();p.add_argument("--chromium",required=True);p.add_argument("--output",type=Path,required=True)
o=p.parse_args();o.output.mkdir(parents=True,exist_ok=True)
app=Path(__file__).resolve().parents[1]/"archi"/"app.py"
with tempfile.TemporaryDirectory() as t,sync_playwright() as pw:
  data=Path(t)/"projects";data.mkdir(mode=0o700)
  process=subprocess.Popen([sys.executable,str(app),"--port","0","--data",str(data)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
  try:
    root=process.stdout.readline().strip().split()[-1]; api=pw.request.new_context(base_url=root)
    browser=pw.chromium.launch(executable_path=o.chromium,args=["--no-sandbox"])
    def post(route,body):
        r=api.post(route,data=body);assert r.ok,r.text();return r.json()
    def freeze(pid):return {f:f.read_bytes() for f in (data/pid).rglob("*") if f.is_file()}
    for width in (1440,390):
      offered=post("/api/brief/preview",{"brief":BASE})
      born=post("/api/projects/from-brief",{"brief":BASE,"review_token":offered["review_token"]})
      pid=born["id"];at="/api/projects/"+pid
      head=post(at+"/rules",{"revision":1,"exterior_locked":True})
      d={**PACKET,"revision":2,"fingerprint":head["project_features"]["west_split_review"]["fingerprint"]}
      approved=post(at+"/west-split-save/prepare",{"draft":d})
      post(at+"/west-split-save/apply",{"draft":d,"review_token":approved["review_token"],"acknowledge_west_view_export_only":True})
      png=api.get(at+"/drawings/C101?revision=1").body()
      archived=api.get(at+"/export/split-plan?revision=3").body()
      before=freeze(pid)
      page=browser.new_page(viewport={"width":width,"height":940 if width>400 else 844})
      errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
      page.goto(root+"/?project="+pid);el=page.locator
      expect(el("#revision")).to_have_attribute("data-revision","3")
      expect(el("#five-room-divider")).to_be_hidden()
      el("#west-divider-edit > summary").click()
      el("#west-divider-direction").select_option("north")
      el("#west-divider-distance").fill("150");el("#west-divider-preview").click()
      expect(el("#west-divider-status")).to_have_text("Shift would violate a fixed West doorway jamb.")
      expect(el("#west-divider-apply")).to_have_count(0)
      assert before==freeze(pid)
      el("#west-divider-distance").fill("90")
      expect(el("#west-divider-distance")).to_have_value("90")
      with page.expect_response(lambda r:r.url.endswith("/west-divider/propose") and
                                r.request.post_data_json.get("operation",{}).get("delta_mm")==90) as reply:
        el("#west-divider-preview").click()
      assert reply.value.ok,(reply.value.status,reply.value.text(),reply.value.request.post_data)
      assert reply.value.json()["operation"]["delta_mm"]==90
      result=el("#west-divider-result")
      expect(result).to_contain_text("12.1540")
      expect(result).to_contain_text("11.4124")
      expect(result.locator("[data-west-moving-layer='room_divider_west_split']")).to_have_count(1)
      result.screenshot(path=str(o.output/f"west-divider-preview-{width}.png"),animations="disabled")
      assert before==freeze(pid) and page.evaluate("document.documentElement.scrollWidth===innerWidth")
      el("#west-divider-cancel").click()
      expect(result).to_be_hidden()
      assert before==freeze(pid)
      el("#west-divider-preview").click()
      with page.expect_response(lambda r:r.url.endswith("/west-divider/apply"),timeout=30000) as done:
        el("#west-divider-apply").click()
      assert done.value.status==201,done.value.text()
      expect(el("#revision")).to_have_attribute("data-revision","4")
      expect(el("#west-divider-edit")).to_be_hidden()
      expect(el("#workspace-sheets")).to_be_hidden()
      el("#open-export").click()
      expect(el("#export-split-plan-a3")).to_be_hidden()
      expect(el("#export-split-plan-dxf")).to_be_hidden()
      el("#open-history").click()
      el('[data-open-revision="3"]').click()
      expect(el("#revision")).to_have_attribute("data-revision","3")
      expect(el("#west-divider-edit")).to_be_hidden()
      el("#workspace-plan").click()
      expect(el("#saved-split-plan-title")).to_contain_text("West split plan")
      assert api.get(at+"/export/split-plan?revision=3").body()==archived
      if el("#history-panel").is_hidden():el("#open-history").click()
      el('[data-open-revision="1"]').click()
      expect(el("#revision")).to_have_attribute("data-revision","1")
      el("#workspace-sheets").click()
      expect(el("#sheet-image")).to_be_visible(timeout=30000)
      assert api.get(at+"/drawings/C101?revision=1").body()==png
      assert not errors,errors
      page.close()
      print(width,"exact West move, rejected jamb, saved R4, archived R3 and C101 PASS")
  finally:process.terminate();process.wait(timeout=15);process.stdout.close()
