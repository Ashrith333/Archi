# Exact section viewing

Open **Section** in the model panel, select X, Y, or Z, and enter the plane
coordinate in local model millimetres. The app renders closed cut contours
from the accepted CAD solids and reports the cut area for each layer. The
full model is sectioned regardless of viewport layer hiding or isolation.
X shows the Y–Z plane, Y shows X–Z, and Z shows X–Y. The view never changes
model geometry, revision history, or downloads.

The initial tool shows one fixed-axis cut at a time. It is not a clipping-box
editor, a movable oblique plane, a projection of objects beyond the cut, or a
code/compliance check. A plane outside the complete model, or one coincident
with an existing model face, is rejected instead of producing uncertain
contours; move the plane slightly inward or away from that face.

Programmatic request:

```text
GET /api/projects/{id}/section?axis=x&coordinate_mm=2200&revision=2
```

Omit `revision` for the latest immutable revision. Coordinates and contour
points are in millimetres, with areas in square millimetres; the browser
formats area as square metres. Closed loops have a layer, region and role.
Render the outer and hole loops of each region together with an even-odd
fill rule. For historical comparisons, select the exact revision requested;
do not reuse a cached cut across revisions.

Independent tests checked sections through a doorway, through a window
and its separate sill/lintel regions, through the slab, and across a wall
containing an enclosed window hole. The browser rendered the exact loops,
and a fixed cut changed by the expected 0.42 m² when a door moved past it.
Reopening the historical cut kept the current model revision unchanged.

## East–west drawing sheet

For a rectangular envelope, open **Sheets** and turn on **Include east–west
section**. A302 shows the native cross-cut, including walls, slab, and any
modeled partition or frame crossing that plane. West is left. The drawing
states the actual Y station and the expanded A101 plan marks it B–B. The
station is normally the depth midpoint; if it lands on a solid face, the
drawing uses a nearby stable station instead. It does not show objects behind
the cut or unmodeled construction.

**Download vector PDF** in this view includes the additional 1:50 A3 sheet
after the standard pages. Toggle off to return to the standard sheet set.
The choice is local to the open project and does not create a revision. The
viewer and download follow the selected saved revision, including History.
The courtyard drawing set already includes both orientations (C301/C302).

The original drawing catalogue and PDF APIs remain unchanged. The expanded
rectangular catalogue, preview, and download are available at:

```text
GET /api/projects/{id}/drawings/orthogonal?revision=2
GET /api/projects/{id}/drawings/orthogonal/A302?revision=2
GET /api/projects/{id}/export/drawing-set-orthogonal?revision=2
```

**Download section DXF** on A302 exports the same cross-cut as editable R2010
geometry. The DXF uses millimetres at 1:1 in model space: CAD X is model X
(west to east), and CAD Y is model Z (elevation). Cut contours are closed
polylines on separate material layers. The overall span, wall height and
slab thickness are native editable linear CAD dimensions, not flattened
text. They describe the exported snapshot and do not auto-update when you
move outlines in another application. This is not a DWG or a profile for
rebuilding the 3D project.

```text
GET /api/projects/{id}/export/dxf-section?revision=2
```
