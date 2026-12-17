# Measured wall plan evidence from marked vector panels

This local CLI mode adds one explicit interior wall outline to each of the
three [marked-vector stack](marked-vector-stack-review.md) panels. It does
not recognize walls from hatch, color, approximate dimensions or pairs of
unlabeled lines, and is not for arbitrary project drawings.

The versioned review envelope contains:

- `profile`: `"reviewed-vector-stack-walls-v1"`
- `stack`: the complete existing measured slab-stack manifest for the
  **same PDF bytes**, including the source digest and explicit level binding
- `walls`: exactly the keys `A`, `B`, and `C`. Each value has
  `outline_pt` (four paper coordinates `[x0,y0,x1,y1]`),
  `written_origin_mm` (two local millimetre coordinates), and
  `written_size_mm` (X size and Y size). All numbers are bounded decimal
  strings. The local origin is the bottom-left of the measured slab outline
  in that panel, not its crop or a surveyed site coordinate.

Each panel must show a separate visible, black stroked wall rectangle and
literal horizontal captions, for example `WALL A ORIGIN MM 1000 1200` and
`WALL A SIZE MM 3400 200`. The independent written dimensions, explicit
rectangle and that panel's calibrated grid must agree. Outlines are checked
within the PDF extraction tolerance used by the slab review. Each wall is a
straight rectangular plan footprint well inside its associated slab, at
least 1 mm clear of the slab perimeter and any assigned void. That small
margin is a parsing/profile constraint, **not** a design clearance.

Run the standalone synthetic witness example:

```sh
trial="$(mktemp -d)"
python3.12 -B tests/test_multi_level_vector_wall_evidence.py "$trial/fixture"
python3.12 -B tools/review_vector_stack.py \
  "$trial/fixture/drawing.pdf" "$trial/fixture/manifest.json" --wall-evidence
```

Output is read-only JSON with one measured outline per panel and the
panel's explicitly declared level IDs. It does not infer wall height,
bearing role, connections or any construction detail. No new project or
geometry is written. The normal slab review and STEP/IFC exporters do not
accept the wall envelope or silently ignore its marks. This opt-in mode
does not add wall export or change the browser review.
