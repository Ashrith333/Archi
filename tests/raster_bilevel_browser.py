"""Run stock single and pair actual flows with truly 1-bit encoding."""
import argparse
from base64 import b64decode, b64encode
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

import raster_bim_browser as single
import raster_pair_browser_probe as pair
from test_raster_bilevel import bilevel


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    assert not args.out.resolve().is_relative_to(single.ROOT)
    source_single=single.image_bytes
    source_pair=pair.img
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(args.chromium.resolve(strict=True)),
                                    args=["--disable-dev-shm-usage"])
        try:
            for scenario in (single,pair):
                out=args.out.resolve()/scenario.__name__;out.mkdir(parents=True)
                with patch.object(single,"image_bytes",lambda *a,**k:bilevel(source_single(*a,**k))), \
                     patch.object(pair,"img",lambda *a,**k:b64encode(bilevel(b64decode(source_pair(*a,**k)))).decode()):
                    for width in (1440,390):
                        scenario.check(browser,width,out)
                    evidence=list(out.glob("*.png"))
                    assert evidence and (out/"Synthetic Top-down Plan.png").read_bytes()[24:26]==b"\x01\x00"
        finally:
            browser.close()
