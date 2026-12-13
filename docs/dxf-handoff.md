# DXF handoff

Archi has two full-revision DXF exports. Layer visibility affects the 3D
viewport and scoped solid exports, not these DXFs.

- **DXF plan**: native layered 2D drawing linework for other CAD programs.
  Exterior walls and freestanding interior partitions show their opening
  gaps. Partition lines stay separately editable on named layers. This file
  is not a 3D B-rep, parametric feature graph or Archi import file.
- **DXF for re-import**: an editable DXF envelope with a footprint,
  geometric opening markers, and explicit height/slab data. V1 carries a
  shell; V2 also carries freestanding partitions and their doorway
  markers. Upload it to start a new project from this snapshot. Revision
  history, removed-object marks, and the source project ID are not
  transferred. For 3D geometry choose STEP or Rhino 3DM instead.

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

## Input contract: Archi Envelope V2

V2 uses the same exterior outline and annotations, with the single header
`ARCHI ENVELOPE V2` and at least one interior partition. Do not combine
V1 and V2 headers. All native line coordinates and note dimensions use
the file's explicit `$INSUNITS`. For the exterior only, retain
`OPENINGS=NONE` if no exterior opening exists.

| Layer | Additional geometry or note |
|---|---|
| `ARCHI_PARTITION_P01` | One straight model-space LINE at Z=0 on the partition centerline, parallel to X or Y. Its endpoints define start and end. |
| `ARCHI_PARTITION_OPENING_D02` | Optional single LINE for the doorway's clear span, collinear with its host partition, at Z=0. |
| `ARCHI_NOTES` | One `PARTITION P01 THICKNESS=120 HEIGHT=2600` record per partition. |
| `ARCHI_NOTES` | One `INTERIOR_DOOR D02 HOST=P01 HEIGHT=2100` record per interior doorway. |

For example, an X-oriented partition centerline may run from (800,2400)
to (6000,2400), with a doorway marker from (3050,2400) to (3950,2400).
This is a 900 mm doorway in a millimetre drawing. Partition and doorway
marks must be unique in their respective model namespaces. Partition
doorway marks cannot duplicate exterior opening marks. Geometry must
remain strictly inside the clear exterior, as in
[the partition editor](interior-partitions.md). Unsupported overlaps,
off-axis or off-host markers, missing notes and ambiguous units fail
before a project is created. Used V2 layers must be registered, on,
and thawed; extended DXF data is not part of this profile.

DXF plan linework is meant for viewing and drafting, not re-import.
Archi records the source Envelope version, length unit and normalization
factor for a successfully imported project; its rebuilt solids use mm.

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

## Envelope V3: one measured spanning divider

Envelope V3 is a separate, opt-in profile for an orthogonal one-storey shell
with one interior divider and one threshold-free rectangular doorway. Use
the same exact layers and notes as V2, with `ARCHI ENVELOPE V3` instead of V2
and a single `SPANNING_PARTITION P17` note matching the partition mark.
Do not supply other partitions. The divider must run precisely between
opposite inner exterior wall faces, in X or Y, with positive corner
clearance. The importer never snaps the end stations. A butt end cannot
cross or touch the plan projection of any exterior opening on its host,
even if the opening is above the divider. No room names, room geometry,
structural detail, or door leaf is inferred.

The ordinary DXF upload creates the first revision with the exterior locked.
Review a signed doorway move in chat with its exact mark, distance, units
and along-wall direction; the exterior stays locked. The typed partition
controls cannot create or remove a spanning divider. Existing V1/V2
freestanding geometry rules are unchanged.

`dxf-model` exports a normalized millimetre V3 drawing for re-import as a
new project, not a transfer of project history. The separate projected DXF
and PDF are plan documentation, not authoring inputs. This profile does
not infer an editable layout from an untagged DXF, DWG or survey.

## Envelope V4: one perpendicular branch

V4 adds a single branch to the V3 spanning divider. Replace the profile note
with `ARCHI ENVELOPE V4`, retain `SPANNING_PARTITION P17`, and add exactly one
`BRANCH_PARTITION P18 HOST=P17` note. Each distinct partition gets its own
unchanged centerline, thickness, height and doorway records. The branch
must be perpendicular and must run from an exterior inner face to the
nearest spanning-divider face, without a gap or crossing. The branch may
not exceed the host's height. Its contact band must stay clear of the
host ends and of any doorway on the spanning divider or any aperture on
the exterior contact wall. Moving an opening cannot invalidate the contact.

The exterior starts locked. Openings may be moved using the same explicit
review and save flow; typed controls cannot add or remove authored dividers.
Normalized V4 DXF retains both topology notes for re-import into a separate
project. Export refuses a normalized file if re-reading it cannot recover
the exact supported dimensions and geometry; it never rounds the project.
Display-only assemblies are not part of the authoring exchange. No joined B-rep, door leaf, room labels, structural details, extra
dividers or arbitrary DXF linework are inferred.
