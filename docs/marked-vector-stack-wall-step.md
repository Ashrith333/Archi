# Local STEP export for explicitly reviewed wall rectangles

This optional workflow accepts only the
[marked wall evidence profile](marked-vector-stack-walls.md). Review the original
PDF and wall manifest under that profile first. Then provide a **separate** height
authority JSON and use a new output path:

```sh
python3.12 archi/multi_level_vector_wall_step.py drawing.pdf wall.json heights.json walls.step --confirm-reviewed-wall-export
```

The authority has these exact fields (illustrative values, not design defaults):

```json
{
  "profile": "reviewed-wall-height-authority-v1",
  "wall_manifest_sha256": "<canonical SHA-256 of reviewed wall.json>",
  "height_mm_by_level": {
    "L1": "2840", "L2": "2650", "L3": "2800", "L4": "2760", "L5": "2700"
  },
  "top_floor_ceiling_elevation_mm": "14720"
}
```

To compute the digest in a trusted local workspace, canonicalize the parsed wall
manifest as compact JSON with sorted keys and hash the UTF-8 bytes:

```sh
python3.12 -c 'import hashlib,json,sys; x=json.load(open(sys.argv[1])); print(hashlib.sha256(json.dumps(x, sort_keys=True, separators=(",",":"), allow_nan=False).encode()).hexdigest())' wall.json
```

The digest binds this height authority to the complete planar manifest, including
its original PDF digest and reviewed slab levels. It is not a signature or proof of
reviewer identity. All five wall heights are explicit positive millimetre strings;
none come from the PDF or default to the full storey. Wall bases are the stated
slab tops. L1–L4 wall tops may be at or below the next slab underside; L5 requires
its own stated ceiling elevation. The exporter rechecks original drawn and written
wall evidence, including the floor void and footprint, before geometry.

The output is a millimetre STEP BRep compound of five separate rectangular
interior wall solids, one at each reviewed level. After writing, the tool reopens
the native STEP and verifies units, closed topology, positions, bounds and volume.
The five solids are independently selectable, but no parametric wall history, IFC,
slabs, openings, load-bearing classification or building approval is represented.
A refusal does not publish an output; an existing path, including a dangling
symlink, is never overwritten. This does not support arbitrary drawing conversion.
