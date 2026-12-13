# Iterative design acceptance

Judge Archi on a complete project workflow, not an isolated button or prompt.
Use a new synthetic benchmark, not a private design from another product.

## Benchmark sequence

1. **A written brief**: Ask for a one-storey courtyard house on an identified
   test plot, with enough sleeping places for a small group. Leave approach,
   surveyed levels, required setbacks and drainage unresolved. Archi should
   distinguish user requirements, assumptions and unresolved site data. Its
   first concept should make rooms and circulation explicit and check the
   footprint, courtyard, access and the stated occupancy.
2. **A plain-English revision**: Ask for a traditional treatment of the
   windows without supplying object IDs. Archi should resolve the relevant
   window set from the current saved project and propose an understandable
   change. It must preserve locked opening sizes, walls, footprint and
   circulation unless the user explicitly enables changes to them. Review
   visual differences before committing a new revision to the same project.
3. **A handoff from the current model**: Ask for dimensioned plan, elevation
   and sections from the saved design. Each view and export should identify
   its source revision, units and plot scale, and dimensions should be
   measured from the validated geometry. Distinguish design measurements
   from survey or construction data. Reopen each advertised file before
   claiming successful handoff.
4. **Revisit a decision**: Reopen an older saved version in read-only view,
   compare it to the current version, and restore it as a new revision.
   Reopen the app and resume the latest context without re-uploading a file.

## Design rules

- Summarize the active brief, assumptions and locks as structured project
  state. Persist decisions and validation results alongside immutable
  revision IDs. Do not rely on replaying a private raw conversation.
- Start from the committed revision, resolve user intent into exact,
  allowlisted operations, preview, validate, then commit only the approved
  operation. Ask a narrow clarification before a consequential ambiguous
  change. Reject failures without altering the saved model.
- Surface a short, factual activity record: reviewed inputs, assumptions,
  proposed scope, validation, saved revision and generated artifacts. A
  failed solve and its recovery are useful when they affect the outcome;
  internal deliberation and routine calls are not the interface.
- Keep the drawing central, a plain-language composer readily available, and
  only the relevant inspector open. Detailed activity, layer controls, exact
  settings and comparison stay on demand. Clearly distinguish an unsaved
  preview, latest revision, and read-only history.

## Verified slice and remaining gaps

- Existing projects support exact individual and grouped opening moves,
  structured project assumptions, reviewed previews, immutable history and
  opt-in exterior protection.
- Try `Apply timber grid to W37` or `Apply timber grid to the windows on
  the north wall` on a supported model. The explicit 3-by-2 timber-grid
  preset adds a solid inside up to two eligible openings; it does not change
  their dimensions or add glazing. The frame follows its host on a later
  move. Changing the visible exterior still requires an unlocked project.
- Framed revisions support STEP, GLB and the 1:50 A3 vector drawing set. The
  plan distinguishes projected frame outlines from cut material; the section
  shows only intersected frame material; and the elevation shows all six
  pane voids. If the frames are not on the approach wall, A402 adds their
  exterior elevation without replacing A401. Framed revisions still gate
  the legacy two-sheet PDF, DXF, Rhino and IFC. Earlier unframed versions
  retain their drawing and export options.

### Bounded courtyard concept

Start with `Design a single-storey courtyard house with four rooms and a
covered walk.` for a bounded concept. The review distinguishes supplied
values from editable defaults and any changes made during review. A
reported plot is a size limit, not a survey or setback. Unknown requests
outside the supported layout are refused instead of being silently dropped.
The exact `Courtyard concept` brief remains available to name four rooms,
the entrance side and all dimensions explicitly.

The review shows a centred open-to-sky court,
a continuous covered walk, and one real portal into each room plus the
entrance. Saving retains the exact model under one project. Reopen its
labelled plan, 3D model or a section, or export STEP and GLB. With the
optional Rhino dependency, you can also export editable solid 3DM geometry
from all saved layers or a chosen layer scope. The court is a modeled
void, not a floor painted a different color.

