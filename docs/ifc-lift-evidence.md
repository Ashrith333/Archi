# Review documented lift-to-door links in an IFC4 file

Run locally on your own trusted, uncompressed IFC4 input using the optional
dependency in `requirements-ifc.txt` and the IFC's previously recorded SHA‑256:

```sh
python tools/review_ifc_lifts.py model.ifc --sha256 RECORDED_SHA256
```

The read-only JSON report recognizes an elevator only when the
`IfcTransportElement` occurrence explicitly declares `ELEVATOR`. Name-only
matches, type-only declarations in this default mode, other transport and proxy occurrences, common
storey containment, and inferred spatial proximity do not count.

To include type-only evidence, add `--include-typed-occurrences`:

```sh
python tools/review_ifc_lifts.py model.ifc --sha256 RECORDED_SHA256 --include-typed-occurrences
```

An occurrence whose own type is unset must have exactly one explicit IFC
transport type assignment declaring `ELEVATOR`. The report includes the
assigned type and relationship identifiers. Incompatible, multiple or
contradictory assignments are left unresolved. This option does not use names,
geometry or shared storeys to decide that an occurrence is an elevator.

The report lists `IfcDoor` occurrences directly nested in or aggregated under
each elevator, or joined by the exact `IfcRelConnectsElements` relationship in
either direction. It keeps the source GUIDs and distinguishes doors directly
linked to multiple elevators. For a linked door, it reports the unique explicit
`IfcRelFillsElement` and `IfcRelVoidsElement` chain when present; missing and
ambiguous chains stay unresolved. The opening host is not assumed to be a
shaft wall. No floor, dimension, placement, opening geometry, clear route,
installation, operability, required coverage or compliance is verified. The
output cannot show that a landing door is physically present or absent.

This bounded review does not validate the entire IFC schema, and is not an
upload endpoint or sandbox for untrusted IFC.
