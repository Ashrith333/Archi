# Typed IFC4 with a reviewed wall and slab opening

This opt-in local profile combines a marked five-storey PDF, its opening review
manifest, and separate wall and opening height authorities. Reuse the input
contracts in [opening evidence](marked-vector-stack-opening-evidence.md) and
[reviewed wall cut STEP](marked-vector-stack-wall-cut-step.md).

```bash
python3.12 -B archi/multi_level_vector_hosted_void_ifc.py \
  drawing.pdf opening.json wall-heights.json opening-heights.json new-stack.ifc \
  --confirm-reviewed-hosted-voids
```

Requires local PyMuPDF, CadQuery and optional IfcOpenShell. The IFC4 file uses
millimetres and contains five typed storeys, each with one slab and one interior
wall. The first-floor slab void and the one reviewed wall void are separate
`IfcOpeningElement` objects, each with its own `IfcRelVoidsElement` and host.
The wall void spans the wall thickness, with a small cutter pad into open air
on either face. Canonical reviewed opening bounds, not padded cutter bounds,
are reported. Opening elevations are offsets above the wall base for the
explicit, bound sill and header authority. No door or window is inferred.

Before writing, the tool reopens the serialized IFC in native geometry,
verifies both physical voids, retained material, placement and expected net
volumes, and rejects wrong hosts, stale evidence or out-of-range dimensions.
An existing destination, including a symlink, is not overwritten. The output
is private and local. This is not a general drawing importer, installation
detail, native RVT file or construction/compliance check.

The JSON report also records a read-only section through the wall centre from
the reopened IFC. It lists the fixed plane coordinate, the horizontal and
vertical axes, the outer and enclosed opening bounds in that order
(horizontal minimum, Z minimum, horizontal maximum, Z maximum), and the net
cut area. It is one checked section of the documented wall, not a drawing,
a slab cut, a general viewer, or independent dimension authority.