With the optional IfcOpenShell dependency, a whole saved courtyard
revision exports as IFC4 with typed walls, floor slabs, covered-walk
canopy panels and hosted openings. Product and opening IDs are stable
across revisions. It does not add invented door leaves, building roofs
or spaces. Courtyard IFC export does not imply re-import or a verified
desktop application round trip.

Try `Move the entrance to the east side` on a saved courtyard with another
entrance side. Review the exact old opening that closes and the centered
opening proposed on the new wall. Only those two wall solids may change.
Room names, the court, covered walk and the separate site-approach
assumption are carried forward. Review and save are tied to the current
revision. The exterior lock blocks the move until explicitly unlocked.
The saved short brief retains the original reviewed values while a later
explicit entrance edit is identified as the source of the current entrance.

For an unfilled exterior concept aperture, try `Add window W58 to the
east wall, station 257 cm, width 1100 mm, height 1075 mm, sill 0.84 m`
on an eligible model. Station is the opening centre measured along that
wall from the model's south-west datum. Review before saving; only the
host wall loses material. The plan shows an actual gap only where its
cut crosses the opening and uses a labelled projection otherwise. The
window appears on the right elevation (C403 if neither existing side
shows it) and in native STEP, GLB, Rhino and IFC exports when available.
No frame or glazing is modeled by this operation.

If the side is unclear, ask to move the entrance. Archi names only
walls the current courtyard can accept; choosing one opens the usual
two-wall preview and does not save anything. Approve that preview to
close the old opening and open the new one. Room names, uses and
the separately saved site approach stay unchanged. Extra tasks such
as swapping rooms aren't part of an entrance move.

A courtyard may have up to four individually named windows across
exterior walls, at most two on a single wall. Review each new aperture
against clearances to the other openings on its own wall. The project's
one supported timber grid and optional glass stay attached to their exact
mark, even when another mark sorts earlier. The plan distinguishes cut
voids from overhead projections. If different window faces are not
already shown in the approach or entry elevation, the gallery adds their
actual cardinal elevations (C411 north through C414 west). Previous
one-face C403 sheets remain available at their saved revisions.

With exactly two reviewed windows on the target wall, ask `Move both windows on the
north wall 150 mm east` (use the actual host and an along-wall direction).
The review names both marks and their old and new stations. A frame
moves with its named window. If either new location violates clearances
or the exterior is locked, neither moves. After saving, `Move them
another 50 mm east` uses that same pair while the group move is the
latest revision. Earlier revisions and their exports remain available.

After saving that aperture, ask `Apply timber grid to W58`. The preview
adds a separate inset frame with six open panes and does not resize the
opening or alter its wall. Saving uses one revision and respects the
exterior lock. The frame is exact in STEP, scoped Rhino and the updated
drawings. IFC exports the actual frame-only solid as a separately labelled
partial fill of the existing window void, not a complete window.

To add glass explicitly, ask `Glaze W58` after saving that mark’s timber
grid. Review six 6 mm concept sheets with 2 mm perimeter clearance. This
does not alter the timber frame, wall, or aperture. STEP and Rhino contain
six true pane solids, GLB has a translucent material, and IFC identifies
the pane plates as a separate partial assembly, not a certified window.
The plan only shows glass where it cuts a pane; an elevation can show
all six. Moving the owning window and timber grid carries the glass with
it; the exterior lock applies. The model does not specify fixings, seals,
or performance ratings.

With the outside locked, use the **Interior screen** controls to add one
freestanding nonstructural screen in a named room, optionally with a
real unfilled passage D01. Its wall and passage stay clear of the room
boundary and the reserved approach to existing openings. Review the
actual screen before saving. Later, `Move passage D01 to station 3305 mm`
moves only that opening if the result fits. A direct layer lock on P01
protects the passage. Room-to-courtyard walls and doorways are not
treated as interior overrides. CAD includes the screen and actual cut,
not a door swing, structural wall, or compliance determination.

Ask `Apply the concept room roof` to review four actual sloped roof wings over
the rooms. The covered walk and open courtyard stay as they were. The preset
uses a 240 mm horizontal overhang, 1,050 mm rise and 140 mm vertical
thickness; pitches follow each wing's measured run. The exterior lock and
any user-supplied plot extent cap apply. The model does not establish
boundary siting, setbacks, a sealed envelope, structural supports, drainage
or waterproofing. Native room-roof solids are separate and named. The low
plan cut has no roof material; its overhead roof outline, both true room-roof
sections and the cardinal silhouettes have distinct representations.

