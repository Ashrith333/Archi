"""Record an advisory choice for conflicting marked-PDF dimension picks."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from unicodedata import category

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_picked_dimension_pages import collect
from review_picked_dimension_witnesses import _bounded
from dimension_witnesses import FIELDS, pairs, span
from multi_level_vector_review import MAX_MANIFEST_BYTES, MAX_PDF_BYTES, _fields, _need

DECISION_LIMIT = 8192


def advise(pdfs, raw_picks, raw_decision):
    picks = json.loads(raw_picks.decode("utf-8"), object_pairs_hook=pairs)
    decision = json.loads(raw_decision.decode("utf-8"), object_pairs_hook=pairs)
    _fields(decision, "profile", "pick_manifest_sha256", "source_pdf_sha256",
            "selected", "rationale")
    _need(decision["profile"] == "advisory-dimension-choice-v1",
          "Unsupported advisory decision profile.")
    digest = sha256(raw_picks).hexdigest()
    _need(decision["pick_manifest_sha256"] == digest, "The exact pick manifest bytes do not match.")
    _need(decision["source_pdf_sha256"] == [sha256(pdf).hexdigest() for pdf in pdfs],
          "The ordered original PDF bytes do not match.")
    selected = decision["selected"]
    _fields(selected, "panel_id", "witness")
    panel_id, key = selected["panel_id"], selected["witness"]
    _need(type(panel_id) is str and key in FIELDS, "Select one explicit panel and witness.")
    rationale = decision["rationale"]
    _need(type(rationale) is str and 1 <= len(rationale.strip()) <= len(rationale) <= 500
          and all(category(ch)[0] != "C" for ch in rationale),
          "Record a nonempty rationale of at most 500 visible characters.")
    checked = collect(pdfs, picks)
    sources = checked["source_checks"]
    _need(panel_id in sources, "The selected witness panel was not verified.")
    _need(not checked["exact_shared_scale_exists"],
          "No conflicting exact witnesses were found. No advisory choice recorded.")
    anchor_drawn, anchor_written = map(span, sources[panel_id]["spans_pt_mm"][key])
    ratio = anchor_written / anchor_drawn
    residuals = {
        panel: {name: str(span(pair[0]) * ratio - span(pair[1]))
                for name, pair in source["spans_pt_mm"].items()}
        for panel, source in sources.items()
    }
    return {"profile":decision["profile"], "status":"revision_required",
            "measurement_provenance":checked["measurement_provenance"],
            "pick_manifest_sha256":digest, "source_pdf_sha256":decision["source_pdf_sha256"],
            "decision_input_sha256":sha256(raw_decision).hexdigest(),
            "reviewer_declared_choice":selected, "rationale":rationale.strip(),
            "plot_minus_written_mm_exact":residuals,
            "detail":"Advisory only. Revise and independently validate the marked source; not an export approval."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("decision", type=Path)
    parser.add_argument("--pdf", type=Path, required=True, action="append")
    args = parser.parse_args()
    try:
        _need(1 <= len(args.pdf) <= 3, "Supply one to three original PDFs in pick order.")
        result = advise([_bounded(p, MAX_PDF_BYTES) for p in args.pdf],
                        _bounded(args.manifest, MAX_MANIFEST_BYTES),
                        _bounded(args.decision, DECISION_LIMIT))
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Advisory decision refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
