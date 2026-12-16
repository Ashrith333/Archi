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

## Inspect ordinary DXF linework without building a model

Select a DXF in **Upload a drawing**, then choose **Inspect DXF**. The
read-only preview draws the file's planar linework and lists its used layers,
entity counts, and per-layer and overall bounds. Toggle a layer to isolate
the drawing visually; the displayed measurements continue to describe the
full inspected file. Source layers marked off or frozen are identified;
preview colors are for legibility, not original CAD styles.

This is a small ASCII model-space profile, not general DXF or DWG support:
R2010 (AC1024), R2013 (AC1027), and R2018 (AC1032), with explicit
`$INSUNITS` for millimetres, centimetres, metres, inches, or feet.
It accepts **LINE**, straight, zero-width **LWPOLYLINE**, **CIRCLE** and
**ARC** at XY, Z=0 with standard extrusion, declared layers and verifiable
model-space ownership. The file can be up to 1 MiB, with 250 entities,
96 declared layers and a 3,000-point inspection budget. Bounds are converted
to millimetres and include actual arc extrema, not the whole bounding circle.
The profile rejects mixed unsupported entities, custom blocks, paper-space
content, XREFs, binary DXF, unverified units and elevations, mesh and hatch,
text/dimensions, and bulged or wide polylines rather than returning a
misleading partial preview.

The inspection is local to the currently selected file. It does not save a
source file or provenance, produce an editable plan, infer walls or rooms,
create a project, or change the current revision. No external references
are loaded. **Build model** is unchanged and requires the tagged Archi
Envelope profile for DXF. If you export a simplified linework copy from
another CAD tool, keep the original and check which content was excluded.

Programmatically, POST the raw file bytes as `application/dxf` to
`/api/dxf-inspection`. The response is inspection evidence only; it has no
project ID, revision or save token.

### Create a simple shell from two chosen outlines

For a supported ordinary DXF with at least two eligible outlines, **Inspect
DXF → Review shell from two contours** offers native closed four-vertex
rectangles that are exactly axis-aligned and convert to whole millimetres
without snapping. Choose the **outer wall face** and **inner wall face**
yourself, then enter the **wall height** and **slab thickness** in whole
millimetres. The two selected contours are highlighted in the drawing.

The inner face must be strictly inside the outer face, with identical
40–1,000 mm offsets on all four sides and at least 500 mm clear inside each
way. Duplicate boundaries, open or diagonal outlines, fractional
millimetres, and unknown units do not qualify. The shell fits the existing
1:50 drawing window. Wall height (1,800–6,500 mm) and slab thickness
(40–600 mm) are explicit user inputs, not measurements from the drawing.

**Review selected shell** computes the normalized footprint and preflights
four solid walls and one slab without saving anything. **Create reviewed
shell** creates a separate concept project starting at revision 1 with the
exterior locked. File bytes and exact selections/inputs must match the
signed review. Repeating the same valid create returns the same project.
Changing the file, selections or heights, or restarting the service,
requires a fresh review before creating. The original file is not kept; the committed record retains its
fingerprint and selected boundary evidence. The source southwest point
becomes the local model origin, with the finished floor at Z=0.

Only the selected outlines are used. There are no inferred doors, windows,
partitions, room names, roof, floor levels, georeferencing or structural
claims. This is a limited native shell, not an editable recreation of
arbitrary linework. You can add supported interior partitions afterward.
Existing inspection and tagged DXF **Build model** remain separate.

The JSON review endpoints are `POST /api/dxf-shell/preview` and
`POST /api/projects/from-dxf-shell-review`. Send `dxf_base64`,
`outer_index`, `inner_index`, `wall_height_mm`, and
`slab_thickness_mm` from the exact inspected file and its
`whole_mm_rectangles` list. Only the create request includes the returned
`review_token`.

### Renovating an existing shell

Select **Lock exterior from the first revision** before Build model. For a
supported rectangular shell, check the overall dimensions and exterior
opening count against the drawing. Edit supported interior partitions only
after checking the model. The lock is an editable Project rule, not a
certification that all features in the source were reconstructed.

