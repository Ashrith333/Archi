"""A bounded composition of exact marked-PDF picks; no source or model authority."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from review_picked_dimension_witnesses import _bounded, review
from dimension_witnesses import compare, pairs
from multi_level_vector_review import MAX_MANIFEST_BYTES, MAX_PDF_BYTES, _fields, _need


def collect(pdfs, manifest):
    _fields(manifest,"profile","plot_unit","written_unit","panels")
    _need((manifest["profile"],manifest["plot_unit"],manifest["written_unit"]) ==
          ("explicit-axis-picks-stack-v1","pt","mm"),"Unsupported profile or units.")
    panels=manifest["panels"]
    _need(type(pdfs) is list and type(panels) is list and
          1 <= len(panels) == len(pdfs) <= 3,"Use one to three explicitly named PDF pages.")
    observed={}
    fractions={}
    ids=set()
    sources=set()
    for pdf, record in zip(pdfs,panels,strict=True):
        _fields(record,"id","pick_manifest")
        ident=record["id"]
        _need(type(ident) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,32}",ident) and
              ident.casefold() not in ids,"A panel identifier is malformed or reused.")
        ids.add(ident.casefold())
        receipt=review(pdf,record["pick_manifest"])
        digest=receipt["pdf_sha256"]
        _need(digest not in sources,"The same PDF bytes cannot stand for multiple panels.")
        sources.add(digest)
        observed[ident]={"pdf_sha256":digest,"page":1,"pairing":receipt["pairing"],
                         "spans_pt_mm":receipt["spans_pt_mm"],
                         "page_box_pt":receipt["page_box_pt"], "reviewer_picks":receipt["reviewer_picks"]}
        fractions[ident]=receipt["spans_pt_mm"]
    derived=json.dumps({"profile":"archi-witness-v1","plot_unit":"pt","written_unit":"mm","panels":fractions},
                       sort_keys=True,separators=(",",":")).encode()
    digest=sha256(derived).hexdigest()
    result=compare(derived,digest)
    return {"profile":manifest["profile"],"source_checks":observed,
            "derived_comparison_manifest_sha256":digest,
            "exact_shared_scale_exists":result["exact_shared_scale_exists"],
            "panel_comparison":result["panels"],"measurement_provenance":"source_marks_checked_reviewer_pairing",
            "authority":result["authority"],"can_construct_model":False}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="reviewer's ordered list of panel pick declarations")
    parser.add_argument("--pdf", type=Path, required=True, action="append",
                        help="trusted original PDF; supply once per panel in manifest order")
    args = parser.parse_args()
    try:
        _need(1 <= len(args.pdf) <= 3, "Supply one to three explicitly named PDF pages.")
        raw = _bounded(args.manifest, MAX_MANIFEST_BYTES)
        manifest = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs)
        report = collect([_bounded(path, MAX_PDF_BYTES) for path in args.pdf], manifest)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Picked panel comparison refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
