# Check a selected vector span against a separately selected caption

This local tool checks the marks a reviewer selects on **one trusted, explicitly
marked vector PDF page**. It only reports exact plotted lengths and the printed
millimetre text in the selected crops. It does not determine whether the two
are related, choose a governing scale, resolve the structural grid, or build
or save geometry. It does not handle scans, ordinary unmarked plans, rotated
or cropped pages, or profiles outside the existing marked-vector rules.

```sh
python tools/review_picked_dimension_witnesses.py sheet.pdf picks.json
```

Record the exact PDF SHA-256 in the pick JSON. Coordinates use canonical PDF
points, bottom left origin, positive up/right, not screen pixels. For each of
the four distinct axis strokes enter its exact ordered quarter-point endpoints
and a separate rectangle that strictly surrounds just the chosen caption.
The caption must explicitly print the corresponding `SITE X MM`, `SITE Y MM`,
`BUILDING X MM` or `BUILDING Y MM` label followed by a positive decimal. The
tool refuses ambiguous selections, invisible or unsupported source elements,
ambiguous or partially captured captions, or a changed PDF digest.

```json
{
  "profile": "explicit-axis-picks-v1",
  "pdf_sha256": "replace with the recorded source PDF SHA-256",
  "page_box_pt": ["0", "0", "500", "600"],
  "picks": {
    "site_x": {"line_endpoints_pt": ["35","520","237.25","520"], "caption_crop_pt":["265","85","410","102"]},
    "site_y": {"line_endpoints_pt": ["35","360","35","540"], "caption_crop_pt":["265","173","410","190"]},
    "building_x": {"line_endpoints_pt": ["45","250","205","250"], "caption_crop_pt":["265","261","410","278"]},
    "building_y": {"line_endpoints_pt": ["40","75","40","195"], "caption_crop_pt":["265","349","410","366"]}
  }
}
```

The fictional Site X pick would yield a 202.25-point stroke and a separately
selected 10,000 mm caption. The signed differences between anchors can then be
compared using [the declared dimension tool](dimension-witness-comparison.md)
with the returned four `spans_pt_mm` placed under a panel in its JSON manifest.
Retain the source review receipt separately. Neither report is an approval.
