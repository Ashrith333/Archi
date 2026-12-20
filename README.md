# Archi

Archi is an independently built CAD workspace prototype. It converts dimensioned
rectangular-room drawings into editable solid models and coordinated sheets.
It runs on localhost and is not ready for general drawing intake or construction use.

## Run locally

Requires Python 3.12 with a supported CadQuery wheel. Tesseract with English data
is optional for the supported image-only drawing profile.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python tests/sample_drawing.py example.pdf
python archi/app.py --host 127.0.0.1 --port 8765 --data ./local-projects
```

Open http://127.0.0.1:8765 and upload the generated PDF. In the scoped edit panel,
enter `Move D01 300 mm east`, preview the proposed change, then apply it. Download
the STEP, Rhino 3DM, GLB, or 1:50 plan and section sheets. Restore revision 1
to verify history. [Continue in the same project](docs/project-chat.md) with
follow-ups such as `Move it another 100 mm east`.

On the latest revision, open **Interior partitions** to add a nonstructural,
freestanding wall. Specify its mark, X/Y axis, start, end, perpendicular
centerline, thickness and height in local millimetres. Optionally enter a
doorway mark, center along the wall, width and height. Move that doorway or
remove the partition to create another saved revision. See the
[interior partition guide](docs/interior-partitions.md) for the exact fields.

```sh
python -m unittest discover -s tests -v
```

For machine-readable smoke and full release checks, see [local release checks](docs/release-check.md).

For the synthetic measured-courtyard engineering gate, see [local developer acceptance](docs/courtyard-local-acceptance.md). For full workflow oracles and scope, see the [integration ledger](docs/integration-ledger.md).

For revision-pinned spreadsheet handoff, see the [exterior openings CSV guide](docs/exterior-openings-csv.md).

## Scope

- Editable walls, slab, and rectangular openings in a constrained one-storey envelope.
  See the [drawing intake envelope](docs/drawing-intake.md) for evidence, units,
  and rejection behavior.
- Exact, revision-checked opening moves. A bounded local parser previews a single
  plain-English move; it does not guess units or directions, use a model, or commit
  changes itself.
- Browser solid preview with grouped layer selection, visibility, and isolation.
  These are inspection controls; hiding a layer does not edit model geometry.
- STEP, Rhino 3DM, and GLB support **Entire model** or **Visible layers**,
  including active partitions. Rhino 3DM requires the Rhino dependency.
  In supported 3DM profiles, native layer materials are presentation only, not
  finish specifications. Existing courtyard glazing panes and their timber grids
  receive distinct transparent and opaque materials; openings without pane geometry
  do not gain glazing.
- PDF sheets and editable DXF plans include all partitions and their doorway
  gaps. PDF is A3 at 1:50; the section shows the marked A–A cut.
- DXF for re-import preserves an editable snapshot of walls and doorways,
  including interior partitions in Envelope V2. It starts a new project
  without the old revision history. IFC4 export represents partitions as
  typed BIM walls with hosted doorway voids. IFC4 import accepts an eligible
  shell and one freestanding partition with a doorway.
- Exact STEP solids are re-openable in compatible CAD tools. The 3DM adapter
  writes valid closed B-reps on named layers in millimetres. It does not carry
  a Grasshopper feature graph or Archi's parametric edit history. GLB is a mesh
  for viewing, not editable CAD.
- Optional unverified GPT-6.3 Astra extraction cross-check for vector drawings,
  enabled only when `STUDIO_ASTRA_VERIFY=1` and an API key is configured.
  It sends extracted text to the API and can incur charges. Do not enable it on
  confidential drawings without permission. No API calls occur by default.

Native editable 2D DXF plan export and a bounded DXF re-import profile are documented
in the [DXF handoff guide](docs/dxf-handoff.md). For optional IFC4 import and BIM interchange,
see the [IFC4 handoff guide](docs/ifc-handoff.md).
The local [marked five-level vector review](docs/marked-vector-stack-review.md)
checks a narrow, explicitly marked vector-PDF profile without saving a model.

In the latest centered four-room courtyard from an explicit dimensional brief,
with locked exterior and no later geometry or layer protection, **Review a North
room split** shows an unsaved native plan cut. Enter both room labels, the divider
center/thickness and each door center/width/height/floor sill (0 mm). X stations
are whole millimetres east from the southwest origin. Preview and Cancel do not
change the project. To avoid calculating stations by hand, open **Suggest an
equal split** and provide both room names, divider thickness, and common
clear door width and height. The suggestion looks for equal clear areas
within one millimetre of divider placement. It only fills the manual fields
if you choose **Use these measurements**. It does not preview for approval
or save; an infeasible measurement set is refused.

**Review a West room split** is a separate, read-only option for the same
centered measured profile when the exterior entrance isn't on the West.
Specify the divider and both walk doorways on local Y. Their clear spans
and jambs must fit entirely onto the existing West walk, not its corners.
Preview itself never alters the project. If you want to keep the West
split, use **Prepare a West Save**, acknowledge its limits, and approve
separately to append a revision in the same project. The saved West revision
offers its own Plan, STEP and GLB. On an eligible saved South-entry West
split, **Move the West divider** allows one exact whole-millimetre north/south
move, separately previewed and approved. Both West walk doorways, the
exterior and the open court stay fixed. Other West edits and restore are
unavailable; there is no North divider tool, West A3, DXF or IFC. Earlier
revisions still reopen in History. These single-wing Save tools do not combine
North and West; see the separate opt-in six-room workflow below.

**Review an East or South split** offers the same measured read-only
concept for either eligible wing, with separate openings onto its own
covered walk. East uses a local Y station; South uses local X. Switching
the choice clears entered measurements. The currently used exterior entry
wing and a split that does not fit its actual walk are excluded. These
options do not save revisions or change project files.

On the eligible locked South-entry profile, the **North + West six-room
preview** reuses both independently reviewed drafts without retyping.
It checks six distinct rooms, the four real walk openings and the original
court and perimeter. Preview itself never saves, approves or exports.
The default workspace offers only this combined preview. The separately
opted-in local [six-room Save](docs/six_room_composite_save.md) creates one
terminal view-and-export-only revision after a distinct approval. Its
optional [editable derived plan DXF](docs/six_room_derived_dxf.md) uses the
sealed STEP and never changes History or the model. The
single-wing Save routes remain separate. See [the six-room preview scope](docs/six_room_north_west_preview.md).
An optional [balanced two-wing suggestion](docs/balanced_six_room_suggestion.md)
prefills both measured drafts from four room names and shared opening sizes;
it never saves the project.

After reviewing a North split, acknowledge the editing and restore limits, then select
**Save five-room revision** to append it in the same project. It has a native
Plan, 3D, STEP, GLB, SVG and up to eight separately approved moves of the same North divider. In **Move the North
divider**, try “Move the divider between Music Room and Guest Room 420 mm east,”
using your exact saved room names. Phrases like “Nudge the shared wall
between Music Room and Guest Room eastward by 12 centimetres” are also supported.
If only the unit or only east/west is
missing, answer that question without retyping the move. A reply applies only
to the same current locked revision, can be used once, and only opens the
usual measured Preview. Cancelling, switching revisions or projects, or
waiting three minutes expires the question. Nothing is saved by a reply.
**Save divider move** separately appends a revision in the
same project, or Cancel leaves it unchanged. Both walk doorways, the exterior,
and the open court stay fixed. These bounded sentence formats are not a general AI editor. The current
five-room revision shows its remaining divider moves; only approved saves count.
Separately, **Move a North walk doorway** lets you choose either one of the
two actual openings by its saved room label, provide a positive whole-millimetre
distance and east/west direction, and separately Preview and Save. One approved
doorway move is available per saved North split, independent of the eight
divider moves. It changes only the selected opening in the North walk wall.
See [North walk doorway move](docs/north_walk_door_move.md) and the optional
[exact-sentence North composer](docs/north_room_composer.md).
For an
editable 1:1 mm cut of any supported saved five-room revision, use
[Derived plan (DXF)](docs/five_room_derived_plan.md). It is generated from the
selected sealed STEP, not a DWG, sheet, or model that can be re-imported to edit
in Archi. Eligible five-room revisions also offer a single vector
[A3 measured plan (PDF)](docs/five_room_a3_plan.md) at fixed 1:50. It has exact
overall and doorway dimensions; out-of-fit models aren't scaled to fit.
[Room labels and Open court](docs/five_room_a3_labels.md) come from that exact
saved North revision. The print notes any labels omitted for space or font
support; the original project names are preserved.
Five-room revisions do not support restore, general drawing sets, IFC, or
portable copies. History still opens prior plans and V1 drawing sets, which are
generated from their stored revisions rather than frozen as PDF files.

A separate [measured courtyard DXF authoring profile](docs/courtyard-authoring-dxf.md)
checks independently drawn plan rectangles and explicit height notes before
creating a new editable courtyard with the exterior locked. The Plan reference
overlay and presentation DXF are not authoring inputs.

Archi does not support arbitrary PDFs or DXFs, native Revit/Grasshopper interoperability,
or construction-grade documents yet. The local service has no account or tenant
isolation; do not expose it publicly. Third-party benchmark materials and
credentials are not part of this repository.

See [exact section viewing](docs/sections.md), [workspace design and handoff](docs/workspace-design.md),
[verification and build choices](docs/engineering-baseline.md), [written brief](docs/written-brief.md), [exact measurements](docs/measurements.md), [saved projects and history](docs/project-history.md), [revision comparison](docs/revision-comparison.md), and
[public release gates](docs/release-gates.md).

For a local walkthrough, see [the simpler workspace acceptance scenarios](docs/simpler_workspace_acceptance.md). See also [working on a measured villa](docs/integrated_villa_workflow.md). For a matching locked rectangular concept, an opt-in [two-room layout preview](docs/locked-layout-preview.md) compares measured alternatives without saving. [DXF intake guidance](docs/drawing-intake.md) explains how to recognize an L-shaped drawing and manually select the same file in the separate measured workspace.

### Optional local measured workspaces

These are opt-in loopback launchers with their own private data folders. They
do not add tools to the ordinary Archi workspace and are not hosted demos.

- [Measured L, original read-only workspace](docs/measured_l_experimental.md):
  manual coordinates or two explicitly selected DXF contours, with STEP and
  editable 1:1 plan DXF. Existing projects aren't migrated.
- [Measured L/U archive workspace](docs/measured-l-v2-experimental.md): new
  measured projects with pinned downloads and signed, scope-limited interior
  edits. See [U patio input](docs/measured_u_patio_experimental.md),
  [U interior revisions](docs/measured_u_partition_experimental.md), and
  [editable plans from L revisions](docs/measured_l_v2_derived_plan.md).
- [Measured two-level rectangular workspace](docs/measured_two_level_experimental.md):
  locked geometry with native STEP and optional bounded IFC4 export/recovery.
  The IFC workflow is for the verified measured profile, not arbitrary BIM
  import or a Revit migration.

The optional [terminal six-room IFC4 handoff](docs/six-room-ifc.md) exports concept spaces and hosted unfilled openings, not door leaves or native Revit files.

### Reviewed bilevel PNG T-junction (local CLI)

This narrow workflow models one horizontal interior wall spanning a rectangular closed shell and one south branch ending at its face. It needs an uncropped, axis-aligned 1-bit PNG (at most 256 pixels on each side, with a white margin), two independently known exterior dimensions, and both explicitly reviewed doorway gaps. It does not replace the editor's PNG intake.

Example for a matching 9000 × 6800 mm test drawing (replace all input values for your own reviewed source):

```sh
python tools/review_raster_south_butt.py review plan.png \
  --dimensions-mm 9000 6800 2750 155 2070 \
  --intent horizontal-spanning-plus-south-butt \
  --d01 54 56 72 60 --d02 109 91 113 109
