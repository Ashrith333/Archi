# Measured two-level shell (local experiment)

A separate, opt-in workspace for **two stacked rectangular levels with the same
footprint** and a single wall thickness. Type known whole-millimetre values,
check the annotated front view and elevation table, then explicitly save a
locked, read-only revision 1. The upper slab underside must meet the lower wall
top exactly. There are no stairs, floor openings, doors, rooms, roofs, design
inference, construction claims, or IFC/DXF/drawing-sheet exports.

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

The native STEP handoff has ten verified solids (two slabs and eight wall pieces)
in local coordinates. Its saved file name contains no project ID. The screen's
schematic is not a construction drawing and doesn't establish structural safety,
code compliance, or habitability.
