# Marked plan opening evidence (local prototype)

The read-only Python entry point `review_vector_stack_opening_evidence(pdf, envelope)`
checks one opening marker in one measured straight interior wall. For local use:

```sh
python3 tools/review_vector_stack.py original.pdf evidence.json --opening-evidence
```

This mode cannot be combined with `--wall-evidence`. Successful evidence is
JSON on standard output. Refusal exits with status 2, emits no JSON report,
and creates no output files. The tool does not
generate or modify geometry. It is not an arbitrary drawing reader or a symbol
recognizer, and it does not determine whether the opening is a door, window,
passage or physical absence of material.

The envelope accepts exactly:

- `profile`: `reviewed-vector-stack-host-opening-v1`
- `wall_review`: the complete `reviewed-vector-stack-walls-v1` envelope, whose
  nested digest must match the original marked PDF including its opening marks
- `opening`: exactly `panel`, `level`, `offset_mm` and `width_mm`

The panel must be bound to just the named level. For a wall aligned with X, offsets
increase with X, starting from the wall rectangle's lower X coordinate; the Y rule
is analogous. Numeric inputs are bounded exact decimals represented as strings.

The PDF contains all base marks plus exactly two visible black line strokes
perpendicular to the wall axis. Each goes from one lateral face to the other
at the stated offset and at offset plus width. Both jambs must be at least
1 mm inside their respective wall ends, and width must be at least 1 mm.
These numbers separate measurable marks in this profile; they are not design
or construction tolerances. The host crop must also contain one exact caption
`OPEN B L2 MM 800 950` for panel B, level L2, offset 800 mm, width 950 mm,
with the applicable values in the actual file. No third jamb, missing stroke,
skew, unmatched mark or repeated caption is acceptable. The existing closed
measured wall rectangle is an evidence boundary; it is not interpreted as a
material solid or cut wall.

A successful review reports `evidence_only`, `can_generate_geometry: false`,
and the panel, level, axis and longitudinal offsets. Neither Sill/Head heights,
opening purpose, wall material removal, hardware, clearance nor regulatory
compliance can be obtained from this contract. Levels repeated by one typical
panel do not authorize cloning a discrete opening.
