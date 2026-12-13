# IFC4 handoff

For BIM software that reads IFC, use the **IFC4** export. It represents the
accepted revision as a project, site, building and storey, with typed wall and
slab elements and semantic openings attached to their host walls. The file
uses millimetres. It is a whole-model export, not affected by viewer layer
visibility. The current implementation covers Archi's supported single-storey
rectangular model.

To enable the optional local exporter on an environment with an
IfcOpenShell wheel:

```sh
python -m pip install -r requirements-ifc.txt
```

Restart Archi. HTTP clients may download a specific version from
`GET /api/projects/{id}/export/ifc?revision=N`.

Openings are voids in their hosts. The exporter does not invent door leaves,
window frames, materials, structural properties or manufacturer objects.
IFC export is not IFC import, a Revit RVT file, a Grasshopper graph, or a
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
These were synthetic models; no testing inside Revit Desktop was performed.
