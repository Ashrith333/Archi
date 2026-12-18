"""Read-only check of explicitly picked vector strokes and printed dimensions."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "archi"))

from dimension_witnesses import FIELDS, pairs, span
from multi_level_vector_review import (_box, _series, _contains, _fields, _marks,
    _need, ReviewDiscrepancy, MAX_MANIFEST_BYTES, MAX_PDF_BYTES, MAX_PAGE_PT)


def review(pdf, spec):
    _fields(spec, "profile", "pdf_sha256", "page_box_pt", "picks")
    _need(spec["profile"] == "explicit-axis-picks-v1", "Unsupported pick profile.")
    _need(type(pdf) is bytes and 0 < len(pdf) <= MAX_PDF_BYTES and pdf.startswith(b"%PDF-"),
          "Use one bounded vector PDF.")
    digest = sha256(pdf).hexdigest()
    _need(spec["pdf_sha256"] == digest, "The exact PDF bytes do not match.")
    page_box = _box(spec["page_box_pt"])
    _need(page_box[:2] == (0,0) and max(page_box) <= MAX_PAGE_PT, "Unsupported page bounds.")
    _fields(spec["picks"], *FIELDS)
    try:
        with fitz.open(stream=pdf, filetype="pdf") as doc:
            _need(len(doc)==1 and not doc.needs_pass, "Use one unlocked PDF page.")
            p=doc[0]
            _need(doc.xref_get_key(p.xref,"UserUnit") in (("null","null"),("int","1")),
                  "Noncanonical PDF point units.")
            _need(tuple(p.rect) == tuple(map(float, page_box)), "Exact page bounds differ.")
            _, lines, labels = _marks(doc,p,page_box)
    except RuntimeError:
        raise ReviewDiscrepancy("The selected page could not be read.") from None

    matched = {}
    line_ids = set()
    label_ids = set()
    for key in FIELDS:
        pick=spec["picks"][key]
        _fields(pick,"line_endpoints_pt","caption_crop_pt")
        x,y,X,Y=_series(pick["line_endpoints_pt"],4)
        _need(all((4*v).denominator==1 for v in (x,y,X,Y)), "Use exact quarter-point endpoints in this profile.")
        _need(((x<X and y==Y) if key.endswith("_x") else (x==X and y<Y)),
              "Pick one positive axis-aligned span, not diagonal or reversed coordinates.")
        a,b,c,d=page_box
        _need(all(a<u<c and b<v<d for u,v in ((x,y),(X,Y))), "Both endpoints must be inside the page.")
        want=((float(x),float(y)),(float(X),float(Y)))
        lid=[i for i,v in enumerate(lines) if v==want]
        _need(len(lid)==1 and lid[0] not in line_ids, "The selected stroke is missing, duplicated, or reused.")
        line_ids.add(lid[0])
        crop=_box(pick["caption_crop_pt"])
        _need(_contains(page_box,crop,strict=True), "The selected caption crop is outside the page.")
        captured=[(i,t) for i,(t,bounds) in enumerate(labels) if _contains(crop,bounds,strict=True)]
        partial=[i for i,(_, (u,v,U,V)) in enumerate(labels)
                 if max(u,crop[0]) < min(U,crop[2]) and max(v,crop[1]) < min(V,crop[3])]
        _need(len(captured)==1 and partial==[captured[0][0]] and captured[0][0] not in label_ids,
              "Choose one complete visible caption without overlap or reuse.")
        i,t=captured[0]
        m=re.fullmatch(re.escape(key.replace("_"," ").upper())+r" MM (\S+)",t)
        _need(m is not None,"The declared exact MM caption is missing or has different units.")
        span(m[1])
        label_ids.add(i)
        delta=(X-x) if key.endswith("_x") else (Y-y)
        # Quarter points have a finite decimal representation, and page bounds
        # guarantee exact float conversion for x/4, then canonical decimal output.
        matched[key]=[format(float(delta),"g"),m[1]]

    return {"profile":"explicit-axis-picks-v1","pdf_sha256":digest,"page":1,
            "pairing":"reviewer_declared_not_inferred", "source_check":"exact_visible_strokes_and_printed_captions_only",
            "can_construct_model":False, "authority":"unresolved", "spans_pt_mm":matched,
            "page_box_pt":spec["page_box_pt"], "reviewer_picks":spec["picks"]}

def _bounded(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    _need(0 < len(data) <= limit, "Input is empty or above the supported limit.")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="trusted original one-page vector PDF")
    parser.add_argument("manifest", type=Path, help="reviewer's explicit pick manifest")
    args = parser.parse_args()
    try:
        pdf = _bounded(args.pdf, MAX_PDF_BYTES)
        raw = _bounded(args.manifest, MAX_MANIFEST_BYTES)
        spec = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs)
        result = review(pdf, spec)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Picked dimension review refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
