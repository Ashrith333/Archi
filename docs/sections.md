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
