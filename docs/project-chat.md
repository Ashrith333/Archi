# Chat edits in one project

Open a saved project, or build a model once. Chat with that model instead of
re-uploading exported files. Every confirmed change keeps the same project ID
and creates a new saved revision. Reloading that project's URL opens its
latest committed revision. Older revisions remain inspectable and can be
restored as a new revision.

For example, use `Move D01 300 mm east`. Review the affected opening and its
old and proposed center coordinates, then choose **Save to this project**.
The model and its revision update in the same workspace. Continue with
`Move it another 100 mm east`; the latest completed move supplies the
opening. Name a different opening when changing focus. If the context is
not clear, Archi requires an explicit target. This includes after a restore,
partition addition, or removal that changes the context.

You can also ask **Could you move the door D01 300 mm to the east?**.
Keep the opening mark, distance, unit, and compass direction explicit.
If you name a type as well as a mark, they must agree: for example,
the app rejects “doorway W26” rather than silently choosing a window.

If you name one opening but leave out a measurement or direction, Archi
asks for the missing detail, using the directions allowed by that wall.
For example, **Move D01 east a little** asks for a distance and unit;
**Move D01 150 east** asks for a unit. Send the complete instruction to
preview the move. Asking does not save a chat turn or a model revision.
After a saved move of one opening, **Move it another 150 east** also asks
only for the missing unit and names that opening. If a newer edit changes
the context, name the opening again. A clarification never carries approval.

On rectangular projects, choose **Pick an opening** beside chat to find a
door, window, or interior doorway by its host and center location. Choose an
available direction along that host, enter the shift in millimetres, and
put the instruction in chat. The draft is editable and isn't submitted for
preview automatically. **Preview** and **Save to this project** remain
separate choices. Locked exterior openings are unavailable, and an
archived revision can't draft an edit. The picker doesn't infer broad
changes or support courtyard-profile projects.

Chat currently supports one exact, along-wall door or window move at a time
with a dimension and direction, including doorways in supported interior
partitions. It is deterministic, not a general design assistant. It does not
redesign a layout from an open-ended brief. Widths, wall positions, and other
objects are unchanged by a doorway move. Partition and exact exterior opening
controls stay available separately.

A preview is read-only and does not write the model. The amber wall
shows exact proposed geometry; switch to the saved view to compare before
you approve. Other objects and exported files still use the saved
revision. Cancelling leaves the saved revision unchanged. Open **History**
for precise saved changes and select an older entry to inspect read-only;
restore and comparison tools open only when needed. A save is bound to the specific project, reviewed
instruction and current revision. If another tab already saved a change,
reopen the current revision and review again. Restarting the service clears
unconfirmed reviews, but saved geometry and context remain.

The chat panel displays structured summaries of saved edits, not a transcript
of everything typed. The local service does not send this workflow to an
external AI service. This is a local-only app; the resume link is not public
sharing or a multi-user collaboration link.

## Project rules

Ask **Keep the exterior unchanged** in chat and review the proposed rule,
or choose **Lock exterior** under **Project rules**. Both protect the
current footprint, perimeter walls, exterior openings, and floor slab. It records a
new revision without changing geometry. The lock applies to chat and typed
edits, survives reopening, and leaves supported interior edits available.

An older revision can be restored while locked only if its exterior is
identical to the current one. Restore keeps the current rule. To intentionally
change the exterior again, choose **Unlock exterior**. Unlock is itself
recorded; it does not move geometry.

## Project brief

Open **Brief** to record the approach side and whether you assumed it or
confirmed it, the intended number of people, and whether dimensions are
concept values or from your reference. Saving the brief adds a project
revision without changing geometry or the exterior lock. Geometry edits
and restores preserve the active brief; opening an earlier version shows
its historical brief read-only.

Ask **What assumptions are we using?** in chat to see the active facts
and outstanding checks without saving anything. Recording occupancy is a
design target, not a code-capacity check. Confirming the approach records
your input, not an independent site assessment. Required setbacks,
surveyed levels and drainage always need external review. Reference
dimensions remain design measurements until independently verified.

