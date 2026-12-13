# Exact vertex measurements

Choose **Measure** in the model view. Click two marked CAD vertices, or use the
point lists to select exact coordinates and layer names. Click **Get distance**.
The result gives the 3D length and signed X, Y, and Z changes from A to B,
in millimetres. Hiding a layer hides its snap points. Switching the model
revision clears the active selection.

The viewport is only used to pick a native vertex. Distances are not inferred
from pixels or triangulated coordinates. Points may overlap on screen; use the
lists or rotate the camera to distinguish them. The tool does not yet snap to
arbitrary edges or faces, dimension drawings, or measure area. Separate
coincident vertices can lie on different layers and legitimately measure
zero distance. Identical point IDs cannot be used for both selections.

Read-only endpoints (revision defaults to current):

```text
GET /api/projects/{id}/vertices?revision=N
GET /api/projects/{id}/measure?revision=N&first_id=...&second_id=...
```

The catalog returns source revision and units. IDs remain the same for
unchanged layer/coordinates; a moved point gets a different ID, and the old
point will only resolve in revisions where it still exists. Calculations use
native CAD coordinates canonicalized to a precision of 0.0000001 mm.

Independent checks covered a door, a window, three-dimensional diagonals, and
reversed signed deltas. Chromium selected a native point from the viewport,
measured a 900 mm doorway, and cleared its picks when the layer was hidden or
the model revision changed. API reads did not change any project file or
revision in the tests.
