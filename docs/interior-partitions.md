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

PDF sheets, both DXF formats and IFC4 are deliberately **not offered for a
revision with an active partition**. A shell-only historical revision or a
restored shell retains its usual formats. Supported files therefore never
silently omit a partition. Written briefs and drawing import are unchanged;
build partitions explicitly after creating or importing the shell.
