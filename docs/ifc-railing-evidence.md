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
not a model validator or building approval.

## Optional expected-side review for explicitly selected stair flights

Add `--stair-side-review sides.json` to the same command. The local JSON input
binds the review to the exact IFC digest. Replace the example IDs below with
occurrence GlobalIds from your model and the ordinary railing report:

```json
{
  "ifc_sha256": "RECORDED_SHA256",
  "flights": [{
    "flight_guid": "FLIGHT_OCCURRENCE_GLOBALID",
    "expected_sides": ["left", "right"],
    "handrail_side_assignments": {"left": "HANDRAIL_OCCURRENCE_GLOBALID"}
  }]
}
```

Declare sides looking up the flight, using your own review of the design.
An empty assignment object is allowed. Archi verifies the flight type and
each assigned railing's occurrence type (`HANDRAIL`) and direct IFC
decomposition parent. Archi does not determine sides from geometry. An
unassigned direct railing leaves the unchecked side **unresolved**. An
expected side with no assignment and no remaining direct railing is
**missing direct side evidence**, not necessarily missing a physical
handrail. A whole-stair link is not a link to a particular flight. One
railing cannot be assigned to both sides in this bounded review; continuous
assemblies and indirectly linked objects need separate inspection.

The optional report fingerprints the exact side review file as well as the
IFC and never establishes physical coverage, a missing installed handrail,
or regulatory requirements. Only explicitly listed flights are considered.

In the local editor, select the exact IFC under **Upload a drawing** and open
**Review stair handrail records**. Choose the same review JSON as for the CLI,
then select **Check stair sides**. The check compares the two exact file hashes,
shows reviewer expectations separately from model records, and only sends the
files to the editor running on this computer. It does not save or build a project.
Use files no larger than 8 MiB for IFC and 16 KiB for JSON.
