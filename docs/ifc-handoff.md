# IFC4 handoff

For BIM software that reads IFC, use the **IFC4** export. It represents the
accepted revision as a project, site, building and storey, with typed wall and
slab elements and semantic openings attached to their host walls. The file
uses millimetres. It is a whole-model export, not affected by viewer layer
visibility. The exporter covers Archi's supported single-storey
rectangular model, including freestanding interior partitions.

To enable the optional local exporter on an environment with an
IfcOpenShell wheel:

```sh
python -m pip install -r requirements-ifc.txt
```

Restart Archi. Use the drawing uploader for a supported IFC input. HTTP
clients can upload the file in multipart field `ifc` to `POST /api/projects`.
Clients may download a specific version from
`GET /api/projects/{id}/export/ifc?revision=N`.

Exterior and interior openings are voids in their exact hosts. Exported
opening marks (such as `D03` or `W04`) are stored in the native IFC `Tag`
as well as `Name`. A non-mark display rename in a BIM application can then
round-trip without losing the opening mark, provided the `Tag` and supported
geometry are preserved. Conflicting marks still fail intake. A partition
is a contained native swept-solid `IfcWall` of type `PARTITIONING`, with
its Archi mark as the tag, non-exterior and non-load-bearing. The exterior
walls' load-bearing status is not inferred. Each interior doorway is an
`IfcOpeningElement` linked to the partition by `IfcRelVoidsElement`.
The exporter does not invent door leaves, window frames, materials or
manufacturer objects.
The IFC workflow does not read or write native Revit RVT files or Grasshopper
graphs. It is not a
claim of compatibility with every BIM authoring tool. It is an interchange
model, not construction documentation. Portability is checked by reopening
the IFC and validating its geometry and relationships.

Reference: [IfcOpenShell feature relationships](https://docs.ifcopenshell.org/autoapi/ifcopenshell/api/feature/add_feature/index.html).

## Verified handoff

An independent IFC reader loaded the full spatial tree and both
`IfcRelVoidsElement` relationships. Its geometry engine reopened the wall
and slab bodies as valid solids after subtracting the openings. Independent
analytic comparison matched the expected occupied geometry within the
1 mm³ test tolerance. A separate browser run downloaded both the original and
edited IFC revision; product GlobalIds stayed stable throughout the edit.
A separate partition revision proof re-opened walls along both axes and
checked real IFC types, storey containment, hosted doorway cuts and stable
identifiers after a doorway move. These were synthetic models; no testing
inside Revit Desktop was performed.

## Inspect doorway geometry without importing

In the drawing uploader, select an IFC4 file and choose **Check IFC compatibility**.
For supported, tagged rectangular door voids in a single-storey file, the report
can give the opening width, height and wall thickness, flag a void that does not
pass through its declared host, or identify a modeled element that overlaps the
opening. It leaves cases such as door fills, joined walls, and unsupported solids
unverified. No doorway result is not evidence that a building has no problems.

This read-only check does not create a project, change an import decision, or
verify door installation, finished-floor clearance, accessibility, or egress.

## Supported IFC4 intake

The deliberately narrow reader accepts a single-storey rectangular envelope
with one slab, four straight typed walls, and rectangular opening voids
attached to their exact wall hosts. It validates explicit length units and
placement/body relationships before modeling.

The same uploader can also recover **up to two separate freestanding interior partitions,
each with one threshold-free doorway**. Each rectangular `PARTITIONING`
wall requires a distinct `P` mark, explicit non-exterior and non-load-bearing
properties, plus one distinct rectangular `D`-marked void attached to that
exact host. The partitions cannot cross, overlap or touch. The floor-level void must cross the exact wall thickness and
leave room at both ends and above it. Its geometry must identify one
unambiguous direction for moving the opening. The exterior starts locked;
you can preview and save interior doorway moves in the same project.

This is not support for arbitrary interiors. An attached divider, more
walls or voids, a recess, a door-leaf or window-fill object, or contradictory
relationships are not silently approximated. Use the documented [DXF handoff
profile](dxf-handoff.md) for supported attached dividers or more than two
isolated partitions. Unsupported geometry needs a simplified, separately saved copy
before upload.

The old world coordinates are not the new project coordinates. Archi converts
the accepted model to millimetres, puts the slab's outside southwest corner
at (0,0), and puts its finished-floor surface at Z=0. Accepted source placement
and element identifiers are recorded as provenance, including the original
partition and hosted void identifiers when imported. The resulting model does
not retain arbitrary BIM properties, arbitrary georeferencing, native families,
doors/windows as separate fills, or the original application's feature history.
Stable export identifiers apply to edits within the new Archi project. Re-import
starts a new project, not a continuation of the IFC source's revision history.

In an independently authored native metre model, the verifier read and
normalized nested, rotated placements and a nonzero world elevation.
The reopened STEP matched the original source solids after translating the
origin; a separate browser export/re-import produced the same occupied
geometry. Multi-storey input, wrong hosted openings, missing dimensions or
markings, and incompatible shell/FFL cases did not save a project.

For the independent partition fixture, the reopened STEP and IFC solids agree
before and after moving the doorway 125 mm. Only its host wall changes;
the exterior and slab stay unchanged. The native IFC export opens as a new
editable Archi project, without transferring the original revision history.
