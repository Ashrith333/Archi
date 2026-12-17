# Reviewed marked slabs and uncut walls in local IFC4

This opt-in tool accepts the same marked vector PDF and wall manifest documented in
[measured wall evidence](marked-vector-stack-walls.md) and the separate, explicit
height-authority JSON from [wall STEP export](marked-vector-stack-wall-step.md):

```bash
python3 archi/multi_level_vector_wall_ifc.py drawing.pdf wall-review.json heights.json new-stack.ifc \
  --confirm-reviewed-walls-and-slabs
```

Requires local PyMuPDF, CadQuery and optional IfcOpenShell. The exporter reopens the
original marked PDF, checks the reviewed data and the manifest binding, and
rejects unauthorized heights rather than inferring them. An existing path is
never replaced. The output is a private, millimetre IFC4 file with the
footprint and level authorities from that bounded review.

The IFC includes one typed slab and one uncut interior wall for each of five
storeys. A single through-opening is hosted on the L2 slab only. Serialized
shape, placement, volume, membership, and void checks run before writing the
result. The model cannot carry inferred doors, additional walls or columns,
wall openings, materials, or a construction or compliance finding.
No browser route or project-store changes are included.
