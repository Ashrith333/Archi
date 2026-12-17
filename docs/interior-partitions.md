# Exact interior partitions

Archi can add an **isolated interior partition** to an existing rectangular
single-storey model. It is a separate, native CAD solid. It does not change the
exterior walls, windows, doorways, slab, origin, or any other partition. This is
concept geometry, not a structural, accessibility or building-code check.

A partition is parallel to X or Y and strictly inside the clear interior wall
faces. It cannot touch or cross an exterior wall or another partition, and
Archi does not infer connections or room boundaries. Each partition starts
at the finished floor (Z=0). Archi supports up to 16 active partitions, each
with at most one threshold-free rectangular door void and positive jambs and
lintel. Paint, wall assemblies, frames and hardware are not inferred.

## Typed API

All dimensions are local **millimetres**. Along-axis start, end and any doorway
center are absolute model X or Y. Centerline is the other horizontal axis.
For example, an X-aligned partition from X=800 to X=6000 at Y=2400 is:

```http
POST /api/projects/{id}/partitions
Content-Type: application/json
```

```json
{
  "revision": 1,
  "partition": {
    "id": "P01",
    "axis": "x",
    "start": 800,
    "end": 6000,
    "centerline": 2400,
    "thickness": 120,
    "height": 2600,
    "doorway": {
      "id": "D02",
      "center": 3500,
      "width": 900,
      "height": 2100
    }
  }
}
```

Omit the `doorway` member for a solid partition. Move a doorway with
`POST /api/projects/{id}/partitions/P01/doorway` and
`{"revision":2,"center_mm":3800}`, or give `delta_mm` instead of `center_mm`.
Remove the entire partition with
`POST /api/projects/{id}/partitions/P01/remove` and `{"revision":3}`.

All three writes require the current revision and create a new one. A stale
revision returns 409; an invalid edit returns 422 without saving. Partition and
doorway marks must be unique: a partition is represented by a stable layer such
as `partition_p01`. Marks used in the project remain reserved after removal or
restore. Reopening or restoring a committed historical revision is supported.

## Exact solids and handoff

Preview, section cuts, vertex measurements, Boolean revision comparison, and
STEP, GLB and optional Rhino 3DM exports include the same partition layer.
STEP and Rhino 3DM contain native solids; GLB is the display mesh. STEP,
GLB and Rhino 3DM accept existing visible-layer export scope, including
individual partition layers relative to the requested revision.

PDF sheets and editable DXF plans include every partition in the selected
revision, regardless of viewport visibility. Plan views show the projected
doorway gap and do not imply a door leaf or swing. The A3 PDF prints at
1:50 at 100% size; its section shows the marked north–south cut through
the exterior door center (or the model midpoint when no suitable exterior
door exists). A partition outside the cut still appears in the plan, not
in the section. A historical partition PDF is regenerated from the saved
model without changing the revision.

Use **DXF for re-import** to preserve the editable model snapshot
including partitions, via [Archi Envelope V2](dxf-handoff.md#input-contract-archi-envelope-v2).
It creates a new project on upload; it does not copy revision history or
reserve marks from removed objects. [IFC4 export](ifc-handoff.md) writes
typed partition walls with hosted rectangular doorway voids. Archi can re-import an eligible IFC shell with one explicitly marked
freestanding partition and its supported doorway. Use the matching DXF
profile to bring other supported partition layouts back as editable projects.


## Open a doorway section

Open **Contents** and search for a named doorway or its partition mark, for
example **Doorway section · D65 · P26**. Choose the result for an exact cut
through the doorway's center, perpendicular to its span. This applies to
explicit interior partition openings in supported rectangular models. The
section is cut from the solid geometry of the revision currently open; open an
older revision in History to inspect its earlier geometry. An unsupported cut
shows a reason rather than a substitute illustration. The shortcut does not
save changes or create a drawing sheet.

## Open an exterior elevation sheet

In **Contents**, search for an available exterior elevation by direction or
sheet number, for example **A401 · South elevation**. Selecting it opens the
existing revision-specific drawing sheet and its vector PDF download. The
shortcut does not generate extra elevations or change the model. Available
sides come from the selected revision's drawing catalog; current or archived
revisions are never substituted.
