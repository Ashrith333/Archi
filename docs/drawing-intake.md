# Drawing intake envelope

Archi currently builds a single, orthogonal, one-storey exterior envelope,
a single slab, and dimensioned rectangular door and window openings. It
does not trace arbitrary linework, create interior walls, interpret structural
or MEP drawings, or infer a complete architectural model from a raster image.

Supply written evidence for:

- Exterior east–west and north–south extents, wall thickness and height, and
  slab thickness or underside.
- An explicit south-west origin and zero finished-floor datum.
- Each opening's identifier, named exterior wall, centerline, clear width
  and height, and sill or threshold datum. Head elevation plus sill may
  establish height where the notation is recognized.
- Unambiguous units, through a sheet or drawing-set note or explicit units on
  the measured value. Archi normalizes supported metric and imperial notation
  to millimetres before creating exact solids.

The local parser reconciles supported indications across pages. Explicit
unsupported scope, conflicting values, unrecognized required evidence, and
ambiguous references block creation rather than committing a generic shell.
For ordinary PDF creation, use a single exact value on each recognized shell
or datum callout, with supported explicit units or a clear drawing-unit note.
For example, `Wall thickness = 185 mm` and `Wall thickness = 18.5 cm` agree.
An unfamiliar unit, malformed thousands grouping or a competing alternative
in a recognized callout is not silently replaced by another note. Correct the
specified sheet and upload the drawing again; no project is saved on refusal.

The supported raster door-width clarification is limited to the documented
A101/A201 D01 case. A separate [born-digital width review](vector-pdf-width-review.md)
can resolve one qualified discrepancy. Other conflicting evidence needs corrected
source input. Original linework is not an authority for guessed dimensions.

Install local Tesseract for image-only PDF pages. OCR can misread otherwise
unambiguous text; results still require source review. This is not a promise
to understand all scans, all bilingual notation, multiple drawing revisions,
or arbitrary drawing semantics. Pasted or uploaded content cannot enable the
optional model checker: operator configuration controls it. When enabled,
a difference between its answer and the local vector parser stops the build.
The automated tests use a mocked provider and do not establish live accuracy.

## Verified intake milestone

Independent inspection reopened STEP from two unfamiliar vector drawings and
one image-only drawing. All three matched analytical ground truth, including
opening voids and millimetre geometry; occupied-volume comparisons found
zero added or missing volume at the test tolerance (1 mm³). One control used
an opening positioned from the opposite end of its wall. Four negative
drawings were refused without saving a project, including an explicitly
L-shaped, multi-storey design an earlier build silently reduced to a box.
One additional scanned drawing was rejected because its lone slab measurement
did not state what it measured. That is a supported-input limitation, not a
successful import. Synthetic reference drawings stay outside the repository.

The previous two benchmark workflows remain a separate regression gate.
The opt-in AI check also has offline protocol and no-commit-on-failure
coverage; no live model quality or cost claims follow from those tests.
