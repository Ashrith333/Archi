# Review a marked five-level drawing in Archi

Open **Review a marked five-level drawing** beside the main drawing upload on
the local Archi page. Select the original marked vector PDF and its paired JSON
manifest, then choose **Review drawing**. A review does not build a model, create
an export, or change an open project. Changing either file clears old evidence.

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
