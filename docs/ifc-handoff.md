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

Exterior and interior openings are voids in their exact hosts. A partition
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

## Supported IFC4 intake

The deliberately narrow reader accepts a single-storey rectangular envelope
with one slab, four straight typed walls, and rectangular opening voids
attached to their exact wall hosts. It does not yet import additional
partition walls: use DXF for re-import for an editable Archi partition
snapshot. The IFC reader validates explicit length units and
enforces the supported placement/body relationship before modeling. Unsupported
geometry, missing opening links, extra spatial scope, and inconsistent extents
must be simplified by the author in a copy before upload.

The old world coordinates are not the new project coordinates. Archi converts
the accepted model to millimetres, puts the slab's outside southwest corner
at (0,0), and puts its finished-floor surface at Z=0. Accepted source placement
and element identifiers are recorded as provenance. The resulting model does
not retain arbitrary BIM properties, arbitrary georeferencing, native families,
doors/windows as separate fills, or the original application's feature history.
Stable export identifiers apply to edits within the new Archi project, not to
the source file's project identity.

In an independently authored native metre model, the verifier read and
normalized nested, rotated placements and a nonzero world elevation.
The reopened STEP matched the original source solids after translating the
origin; a separate browser export/re-import produced the same occupied
geometry. Multi-storey input, wrong hosted openings, missing dimensions or
markings, and incompatible shell/FFL cases did not save a project.
