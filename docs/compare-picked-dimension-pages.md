# Compare verified picks across separate marked PDF pages

This local read-only tool reruns [the picked-vector checks](picked-dimension-witnesses.md)
on one to three trusted **separate one-page marked vector PDFs**. It compares the
resulting exact plot and written spans using the existing dimension comparator.
It does not accept a multi-page PDF or a previously calculated receipt instead of
the original PDF bytes. It refuses repeated panel IDs and identical PDF bytes;
distinct bytes alone do not establish independent sources or real floor identity.

```sh
python tools/compare_picked_dimension_pages.py panels.json --pdf ground.pdf --pdf first.pdf
```

The outer JSON contains `profile: "explicit-axis-picks-stack-v1"`,
`plot_unit: "pt"`, `written_unit: "mm"`, and a `panels` array. Each array
entry has an explicit `id` and a complete single-page `pick_manifest` object
from the [single-page format](picked-dimension-witnesses.md), including that
source's exact SHA-256. Pass the PDF files in array order. A mismatch refuses
the whole comparison; no partial results are reported.

The output gives each named panel's original digest, explicit picks and spans
as well as an independent digest of the derived numeric comparison manifest.
The derived digest is not a PDF digest or approval. A reviewer chooses both the
strokes and the caption crops: their relationship is not inferred. Agreement
does not establish a governing dimension, structural grid, or construction
authority. No geometry or project is created.

### Record an advisory choice for conflicting witnesses

Run `python -B tools/record_dimension_advisory.py picks.json decision.json --pdf original-A.pdf`
(repeat `--pdf` in manifest order, up to three). The decision JSON has exactly these fields:

- `profile`: `advisory-dimension-choice-v1`
- `pick_manifest_sha256`: SHA-256 of the exact picks JSON, including whitespace.
- `source_pdf_sha256`: ordered array of SHA-256 strings for the original PDFs.
- `selected`: `{"panel_id":"A","witness":"building_x"}`, with your verified pick identifiers.
- `rationale`: your reason for assessing revision against this witness, up to 500 characters.

The command rechecks the original files and reports exact signed plot-minus-written
millimetres relative to the selected witness. It writes nothing except its advisory
JSON to stdout. A recorded choice always returns `revision_required`, not an
approval, signature, official scale, or permission to construct. Consistent sources
need no conflict advisory. This record is not a slab manifest: the separately prepared
combined marked sheet still has to pass its own exact review before any export.
