# Reviewed five-level slab IFC4 export

The local exporter uses the [marked-vector review profile](marked-vector-stack-review.md)
and its strict slab outline and manifest contract. Install the existing optional
`requirements-ifc.txt` dependency locally. The original PDF and review manifest,
not a detached review report, are required:

```sh
python3.12 -B archi/multi_level_vector_ifc.py \
  "$trial/fixture/holdout.pdf" "$trial/fixture/holdout.json" \
  "$trial/holdout.ifc" --confirm-reviewed-slab-export
```

This produces an IFC4 in millimetres with five explicit building storeys, each
containing one `IfcSlab` with a rectangular swept solid. The first-floor through
void is a separate, subtractive `IfcOpeningElement` hosted by the L2 slab. Its
cutter is padded vertically by 1 mm on either side to make the subtraction
reliable; the in-plane opening dimensions are unchanged. Reopening the IFC
checks the schema, spatial hierarchy, storey placement, native solid geometry,
and void occupancy. The export is local and creates a private, owner-only file
only after verification. An existing destination is never replaced.

Drawn closed footprints and printed spans control the footprint. Heights and
slab thicknesses are supplied as reviewed inputs, not extracted facts. This is
a bounded slab-only interchange, not a general BIM reconstruction, a Revit
family export, a construction-ready model, or a school model. It infers no
walls, columns, materials, or other building components.
