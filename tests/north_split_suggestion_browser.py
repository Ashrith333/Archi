"""No-authority suggestion then separately adopted and signed, desktop and 390px."""
import argparse
from pathlib import Path
import subprocess,sys,tempfile
from playwright.sync_api import sync_playwright,expect
from test_north_split_review_http import BASE

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("--chromium",required=True)
p.add_argument("--output",type=Path,required=True)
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
        result=api.post(route,data=data);assert result.ok,result.text();return result.json()
    def state():return {f:f.read_bytes() for f in store.rglob("*") if f.is_file()}
    for width in (1440,390):
      created=post("/api/brief/preview",{"brief":BASE})
      saved=post("/api/projects/from-brief",{"brief":BASE,"review_token":created["review_token"]})
      pid=saved["id"];at="/api/projects/"+pid
      post(at+"/rules",{"revision":1,"exterior_locked":True})
      page=browser.new_page(viewport={"width":width,"height":900 if width==1440 else 844})
      errors=[];page.on("pageerror",lambda err:errors.append(str(err)))
      page.goto(root+"/?project="+pid);el=page.locator
      expect(el("#revision")).to_have_attribute("data-revision","2")
      el("#north-split > summary").click()
      expect(el("#north-suggest-form")).to_be_hidden()
      el("#north-suggest > summary").click()
      for key,value in {"west":"Craft Room","east":"Guest Studio","thickness":"180","width":"930","head":"2130"}.items():
        el("#north-suggest-"+key).fill(value)
      before=state()
      with page.expect_response(lambda r:r.url.endswith("/north-split-suggestion")) as result:
        el("#north-suggest-submit").click()
      response=result.value.json();assert "review_token" not in response
      expect(el("#north-suggest-result")).to_contain_text("Suggested divider X 8150 mm")
      expect(el("#north-suggest-result")).to_contain_text("22.1934 m²")
      expect(el("#split-center")).to_have_value("")
      expect(el("#north-split-apply")).to_have_count(0)
      assert before==state()
      assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
      el("#north-suggest-result").screenshot(path=str(o.output/f"equal-suggestion-{width}.png"))
      # Inputs changing invalidate the currently available suggestion.
      el("#north-suggest-width").fill("931")
      expect(el("#north-suggest-adopt")).to_have_count(0)
      el("#north-suggest-width").fill("930")
      el("#north-suggest-submit").click()
      el("#north-suggest-adopt").click()
      expect(el("#split-center")).to_have_value("8150")
      expect(el("#split-west-name")).to_have_value("Craft Room")
      expect(el("#split-east-center")).to_have_value("10020")
      expect(el("#split-center")).to_be_focused()
      expect(el("#north-split-apply")).to_have_count(0)
      assert before==state()
      el("#north-split-submit").click()
      expect(el("#north-split-result")).to_contain_text("Unsaved concept")
      expect(el("#north-split-apply")).to_be_disabled()
      assert before==state()
      el("#north-split-ack").check()
      with page.expect_response(lambda r:r.url.endswith("/north-split-review/apply"),timeout=30000) as save:
        el("#north-split-apply").click()
      assert save.value.status==201,save.value.text()
      expect(el("#revision")).to_have_attribute("data-revision","3")
      expect(el("#north-suggest")).to_be_hidden()
      assert not errors,errors
      page.close()
      print(width,"no write suggestion / explicit adoption / native preview / acknowledged save PASS")
  finally:
    service.terminate();service.wait(timeout=12);service.stdout.close()
