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