PDF sheets for a revision with a recorded brief carry that revision's
measurement basis and open verification items, at the same drawing scale.
A geometry-only DXF/STEP/IFC export is not a transfer of the project brief.

## Ask for drawings

Use **Create dimensioned drawings** in chat to get a three-sheet, vector
A3 PDF for the saved revision: ground-floor plan (A101), north–south section
(A301), and the exterior elevation from the recorded approach side (A401).
If the approach is unknown, the drawing explicitly uses a default south
view. The elevation shows exact wall and slab extents and clear opening
outlines, not a roof, finishes, or unmodeled construction. Print at 1:50
using 100% scale. The request does not add a model revision; you can
download the same set from an older revision in **History → Export**.

The earlier two-sheet PDF and editable DXF plan still work. This three-sheet
set is PDF, not a DWG drawing package or a surveyed construction set.

Choose **Sheets** beside **Model**, or **Open sheets** from a drawing
request, to open the plan, section or elevation in place. Use the sheet
list on the right and zoom controls above the sheet. Previews use the
corresponding authored PDF page at 144 DPI; **Download vector PDF** is
the original scalable output. The viewer always follows the selected saved
revision, never a draft, including when you open an older version in History.

## A group of windows

Ask, for example, **Move the windows on the north wall 150 mm east**.
Archi selects the windows on that wall from the current saved model,
lists their old and new centers, and previews only the affected wall.
Doors, openings on other walls, and the rest of the model stay unchanged.
A follow-up like **Move them another 50 mm east** applies only to the last
confirmed group still present in the current saved version.

The reviewed group saves as one revision. If one window would cross the
support limit or conflict with a door/opening, nothing in the proposed
group changes. The exterior lock still applies. This is an exact
along-wall motion, not a request to restyle windows or resize openings.

## Review an entrance move and a window together

In a supported courtyard project, use one exact request such as
`Move the entrance to the north side; then add window W62 to the east wall, station 434 cm, width 970 mm, height 1.15 m, sill 880 mm`.
Use the actual wall and dimensions for your project. The station is the center
of the opening along that wall in plan coordinates; horizontal walls use X
and vertical walls use Y. This is the supported order, not a general list of
commands.

Archi checks the entrance move first, then checks the window against that
result. The Plan compares the previous and proposed openings. **Save both**
writes one shared revision; **Cancel**, a locked wall, or an invalid second
step saves neither change. Where the new window uses part of a former
doorway, the model retains the exact window cut and fills only the rest.
Older revisions and their exports stay unchanged.


## Plain-English wording for courtyard edits

“Could you put the front door on the north instead?” previews a single
entrance move. “Could you open a doorway from the Library into the Dining
room?” looks up the two exact saved names and asks for dimensions only;
it does not create an opening or a door leaf. Use the room names as saved.

For the two-edit review, you can also ask: “Move the entrance to the north side
first; after that, put W62 on the east wall, centered 4.34 m along the wall,
970 mm wide and 1.15 m high, sill at 880 mm.” The center is measured in
the plan coordinates described above, not from an inferred wall end.
Archi does not assume a direction from a request such as “away from the
Library” or discard a second instruction or a conflicting constraint.

## Ask what changed between saved revisions

In the latest project chat, ask **What changed since revision 1?** or
**Compare revision 1 to revision 3**. Archi compares those two saved versions
of the current project. “Since” uses the latest saved revision at the moment
you ask; it does not change the answer if you save a new revision afterward.

The answer separates exact geometry changes from changes to recorded project
rules or the brief. It describes the difference between the two endpoints,
not a list of everything done in between. For example, if you lock and
then unlock the exterior, the two endpoints can have the same lock setting.

Choose **Open comparison** to see the same two revisions in History.
Comparing does not save a revision, alter an export, or restore geometry.

## Check opening exposure

