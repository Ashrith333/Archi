# Review a marked five-level vector sheet

For the local browser check, see [review a marked drawing in Archi](marked-vector-stack-browser-review.md).
For a typed five-slab IFC4 handoff, see [marked stack IFC export](marked-vector-stack-ifc.md).

This read-only, local CLI checks a deliberately narrow drafting profile. It
does not import arbitrary PDFs, choose a drawing scale, or generate geometry.
It does not store source bytes, save a project, infer slab thickness or heights,
or check that a drawing reflects actual construction.

With the project's Python dependencies installed, run this synthetic example
from the repository root:

```sh
trial="$(mktemp -d)"
python tests/multi_level_vector_fixture.py "$trial/fixture"
python tools/review_vector_stack.py "$trial/fixture/holdout.pdf" "$trial/fixture/holdout.json"
```

The fixture generator also creates rejected examples, for instance:

```sh
python tools/review_vector_stack.py "$trial/fixture/missing-footprint.pdf" "$trial/fixture/missing-footprint.json"
```

A failed review exits with code 2 and an explanation on stderr, with no
partial review on stdout. The generated inputs are fictional and may be
inspected directly.

## Input profile

Use only locally trusted files. The candidate checks one original, unrotated,
non-raster PDF page with three non-overlapping rectangular plan panels: A, B
and C. Their paper placement and scales can differ. Each panel must include:

- One black rectangular outline for the crop and a second, separately drawn,
  closed rectangular **slab footprint**, strictly inside the crop. The
  footprint must lie exactly on the outer grid stations and contain its
  own visible `SLAB FOOTPRINT` caption. A crop or grid alone is not a slab edge.
- Two sets of three grid strokes, each spanning the crop. The two adjacent
  spans in each axis have a separate printed caption: `X MM <span1> <span2>`
  or `Y MM <span1> <span2>`. All spans must establish the same scale per panel, and
  the written spans must agree across panels.
- One visible panel/level caption such as `PLAN C LEVELS L3,L4,L5`. All five
  reviewed level IDs are bound to their source panels. A panel can repeat;
  the panel carrying the single slab void must be unique to its named level.
- One closed, fully internal rectangular void on that panel with a visible
  `VOID <level>` caption inside the outline. It is never copied to other levels.

Use separate, horizontal, opaque ASCII mark captions in standard unembedded
Helvetica or Courier. Raster objects, fills, annotations, optional layers,
unrecognized vector marks and extra text are outside this profile.

## Review authority

The companion JSON must pin the original PDF SHA-256, its exact one-based page
and paper-point bounds, and explicitly give the three panel crops, plotted
stations, literal written dimensions, millimetre grid, level-to-panel bindings,
and void coordinates. For example fields, inspect the generated `holdout.json`.
JSON coordinates are bounded decimal strings, not binary floating-point values.

Plan evidence is checked against the actual closed outlines, captions, and
grid strokes in the supplied PDF. Vertical information is different:
elevation and slab thickness for `L1` through `L5` are separately reviewed
inputs. The CLI checks their ordering and non-overlap; it does not extract them
from the drawing. It uses a shared local origin, not building survey coordinates.

The report keeps these evidence categories separate. Its exact millimetre values
are canonical rational strings such as `"8400"` or `"44196/5"`. A successful
report is evidence only, not an approval or model save. There is no override for
inconsistent or ambiguous source marks.

## Optional local slab-only STEP export

After deciding the supplied elevations and thicknesses are appropriate, give
the **original PDF and the original manifest** to the opt-in native exporter.
Pass an explicit confirmation and a new output path:

```sh
python3.12 -B archi/multi_level_vector_step.py \
  "$trial/fixture/holdout.pdf" "$trial/fixture/holdout.json" "$trial/holdout.step" \
  --confirm-reviewed-slab-export
```

The exporter revalidates both inputs; a read-only review result is not an
authorization token and cannot replace the original manifest. This native
profile exports exactly five closed rectangular slab solids in millimetres,
with the through-opening on the first floor (`L2`) only. With the staged STEP
reopened and verified, the tool creates an owner-only `0600` output without
replacing an existing path. It creates no Archi project and does not produce
walls, columns, other building components, or a construction-ready model.
