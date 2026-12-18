"""Optional desktop/touch browser verification for actual loopback witness form."""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading

from playwright.sync_api import expect, sync_playwright

from app import Handler, Server
from test_dimension_witness_comparison import manifest, panel


with TemporaryDirectory() as tmp, Server(("127.0.0.1", 0), Handler) as server, sync_playwright() as pw:
    server.data=Path(tmp)
    t=threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    browser=pw.chromium.launch(executable_path=os.environ["ARCHI_CHROMIUM"])
    origin=f"http://127.0.0.1:{server.server_port}"
    raw=json.dumps(manifest(A101=panel("202"), A201=panel("198"))).encode()
    try:
        for width in (1440,390):
            page=browser.new_page(viewport={"width":width,"height":850}, has_touch=width==390, is_mobile=width==390)
            external=[]
            page.on("request", lambda r: external.append(r.url) if not r.url.startswith(origin + "/") else None)
            page.goto(origin+"/review-marked-stack")
            link=page.get_by_role("link",name="Compare transcribed dimension witnesses")
            (link.tap if width==390 else link.click)()
            page.locator("#witness-file").set_input_files({"name":"transcription.json","mimeType":"application/json","buffer":raw})
            page.locator("#witness-hash").fill(sha256(raw).hexdigest())
            button=page.get_by_role("button",name="Compare dimensions")
            with page.expect_response(origin+"/api/review-dimension-witnesses") as response:
                (button.tap if width==390 else button.click)()
            assert response.value.status==200
            expect(page.locator("#witness-summary")).to_contain_text("No single exact scale")
            expect(page.locator("#witness-panels")).to_contain_text("Building Y -6000/101")
            expect(page.locator("#witness-result")).to_contain_text("Still unresolved")
            expect(page.locator("#witness-result")).to_contain_text("No model or export was created")
            page.locator("#witness-hash").fill("0"*64)
            expect(page.locator("#witness-result")).to_be_hidden()
            with page.expect_response(origin+"/api/review-dimension-witnesses") as response:
                (button.tap if width==390 else button.click)()
            assert response.value.status==422
            expect(page.locator("#witness-status")).to_contain_text("Transcription refused")
            expect(page.locator("#witness-result")).to_be_hidden()
            assert not external
            page.close()
            print(f"PASS {width}px: local exact witness review, stale cleared, bad digest refused, no external requests")
        assert not list(server.data.iterdir())
    finally:
        browser.close()
        server.shutdown()
        t.join()