Ask **Check opening exposure** or **Check crossflow potential** to inspect the
saved geometry without changing it. Archi identifies modeled façade
apertures and their width, height and plan side. These are sides of the model,
not verified compass bearings. The full report has gross wall-hole areas,
not estimated usable open areas.

A pair is listed only when both apertures are geometrically unfilled, on
different model sides, and connect inside the model at exactly **1,000 mm
above the finished floor**. In rectangular plans that check uses clear
partition footprints and doorway voids at the slice. A doorway below that
height does not provide a connection in the slice. Courtyard concepts use
the saved room portals and covered-walk connections; an open court is listed
separately and never counted as a second façade. Modeled frames and glazing
are excluded from these pairs; that exclusion does not mean the assembly is
sealed or non-operable in reality.

A missing connection means it wasn't found in this one slice, not that
ventilation is impossible. A geometric connection does not establish room
air exchange. Archi does not assume that anyone opens a door or window.
Real opening behavior, screens, furnishings, wind and temperature are unverified. This is not an airflow
estimate, a layout recommendation or a construction/compliance check.
Exterior locks and every model revision are unchanged.

The full evidence report, including historical revisions, is available at
`GET /api/projects/{id}/opening-evidence?revision=2`. It includes actual
aperture dimensions, unfilled geometric pair IDs, named courtyard room
exposures and the scope limitations. See **Section → Z** for the same slice
in the model. Requests are local and never sent to an external AI.

### Compare two saved opening-exposure reports

Ask **Compare opening exposure from revision 2 to revision 5** or **What
changed in opening exposure since revision 2?**. The first form can compare
two historical endpoints; the second uses the current saved revision.
Only revisions of the current project are available, in increasing order.

Archi lists added, removed and changed modeled façade aperture records and
modeled unfilled connections at the same fixed 1,000 mm slice. A different
modeled courtyard path for the same pair counts as changed. If either slice
cannot be evaluated, Archi does not infer a gain or loss of connections.
“Façade apertures unchanged” means only that the aperture records match.
Evidence is geometric, not proof of operability or actual air exchange. This
is read-only: it cannot apply a change, send data to an AI, or write a revision.

## Add one exterior door opening

On an unlocked rectangular project created from a written brief or from a
reviewed DXF shell, ask for one exact concept aperture:

`Add door D62 on the north wall, center 4100 mm, width 925 mm, height 2140 mm, sill 0 mm`

Supply a new D mark, one host wall, and each value in millimetres. The
center is measured **east** on north/south walls or **north** on
east/west walls, from the shell's local exterior southwest corner,
not the DXF's world origin. The sill must be explicitly **0 mm** at the
local finished floor (not a surveyed level). A review cuts only that wall;
old openings, the floor slab, the source, and recorded site approach stay
fixed. Review the shape before choosing **Save to this project**, or cancel
without a new revision.

Start with a suitable shell. The exterior must be unlocked explicitly in
**Project rules**; this instruction cannot change that rule. Joined
dividers, courtyard models, imported IFC and other imported profiles are
outside this initial add operation. The aperture cannot hit another
opening, a corner, or the top of the wall. It adds no leaf, frame,
hardware, structural design, or verified access or code compliance.
Previously used added-door marks remain reserved even after a restore.

## Add one unfilled window opening

In a rectangular shell made from a written brief or the reviewed DXF
contours, first check **Project rules**. If you intend to change the
protected exterior, explicitly choose **Unlock exterior**. Chat cannot
unlock the exterior for you. Attached-divider drawings and other imported
profiles do not use this action.

Use a single instruction with a new W mark, the exterior wall, exact
centre, width, height and positive sill in millimetres:

> Add window W57 to the west wall, center 3150 mm, width 1210 mm, height 1370 mm, sill 860 mm