```

The five dimensions are exterior width, exterior depth, wall height, slab thickness, and common doorway height in millimetres. Gap boxes use source pixels, top-left origin, with right and bottom edges excluded. Inspect the JSON and rerun with `export` plus `--review-sha256 <review_sha256> --output-dir <new-directory>`. The digest binds the reviewed bytes and inputs; it is not an authority signature. Export writes a STEP solid model, Archi typed DXF, and the review JSON after reopening and validating both outputs. The source is unchanged. IFC, photo recognition, arbitrary wall layouts, and construction verification are not supported. The pixels cannot resolve concealed wall overlap: the exact butt joint is a reviewer-declared modeling choice.

### Review the effect of wall thickness on one clear span

`python tools/review_wall_clearance.py drawing.pdf review.json` compares nine combinations of room face, wall centerline, and opposite face for two opposed straight walls. It prints JSON and does not write a model, change a drawing, or choose an option. The input is a manual transcription, not extracted or verified CAD evidence. Use the original source digest (for example, `shasum -a 256 drawing.pdf`).

```json
{
  "profile": "archi-wall-clearance-review-v1",
  "source_sha256": "<original drawing SHA-256>",
  "units": "mm",
  "span_axis": "x",
  "association": "reviewer_declares_opposed_parallel_walls",
  "clear_span_mm": "4340",
  "walls": [
    {"id": "W01", "side": "low", "current_mm": "229", "proposed_mm": "200"},
    {"id": "W02", "side": "high", "current_mm": "114.5", "proposed_mm": "200"}
  ]
}
```

Use `x` or `y` and list the walls in low-to-high order along that axis. On **each** wall, a positive movement points into the room. A result of `nonpositive_clear_span` has no proposed clearance. Source hashes bind the bytes, not the accuracy of the transcribed measurements. This comparison does not check other rooms, the footprint, structural alignment, building regulations, or construction readiness.

#### IFC4 lift occurrence with a separately assigned type

In the local, read-only lift-door report, add `--include-typed-occurrences` to include an occurrence whose own type is unset and whose one explicit IFC transport type is `ELEVATOR`:

```sh
python tools/review_ifc_lifts.py model.ifc --sha256 <recorded-sha256> --include-typed-occurrences
```

The report identifies the assigned type and assignment relationship and continues to require supported direct door and opening-host records. Multiple, incompatible, and contradictory type records remain unresolved. An object name or a shared floor is not evidence of a door link. The default report is unchanged. Neither mode determines landing coverage, served floors, installation, or building compliance.

To read direct door boundary records for reviewer-selected spaces in IFC4, run
`python tools/review_ifc_space_doors.py model.ifc --sha256 <recorded-sha256> --space-guid <IfcSpace-GlobalId>`.
Repeat `--space-guid` for more spaces. Designation is the reviewer's, not a
classification inferred from the model. The report does not resolve opposing
boundaries, access, or compliance; a missing record does not establish missing access.
