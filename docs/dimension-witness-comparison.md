# Compare dimension witnesses without creating a model

Use this local CLI to compare transcribed plot lengths against their written
dimension labels. It is not a PDF parser or a scale approval screen. It reads
only the JSON manifest, not an original drawing. Record its SHA-256 when you
prepare it; the digest identifies the manifest bytes, not their accuracy or
the drawing they describe. Use only a trusted local manifest file.

```json
{
  "profile": "archi-witness-v1",
  "plot_unit": "pt",
  "written_unit": "mm",
  "panels": {
    "Ground-review": {
      "site_x": ["202", "10000"],
      "site_y": ["180", "9000"],
      "building_x": ["160", "8000"],
      "building_y": ["120", "6000"]
    }
  }
}
```

Provide all four named witnesses for each of one to eight panels, in
`[plot length in PDF points, written dimension in millimetres]` order. Use
positive decimal strings. Convert any explicit imperial dimensions separately
before transcribing them; do not use image pixels in place of PDF points.

```sh
python tools/review_dimension_witnesses.py witnesses.json --sha256 EXPECTED_MANIFEST_SHA256
```

For each panel and each possible anchor, the command computes a uniform scale
and the signed **scaled plot minus written** difference for every witness. In
the fictional example, the building-X scale is 50 mm per point and the scaled
site-X span exceeds its written value by exactly 100 mm. A fractional result
such as `-6000/101` is an exact value in millimetres, not a rounded reading.

A nominal conflict is not a toleranced assessment. Even an exact shared scale
does not approve the site, footprint, or structural grid. The CLI never
chooses a governing dimension, checks original drawings, saves a project or
produces geometry. This tool is separate from marked drawing review.