The centre is measured from the outside southwest corner: along X on
north/south walls and along Y on east/west walls. Sill is above the local
finished floor. The aperture must remain below the wall top, clear of
corners, and cannot touch or overlap another aperture. Review the exact
amber host wall and dimensions, then **Save to this project** or cancel.
No model geometry is changed while the preview is open. Saving cuts only
the named wall; it does not add a frame, leaf, glazing, hardware, roof, or
a ventilation assessment. Earlier revisions and handoffs remain intact.

A W mark from a saved aperture is reserved for the life of that project.
Restoring an older model can remove the opening from the current view but
does not free the mark. Restoring or cancelling never changes exterior
protection. **Check opening exposure** can inspect the saved unfilled
geometry at its stated slice; actual operability and airflow are unknown.

## Add one interior partition without changing the exterior

On a rectangular model made from a written brief or explicitly reviewed DXF
shell, you can add one freestanding wall while leaving the exterior lock on:

`Add interior partition P67 along x, centerline 3200 mm, start 1800 mm, end 6100 mm, thickness 120 mm, height 2450 mm`

Use a new **P** mark and explicit positive millimetres for all dimensions.
For X, start/end are measured east and centerline north; for Y, start/end
are measured north and centerline east. The origin is the local exterior
southwest corner, not the source DXF's world origin. **Width** can be used in
place of **thickness**. An attached wall, collision, composite edit, or
used mark is refused rather than adjusted.

**Preview** shows exactly one new partition and the saved exterior. It is
read-only until **Save to this project**; **Cancel** leaves the same revision
and its exports untouched. No doorway, room layout, ventilation,
structural design or compliance is inferred.

### Compare alternative centerlines

To compare two or three places for that **same** interior partition without
changing the saved model, specify the alternatives and the shared dimensions:

`Compare interior partition P67 along x, centerlines 2500 or 3400 mm, start 1800 mm, end 6100 mm, thickness 120 mm, height 2450 mm`

Use whole millimetres and distinct centerlines separated by **or**. Archi
checks each proposed footprint against the same saved exterior and existing
partitions. Positions that touch a wall, touch or cross a partition, or
fail dimensional checks are blocked. The cards show checked footprints,
not inferred rooms, doorways, construction details, or an architectural
recommendation. Choosing one card starts a new signed **Preview** for that
exact position. The comparison and preview do not save anything; only normal
approval of the selected preview creates one revision.

## If something fails after Save

A confirmed save and the 3D preview reload are separate. If Archi receives
the exact saved revision but the preview cannot open, it tells you which
revision was saved. Use **Load latest saved version** to open it again
without sending another edit.

If Archi did not receive a valid save response, the outcome is not yet
known. Load the latest saved version before trying the edit again. This
checks project state without reapplying the request. A late response for
a different project cannot replace the current project or its controls.


## Browser-local prompt presets

On an editable current project, open **Prompt presets** below the chat. Pick a
built-in prompt or enter an instruction in chat, give it a name and click
**Save current instruction**. Use **Put in chat** to insert a preset, then
edit it before choosing the ordinary **Preview** action. Inserting a preset
never submits it or edits the model. Archi will not overwrite a different
unsent draft: clear that draft yourself first. Saving or inserting a preset
clears any pending review like typing would. Geometry-changing commands
still require the normal signed preview and Save.

Keep at most 20 short preset texts across projects in the same browser
profile and localhost origin. Use **Remove saved preset** to delete one.
Browser storage can be cleared or unavailable. Presets are not synced or
included in project copies, do not contain attachments, and do not represent
new editing capabilities. Save generic, reusable instructions only; avoid
client information or other sensitive text.


## Move the selected interior doorway

On a supported current rectangular project, open **Pick an opening** and
choose an interior doorway by its host and position. The composer names the
selected doorway, partition and revision; no ID needs to be typed. Enter a
complete single move such as **Move this door 50 mm west** and choose
**Preview**. For offsets, use a cardinal direction along the partition and mm,
cm or m. On the supported locked two-divider history, **Center this door**
or **Put this door in the middle of its divider** uses the existing midpoint
check and the current partition ends. Width changes are not supported by this
workflow. The review shows the resolved doorway before you can Save.

