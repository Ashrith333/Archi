# Review railing evidence in an IFC4 export

Use the optional IFC dependency and a trusted local source. Record the
SHA-256 when receiving the file. The read-only command examines those exact
bytes and prints JSON; it does not edit the file or an Archi project.

```sh
python tools/review_ifc_railings.py model.ifc --sha256 RECORDED_SHA256
```

Each row is an actual IFC4 `IfcRailing` occurrence and identifies any explicit
occurrence-level predefined type and direct decomposition parent that is an
`IfcStair` or `IfcStairFlight`. It does not infer class from names, object
types, shape, proximity, or assignment to a storey. A product type without
an occurrence is not evidence of a railing in the model. A recorded digest
proves matching bytes, not sender or model provenance.

Both stair rail coverage and balcony guard coverage remain unresolved. An
unmodelled guard may still exist, and a modelled object does not establish any
height, edge continuity, installation, access or compliance. This tool is
not a model validator, building approval, or an upload endpoint.
