# DXF handoff

Archi has two full-revision DXF exports. Layer visibility affects the 3D
viewport and scoped solid exports, not these DXFs.

- **DXF plan**: native layered 2D drawing linework for other CAD programs.
  Exterior walls and freestanding interior partitions show their opening
  gaps. Partition lines stay separately editable on named layers. This file
  is not a 3D B-rep, parametric feature graph or Archi import file.
- **DXF for re-import**: an editable DXF envelope with a footprint,
  geometric opening markers, and written height/slab data. Upload this
  file to rebuild an eligible shell model. Envelope V1 has no partitions,
  so Archi disables this export on revisions with active partitions instead
  of omitting them. For 3D geometry choose STEP or Rhino 3DM instead.

## Input contract: Archi Envelope V1

This is a bounded interoperability profile, not an arbitrary DXF-to-BIM
converter. Author an **ASCII DXF R2000 through R2018** in model space. Set
`$INSUNITS` to inches (1), feet (2), millimetres (4), centimetres (5), or
metres (6). All dimensions use that unit; Archi converts to millimetres.
Do not include entities on unrecognized layers or in layouts.

| Layer | Required geometry or data |
|---|---|
| `ARCHI_OUTLINE` | One closed, straight, axis-aligned rectangular LWPOLYLINE on the XY plane; outside southwest at (0,0). |
| `ARCHI_NOTES` | Plain TEXT entities containing the data below, one note per entity. |
| `ARCHI_OPENING_D01`, etc. | One straight LINE per opening, on the named exterior wall's outside edge at zero elevation. The ends define clear width and centerline. |

Example notes for a millimetre drawing:

```text
ARCHI ENVELOPE V1
FFL=0
WALL_THICKNESS=200
WALL_HEIGHT=3000
SLAB_THICKNESS=180
OPENING D01 HOST=SOUTH HEIGHT=2100 SILL=0
OPENING W01 HOST=EAST HEIGHT=1100 SILL=900
```

Use `OPENINGS=NONE` instead of opening notes and lines for a solid envelope.
The profile assumes one storey and one rectangular footprint; it does not
accept block instances, arcs, arbitrary CAD annotations, DWG, or unlabelled
vertical dimensions. A missing unit, geometric mismatch, or conflicting note
fails before creating a project. Use a separate copy when preparing exchange
DXF from a production drawing.

HTTP callers can upload the DXF as the multipart field `dxf` on
`POST /api/projects`. For a specific accepted revision, request
`/api/projects/{id}/export/dxf?revision=N` for a plan or
`/api/projects/{id}/export/dxf-model?revision=N` for re-import.
See the [ezdxf LWPOLYLINE documentation](https://ezdxf.readthedocs.io/en/stable/dxfentities/lwpolyline.html)
for the native rectangle entity.

## Verified handoff

An independently authored centimetre DXF imported into exact millimetre
solids on all four walls. The exchange file round-tripped both before and
after a scoped door edit; independently reopened STEP matched expected solid
geometry and opening voids. Chromium also exercised PDF → DXF download →
DXF upload → STEP, with unchanged geometry on the final readback.

A separate parser reopened the presentation plan and checked the native
wall layers and actual gaps. Invalid, unitless, incomplete, or out-of-profile
uploads did not save a project. This is file-based validation, not a full
AutoCAD Desktop test or proof that arbitrary DXF imports work.