Switching projects or revisions clears the selection; changing or clearing
it invalidates a pending selected-door review. Exterior and ambiguous
openings are never targets for “this door”. The ordinary signed saved
revision check still applies. This is element-list selection, not direct
canvas picking, a compound-edit interpreter, or a shortcut around locks.

### Compose an A2 drawing review sheet

For one calibrated drawing, choose **One view at 1:50 (A2 landscape)**.
Pick A101, A301, A302 or A401 from the **current** eligible rectangular revision.
The complete A3 source drawing is centered unchanged on A2. Archi checks the
vector ruler, a model-based dimension and that the drawing has not been resized,
rotated or clipped. This mode refuses if it cannot verify the original; it never
silently fits the source. When printing, choose **Actual Size (100%)** and turn
**Fit** off. The 2.5 m ruler should measure **50 mm** on paper. Printer
calibration is not certified. The choice can be saved with the project layout;
if the model advances, use the new revision for 1:50 or select a Fit layout
to export the archived drawing.

**Fit layouts (not to scale)**

In **Sheets**, open **Compose drawing sheet** for a saved, unframed rectangular
project. Name the sheet and place two or three different views in order:
A101 plan, A301 north–south section, A302 east–west section, or A401 approach
elevation. Choose the landscape grid (two or three views) or portrait stack
(two views), then download one vector A2 PDF. All drawings are fitted to the
board. **The composition is not to scale**; source A3 title blocks may still
show the original drawing scale. For scale printing, use the original fixed
sheet PDF instead.

**Save project layout** stores one layout for that project and saved revision
in the local project store. Open the same project and revision in a fresh
browser connected to that store and expand the composer to restore it. This is
not cloud sharing; a separate offline working copy does not inherit these
layouts. Older browser-only layouts can be loaded from the browser that saved
them and retained in the store by choosing **Save project layout** explicitly.

A new model revision does not inherit old layouts. To review or edit one,
reopen the exact revision from **History**. If the project head or layout has
changed since opening the composer, close and reopen it before saving. Layout
saves do not edit the model or advance project history; the original sheets
and exports are unchanged. Compositions do not support courtyard, framed-wall
or derived five-/six-room projects in this release.

### Move a selected North divider

With the existing opt-in North composer enabled (`--enable-north-room-composer`), open a supported **current five-room North courtyard revision**, choose **Select North divider** under **Ask for a North room change**, then try **Move this wall 50 mm west**. Use one explicit east/west offset (whole numbers in mm, cm, or m). The preview names the exact divider and revision, shows both room areas before and after, and confirms that the two walk doors, exterior and open court stay fixed. Nothing changes until **Save divider move**. Changing the selection or draft discards the preview. Earlier revisions stay read-only in History. This selects the supported shared North divider only, not arbitrary or exterior walls.


### Request an exact North-room width in chat

In the enabled North-room composer, open the current saved five-room North
courtyard and use the room's exact saved name, for example **Make the Music Room
200 mm wider** or **Make the Music Room 4.0 m wide**. Width means clear
east–west distance. The second phrasing requests a total width, not a
4.0 m movement. Use one request and explicit mm, cm or m that resolves to
whole millimetres. The other North room changes by the opposite amount.
The preview shows both widths and areas plus the exact shared-divider move;
the exterior, open court, and both walk doors remain fixed. Impossible
moves, ambiguous names, multiple edits and no-ops do not write. Only
**Save divider move** adds a revision. Existing eligibility and move limits
still apply; this does not resize arbitrary rooms or walls.


### Ask what changed in saved North rooms

In the enabled North composer on the current saved five-room North split,
ask **What changed since revision 3?** or **Compare revision 3 to revision 4**.
Use two distinct saved revisions in increasing order, starting at the first
five-room split. Archi reports both rooms' clear widths and areas, the shared
divider position, each walk doorway's opening stations, and whether the
recorded exterior and open court match. Both **Open** and **View plan** links
retain the exact selected revision if a newer revision is saved. This
compares saved snapshots only; unsaved or cancelled previews are excluded,
and there is no Save action. Typing a new request in the shared composer discards
the current unsaved preview or pending question without saving it.


