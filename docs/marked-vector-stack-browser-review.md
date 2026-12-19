# Review a marked five-level drawing in Archi

Open **Review a marked five-level drawing** beside the main drawing upload on
the local Archi page. Select the original marked vector PDF and its paired JSON
manifest, then choose **Review drawing**. A review does not build a model, create
an export, or change an open project. Changing either file clears old evidence
and cancels any pending browser response.

After a successful first-floor-void review, **Download verified slab IFC4** is
a separate action. It requires optional local IfcOpenShell support. The local
worker rechecks both original files, builds and reopens the IFC4 in memory, and
returns it only after verification. The browser checks the reopened slab inventory
against the reviewed elevations and exact download bytes before saving. It displays
the five slab tops in millimetres and the first-floor-only through-void; a missing
or inconsistent readback blocks the download. The app does not save either source file,
the export, or a project. Your browser handles saving the download. A new
file selection requires a new review. The IFC4 contains five typed slabs and
the first-floor opening only, not a complete building or native Revit families.

The review is limited to the [marked vector sheet profile](marked-vector-stack-review.md).
It reports the shared drawn footprint and level-specific void, and lists the
supplied slab tops and thicknesses separately. Those vertical values are
checked for order and overlap, not read from the drawing. The review does not
verify walls, columns, or construction readiness.

Generate an independent fictional sheet and manifest from the repository root:

```sh
trial="$(mktemp -d)"
python tests/multi_level_vector_fixture.py "$trial/fixture"
```

Choose the generated `holdout.pdf` and `holdout.json`. To try a refused
review, choose both files named `missing-footprint` instead. Both examples are
synthetic and contain no customer data. The browser accepts a PDF up to 256 KiB
and a manifest up to 32 KiB. Inputs are reviewed in memory in the local app's
isolated worker. As with the local CLI, use only trusted files; the worker is
resource-bounded, not a security sandbox.

### Measured wall and opening evidence

The local review page also offers **Measured walls** and **Measured walls and
one opening**. Choose the mode before clicking **Review drawing** and select the
original marked PDF with its matching [wall manifest](marked-vector-stack-walls.md)
or [opening manifest](marked-vector-stack-opening-evidence.md). The wall mode
reports measured rectangles and the opening mode adds one witnessed span in its
host wall. These modes do not generate geometry, infer heights or door types,
save data, or enable the slab-only IFC4 download.