The ordinary upload accepts multipart `lock_exterior=true`; omit the field
to retain the source's normal policy. This option cannot turn off mandatory
locks. In the two-page PDF width review, keep the same flag on preview and
creation: the signed choice also binds protection. DXF inspection by itself
still creates no project. A missing opening position or unitless tagged DXF
is not permission to infer measurements.

`tests/test_villa_protection.py` exercises synthetic PDF and DXF shells,
including refusal of an exterior change, addition of an interior partition,
and a fresh read of the saved geometry. It does not test arbitrary real
villa plans, structural suitability or airflow.

### When inspection suggests an L-shaped shell
On a supported DXF with two visible matching six-corner outlines, the
main **Inspect DXF** view can show a measured-L hint. The hint does not
confirm that either contour is the outside boundary or build a model.
It is not a general DXF or DWG importer.

Open the separate measured L-v2 workspace as described in its
[local runbook](measured-l-v2-experimental.md). Choose the original DXF
yourself, run its inspection, and compare the complete SHA-256 fingerprint
with the main inspection. Only proceed if they match and the outlines
are the ones you intended. Choose the outer and inner contours explicitly.
Nothing is preselected or sent automatically between workspaces. Either
workspace can still refuse hidden, unmeasured, invalid or unsupported
drawing data. This is not a cross-workspace project migration.

### Calibrated PNG to editable rectangular BIM

In **Upload a drawing → Build from a calibrated PNG**, inspect a clean,
binary top-down PNG. Inspection only shows observed pixels: a complete,
uniform rectangular exterior, two aligned freestanding interior traces and
the visible gap between them. It has no scale, no saved project and no
inferred model. The first supported profile is purposefully narrow; a
perspective photo, labels and marks, skew, ambiguous extra linework, open
exterior or unequal scales are refused, not silently simplified.

Enter the two independently known exterior dimensions in millimetres;
one from each axis. They must independently imply the same exact
millimetres-per-pixel ratio. Confirm the highlighted gap is a doorway,
and check the suggested wall, slab and doorway heights. These vertical
values are reviewed assumptions, never measurements from the PNG. Change
the inputs or image and review again before creating. The model records
which dimensions were supplied independently and which were reviewed
non-image values. No hidden windows, rooms, finishes or structure are
inferred.

**Create reviewed BIM** explicitly saves revision 1 with an exterior
lock, editable native partition P01 and hosted doorway D01. In Interior
partitions, a doorway shift changes D01 in a new revision. IFC4 export
carries typed walls, stable marks and a native hosted opening. The
original PNG is not persisted; the immutable review retains its SHA-256
and bounded calibrated contour evidence. This is not a general
image-to-BIM, survey or construction workflow. In-image dimension
extraction and user confirmation is a separate next milestone and is
not performed by this gate.

This slice is for the exact local loopback workspace only. It validates a
bounded PNG profile with pinned Pillow, not arbitrary image decoding or an
ingress sandbox. Hosted uploads and public reverse proxies are not part
of this support. Use synthetic or trusted prepared local plans for the
first acceptance run.

The **Two perpendicular interior partitions** layout is an explicit separate
profile for binary plans with four distinct traces. The two complete wall
footprints may not cross, overlap, or meet, even where a doorway breaks an
ink trace. Confirm each colored gap independently. Both gap rectangles,
the exact source digest and the reviewed dimensions are signed together
before saving. One assumed doorway height applies to both openings; no
height is measured from the plan. The single-partition layout is unchanged.

### Annotated drawing evidence check (read only)

From ordinary drawing intake, open **Check the drawing without uploading
it**. The browser retains the original opaque PNG only for that tab, displays
a non-destructive crop or polarity, and lets you place reference points
at two printed witness spans. Enter their printed lengths in mm after
checking the units. The independent-scale residual and optional local
edge evidence are for review, not approval of the separate calibrated
binary-PNG builder. No model, saved project, or export is produced. Cancel,
replacement, or leaving the check clears the drawing and the evidence.
Transparent and partially transparent pixels are refused before display
or evidence scoring.