### Label a saved North milestone

Open **History → Milestones** on a saved five-room North project. Select a
saved revision, enter a short title and optional rationale, then **Save
milestone**. A milestone appears as a pinned link to that exact revision,
including after newer revisions are saved. Reopen the same project from
another browser connected to the same local project store to see it. Select
that revision again to rename, update the rationale, or remove the milestone.
This is local metadata, not a CAD edit, revision, restore, cloud share, or an
item that travels to another project. Native History remains available if
optional milestone metadata cannot be read.


### Run a Studio Review Checklist

Open **History → Studio Review Checklist** in a saved five-room North project.
Select an exact saved revision and, for a recorded change check, optionally
an earlier North baseline. Tick the checks you want, enter any requested
whole-millimetre minimums, and press **Run saved revision checklist**. Nothing
is enabled or filled in until you choose the starter, select checks, or
import a checklist file. No JSON editing is required. The checklist
compares only the recorded exterior lock, recorded exterior and open court
against the explicit baseline, and owner-set minimums for both rooms'
clear east–west widths and both walk doorway opening spans. No baseline is
**Unknown**, not an inferred pass. Aperture span is measured geometry,
not a code, airflow, accessibility or installed clear-leaf check.
Use **Reuse this checklist** to import or download an optional portable
version-1 JSON file for another project.
The file contains no project IDs, revision data, results or executable text;
no template or result is saved by the server. The plan link pins the exact
reviewed revision and running the checklist never edits the model or history.


### Review notes on a saved A101

For supported rectangular, unframed projects, open **Drawing sheets →
Review A101 redlines** from the exact saved revision. Download the
**Redline-ready A101** PDF. Add plain sticky notes and save the PDF from
your editor without printing, resizing, or otherwise editing the page.
Select that annotated PDF and choose **Review plain notes**.

The visible source ID and local page verification bind the comments to
this exact saved drawing, not to the person who wrote them. Only one
landscape A3 page with up to eight plain Text notes (and their standard
reciprocal popups) is supported. The app reports positions in paper
millimetres from the top and left, not model coordinates. Other annotation
types, changed or legacy unstamped sheets, unsupported PDF features, and
files over 2 MiB are rejected. Use the normal A101 export for other work;
its bytes and saved revision are unchanged. Neither uploads nor comments
are saved, and this review cannot edit CAD.


### Review a paired North room change

In the current locked five-room North project, try **Make the Music Room
200 mm wider and center its doorway.** Use exactly the saved room name and
an east–west width increase in mm, cm, or m that converts to whole
millimetres. Archi checks the shared divider first, then centers the
existing North walk doorway on the new clear room faces. If either step
fails, neither result is shown. Exterior, court, and the other doorway
remain fixed. This proposal itself is read-only. To commit both, select
**Review both for Save**, then **Save both in one revision**. Archi rechecks
the same source and both changes and either publishes one revision or
neither step. The save uses one North divider move and the one North walk
doorway move. Opening a prior revision in History remains read-only.


### Center a doorway in a supported imported IFC pair

On a current locked IFC4 project with its original two registered
freestanding partition/doorway pairs, choose an interior doorway under
**Pick an opening** and ask **Center this door**. Preview checks the exact
host and its whole-millimetre midpoint on X or Y. Only binary IFC unit
conversion residue within 0.0000001 mm of a whole millimetre is normalized;
a real fractional or half-millimetre result is not rounded. A successful save moves
that aperture only; the exterior and other doorway stay unchanged. A half
millimetre midpoint, an unlocked or changed exterior, an already-centered
doorway, altered host identity, or a stale review is refused. Rectangular
IFC does not gain the separate courtyard per-layer lock controls. This does
not extend support to arbitrary IFC door objects.
