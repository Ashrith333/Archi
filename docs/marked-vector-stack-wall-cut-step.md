# One reviewed wall through-opening in STEP

This local opt-in command writes five separate interior wall solids in
millimetres. Exactly one wall has an elevated rectangular through-opening;
the other four are intact. It does not classify the opening, infer a door or
window, or certify access, clearance, structure, or compliance.

Use four inputs: the original marked PDF, its complete hosted-opening plan
manifest, the separate wall height authority, and a new opening height
authority. The source must pass the existing marked plan review, including
its unique level/host, printed position/width, and both full-depth jamb marks.

The opening height authority has exactly these fields:

```json
{
  "profile": "reviewed-wall-opening-height-authority-v1",
  "opening_manifest_sha256": "<canonical complete hosted-opening manifest SHA-256>",
  "wall_height_authority_sha256": "<canonical wall height authority SHA-256>",
  "sill_offset_mm": "600",
  "header_offset_mm": "2100"
}
```

For these hashes, encode JSON with sorted keys, no insignificant whitespace,
the Python JSON default ASCII escaping, and UTF-8. The wall height authority
must reference the canonical nested `wall_review` manifest inside the complete
opening manifest. That nested manifest also references the exact original PDF
bytes. Hashes pin the reviewed inputs to each other; they do not establish that
someone has signed, surveyed, or approved the content.

Supply sill and header as **measured positive offsets from the host wall's
base**, not world elevations. At least 0.01 mm of material must remain below
the sill and above the header; the opening itself must have at least 0.01 mm
height. These thresholds are geometry safeguards, not design guidance. A
floor-level notch, top notch, or a semantic door/window is out of scope.

```sh
python3.12 -B archi/multi_level_vector_wall_cut_step.py \
    drawing.pdf opening.json wall-heights.json opening-heights.json     new-wall-cut.step --confirm-reviewed-wall-cut-export
```

The command refuses a pre-existing output and does not alter the source files.
The STEP file is kept only after native reopening verifies declared millimetres,
five closed solids, expected dimensions and volumes, an empty through-opening,
and the four expected material regions of the cut wall. The output has no
slabs, native BIM parameters, or IFC relationships.