To adjust one opening, ask `Make W58 1200 mm wide`, or use the window
width control in the inspector. Review the exact material change and its
old and new measured width. The center, sill, and opening height stay
fixed. Only the named opening is resized; its own frame and panes adapt
if present, and other apertures, roof, and room geometry stay as they are.
Opening clearances, affected layer locks, and signed approval still apply.
Height, sill, and arbitrary edits are not inferred from a width request.

In the courtyard **Layers** panel, lock a named physical layer, all
exterior walls through **Enclosure**, or **Walk walls & canopy**. These
are saved project rules, not visibility controls. An exterior host lock
covers its attached frame and glazing, including future attachments. An
individual frame lock covers its own panes. Other protection continues
to apply when a direct lock is removed. The whole-exterior lock is
separate. Each edit verifies its actual changed layers before it can be
approved; an unchanged layer does not block an unrelated edit. Use the
latest revision to change these rules. Legacy rectangular projects do
not yet support these layer locks.

This is a single-storey concept, not a construction or accessibility
design. It does not infer room programs or roof slopes from a brief, structure, surveyed
site data, or building rules. Generic courtyard structural edits,
the legacy two-sheet PDF and courtyard DXF/IFC re-import are gated. The older
rectangular models and their workflows remain available separately.

Use **Plan reference** to review one marked closed DXF control outline
alongside the courtyard. Supply the named `ARCHI_CONTROL_OUTLINE`
polyline in model space with declared units, then choose a cardinal
rotation and explicit offsets in local millimetres. Unknown units,
multiple outlines, curves, unsupported reference objects, and distant
placements are refused. The reference is a separate dashed overlay
and does not replace walls, imply survey approval, or alter exterior
locks or native CAD. It stays with the saved project as metadata, but
the original DXF and its author fields are not stored. Previous saved
views are unchanged, and native exports and portable snapshots omit
the reference. No general DXF or DWG
model reconstruction is implied.

Use **Download Archi copy** for a particular saved courtyard revision
and **Open Archi copy** on the destination instance. An `.archi.json`
copy can contain room names, the selected geometry, design assumptions,
declared plot limits, and saved locks, so share it only with people who
should see that project. The file contains no login or signing secrets
or earlier history. Review on the destination, then explicitly create
a separate editable revision 1; the original is not changed. Transferred
site evidence is not independently verified. Named concept geometry
and native CAD are regenerated locally, with a fresh project identity
and native IFC identity scope.

From a saved older courtyard revision, choose **Review restore** to
compare its actual geometry with the latest. Confirm **Restore as new
revision** to bring only that geometry forward. The current brief, site
evidence, and locks stay in force. The exterior lock allows restoring
only a different in-room screen arrangement with identical exterior and
courtyard geometry. A current layer lock blocks changes to protected
geometry, including removal of its target. Saved history and its exports
remain unchanged.

Ask `Create dimensioned drawings` for pinned A3 vector sheets: C101 is a
measured plan cut with canopy above it shown dashed; C301 and C302 are
exact orthogonal cuts through the open court; C401 shows the approach
elevation and C402 shows the actual entry when it is on a different wall.
They select a common physical 1:50, 1:100 or 1:200 scale that fits every
view. Print at 100% or rely on the dimensions, not screen zoom.

Use **DXF plan** for editable 1:1 millimetre model-space linework for
one complete saved revision. Native dimensions show the actual extent
and opening widths. Separate dashed layers show projections, not cut
wall material. This file is a 2D concept plan; it is neither a DWG nor
an Archi authoring/model re-import file.

The same-project courtyard brief, entrance move, native apertures, timber
grid, glazing, room roof, layer locks, and dimensioned handoff are a
bounded path. They do not establish general design parity. Wider briefs
and ambiguous edits, native DWG authoring, broad cross-tool validation,
and hosted owner acceptance are separate release gates.
