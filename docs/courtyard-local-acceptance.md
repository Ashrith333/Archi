# Local developer acceptance: measured courtyard

This runs the checked-in synthetic test cases against real local HTTP and CAD.
It is not a hosted or owner acceptance test and does not use a private plan,
credentials, a browser session, or an AI service.

## Environment and command

Use CPython 3.12 on a platform with compatible wheels for the pinned native
dependencies. From the repository root, prepare an isolated environment:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tests/run_courtyard_acceptance.py \
  --profile core --receipt ./courtyard-core-local.json
```

On Windows, use the corresponding interpreter under `.venv\Scripts`. For an
offline install, supply a separately prepared, trusted, platform-matching
wheelhouse with pip's `--no-index --find-links <wheelhouse>` flags. The runner
does not install software or start a hosted service.

The **core** gate tests exact STEP/GLB, measured DXF intake and DXF plan output,
scaled vector PDF and sheet previews, signed interior and court edits, lock
behavior, and immutable historical revisions. For **full**, also install the
pinned IFC dependency:

```sh
.venv/bin/python -m pip install -r requirements-ifc.txt
.venv/bin/python tests/run_courtyard_acceptance.py \
  --profile full --receipt ./courtyard-full-local.json
```

Full additionally requires a working Rhino3dm and IfcOpenShell import and tests
native 3DM/IFC readback, portable snapshots, and the read-only DXF outline.
Core never claims verification of native 3DM or IFC based on incidental
dependency availability. Any missing required dependency stops the selected
profile with an explicit unverified receipt. Tesseract is not needed.

The test server binds only to the local loopback at a temporary port. Test
project stores and dependency caches are temporary. The runner removes the
OpenAI API key from its test process and forces `STUDIO_ASTRA_VERIFY=0`. It
does not write acceptance data to a project directory or bypass project locks.
Use a new receipt filename on each run; the output is not overwritten.

## What the receipt means

The JSON receipt includes a SHA-256 fingerprint of the requirements,
application and test sources, the runtime and dependency versions, each exact
test and its result, and the named claims supported by passing tests. Native
formats are only marked verified for the audited synthetic scenarios. Missing,
not selected, skipped and failed checks are distinct. Exit code zero means
every selected check passed. The receipt does not include stack traces,
project identities, CAD files, raw data, or signing material. Console output
has developer diagnostics separate from this receipt.

The fixtures are independently measured authored courtyard DXFs with explicit
units and off-origin dimensions. The acceptance checks signed intake, default
exterior protection, a real in-room passage edit under that protection,
deliberate rule changes for court resizing, exact occupied material and hosted
voids, and same-project restore into a new revision. Historical file checks
apply to retained revisions, not cross-machine byte reproducibility.

These are bounded centered-courtyard workflows. Results establish neither actual
deployment nor support for an arbitrary DWG, IFC or villa plan, commercial
desktop-application certification, surveyed site facts, structural/code
compliance, or feature parity with another product. The suite is a local
engineering gate, not final product acceptance.
