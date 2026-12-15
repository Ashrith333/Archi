# Local release checks

Run from a Git checkout with Python 3.12, Node.js with its built-in test runner,
and the Archi native wheels installed. Install both requirement sets in a
virtual environment to run these gates, including the pinned IFC dependency.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-ifc.txt
python -I tools/release_check.py --smoke > /tmp/archi-smoke.json
python -I tools/release_check.py --full > /tmp/archi-full.json
```

- **Smoke** discovers the native test inventory then runs two actual loopback
  HTTP workflows on synthetic fixtures: signed room-width/doorway compound
  Save and fresh reopen with pinned prior artifacts, and IFC X/Y doorway center
  through Save, export and re-import. It also runs every JavaScript unit test.
  Smoke can run in a dirty checkout, with that fact marked in the receipt.
  A smoke receipt is not a full release receipt.
- **Full** requires a clean checkout and proves the snapshot file inventory,
  exact blob bytes and executable modes match the Git HEAD tree (not just
  what Git status reports). It runs every discovered Python
  `test_*.py` case in module-isolated processes, then all JavaScript unit tests.
  Missing required native wheels, discovery errors, duplicate/missing native
  IDs, failures, and skips make the command exit nonzero. Each native module has a 600-second timeout; a timeout fails the check without retry. This is a sequential
  check, not a background build service.
- **Browser** is explicitly marked **not run** in both modes. Use the dedicated
  browser acceptance scripts for any real pointer, viewport, visual or upload
  claims; JavaScript unit-test success isn't evidence of those.

The command does not install packages, open a user project, sign into a
service, or change Git. Tests run on disposable local fixtures with a fresh
temporary home and cache. Both modes run from an extracted working-copy snapshot
of Git-tracked paths only; untracked and ignored files are never executed. This is test-state isolation, not an OS sandbox.
Run only on reviewed source. Keep the JSON output outside the checkout. It
records the commit, dirty flag, source fingerprint, actual counts and native
IDs, pinned dependency checks, exit codes, and explicit browser status.
Without a receipt showing `status: "pass"` and a zero exit code, don't mark
the selected gate as passed. Output omits test tracebacks, machine paths,
credentials and project data. For diagnosis, rerun the failing named native
case or the JavaScript suite directly in a disposable checkout.

Use Python 3.12 with the explicit `-I` (isolated interpreter) flag. Dependency preflight checks imports and native
binding origins against file ownership recorded by installed distributions,
in the same isolated worker import order used by the tests. This isn't a
cryptographic verification of wheel contents. The tool does not inherit
ambient Python or Node import paths.

With dependencies installed in the active virtual environment, do not pass
a wheel path. The optional `--deps-dir` is for a preinstalled developer wheel
directory. When supplied, only that explicit directory is made available to
local Python app subprocesses spawned by test fixtures. Test workers still
verify ownership against distribution metadata before running the fixtures.
