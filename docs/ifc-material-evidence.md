# Read-only IFC4 material assignment review

Install the repository's optional `requirements-ifc.txt`. Record the SHA-256
of the exact exported IFC before review, then run:

```sh
python tools/review_ifc_materials.py building.ifc --sha256 RECORDED_SHA256
```

The input is never edited. This only reviews IFC4 wall, slab, door, window
and railing occurrences and their subtypes, with a 4,096-occurrence and 32 MiB
limit. Outputs identify the occurrence and relationships by IFC GlobalId, and
trace material definition class and STEP instance number in the hashed file.
The selected link is the explicit occurrence link when present; otherwise
the sole compatible IFC type's assignment can be inherited. This follows
[IFC4 material association precedence](https://standards.buildingsmart.org/IFC/RELEASE/IFC4/FINAL/HTML/schema/ifcproductextension/lexical/ifcrelassociatesmaterial.htm).
Conflicting links and unsupported type inheritance remain ambiguous rather
than selecting one silently.

`presentation_only_observed` means the reviewer saw a style on a direct
representation item but found no occurrence/type material link. This does
not inspect mapped geometry, presentation layers, or material appearance.
`no_assignment_found` does not mean no style, physical material or finish.
The report does not verify layer or constituent composition, installed work,
finish approval, schedule consistency or complete IFC schema validity.
