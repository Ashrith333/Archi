# Measured two-level shell (local experiment)

A separate, opt-in workspace for **two stacked rectangular levels with the same
footprint** and a single wall thickness. Type known whole-millimetre values,
check the annotated front elevation or centre section and the level table, then explicitly save a
locked, read-only revision 1. The upper slab underside must meet the lower wall
top exactly. There are no stairs, floor openings, doors, rooms, roofs, design
inference, construction claims, DXF, or drawing-sheet exports.

With the project requirements installed, on a POSIX environment run:

```sh
python archi/measured_two_level_app.py --data /absolute/owner-only/new-two-level-folder
```

Open the printed loopback URL. Choose a new data directory, not an existing Archi
or measured-L store. This feature is not started by the ordinary app. Review
measures only; it does not save. Input changes, cancellation, expiry or restart
require a new review. Copy the saved local project URL to reopen against the same
store; the port may change on restart. A synthetic example is available from the
form. Actual browser verification was on desktop and 390px Chromium on Linux.

The centre section cuts the shell halfway through its depth and shows the two
side walls and slabs at their measured levels. The elevation and section toggle
works in review and after reopening revision 1; it does not change the project
nor export a drawing.

The native STEP handoff has ten verified solids (two slabs and eight wall pieces)
in local coordinates. Its saved file name contains no project ID. The screen's
schematic is not a construction drawing and doesn't establish structural safety,
code compliance, or habitability.


## Optional IFC4 handoff

If IfcOpenShell is installed from the optional IFC requirements, a saved
revision also offers **Download IFC4 export**. It writes two actual building
storeys at the reviewed elevations and contains one slab and four walls in
each. Identifiers are stable for repeated exports of that project. Reopening
the file in independent IFC/geometry readback verifies millimetres, the
per-storey placements, and all ten solids against STEP. Without the optional
dependency the link is hidden; the project and STEP are unchanged.

## Optional IFC4 measured recovery

With the optional IFC requirements, **Review IFC4 geometry** accepts only a
bounded, plain local IFC4 file with this measured profile: two real storeys,
one slab and four ordinary axis-aligned walls per floor, declared millimetres,
shared rectangular footprint, and exact local placements. Archi derives the
measurements from solids and placements rather than project labels. It shows
the recovered dimensions before creating anything. Explicit approval creates a
new locked measured project. The original IFC bytes aren't stored.

This is not arbitrary IFC import, editing an existing BIM file, a general
round trip, native Revit qualification, or construction/structural review.
