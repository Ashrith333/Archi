# Offline IFC transfer receipt

A local audit, not an IFC converter. With the project's optional `requirements-ifc.txt` installed:

```sh
python tools/review_ifc_transfer.py original.ifc converted.ifc
python -m unittest discover -s tests -p test_ifc_transfer_receipt.py
```

The command opens two ordinary local STEP IFC files (up to 32 MiB each), hashes the bytes it actually parses, and prints deterministic JSON. It neither uploads nor mutates either model. It reports walls (including wall subtypes), slabs, building storeys, openings and hosted-void relationships. It pairs entities by exact GlobalId across either file's entire IfcRoot index. Duplicate or malformed IDs stop the receipt. Hosted-void endpoint pairs are compared separately so regenerated relationship IDs don't look like lost hosting when both endpoint IDs survive. A same-ID class change is reported as such. Retained records show differences in IFC class, name, declared storey elevation normalized to mm when available, or hosted-void endpoints. A blank declared elevation is not evidence of where the storey is actually placed.

An unmatched source ID is **not found**, not necessarily deleted. The exporter could regenerate it, omit it or replace it. Equal names, elevations or positions do not prove identity. The audit does not compare geometry, placements, containment, materials, tolerances, application editability, or construction compliance, and does not replace full IFC validation.

## Verified synthetic round trip

| IFC records | Source IFC4 | Destination IFC4X3 | Exact matching IDs |
|---|---:|---:|---:|
| Walls | 5 | 4 | 4 |
| Slabs | 5 | 4 | 4 |
| Storeys | 5 | 5 | 4 |
| Openings | 2 | 0 | 0 |
| Hosted-void relationships | 2 | 0 | 0 |

The exact L2 wall and slab IDs were absent in the destination along with their opening IDs and both host-opening endpoint pairs. Both sets of four retained element IDs had names changed (walls to `Imported wall`, slab names removed). The original L1 and destination Level 1 had equal declared elevation but different IDs, so they were left unmatched. An independent converter-stage trace said one wall and one deck were left in the linked model; that is trace evidence, not a conclusion inferred from comparing the IFCs alone. This is one synthetic test, not general MutinyBIM compatibility.

- Source SHA-256: `676d322b2601b9ff7720ea71a956452222af5104c0238b9083374f4238a06911`
- Destination SHA-256: `109e2642ae04c1701a623a2e5bf38dbf9cf1ca377b847ae20279391764f07d88`
