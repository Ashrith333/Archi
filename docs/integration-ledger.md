# End-to-end integration ledger

A passing unit test, a visible control, and a valid file header do not count as
a completed workflow. Verify the same application snapshot on desktop and touch,
then use out-of-process evidence for saved geometry and downloads. Use only
synthetic input here. Begin each scenario in a fresh store and retain old files
when the scenario includes revisions.

| Scenario | Preconditions and actions | Observable acceptance |
|---|---|---|
| Six-room IFC | Open terminal opt-in revision, download its IFC and STEP on desktop and touch, then independently read both. | 6 named spaces, 7 unfilled hosted openings and 22 matching solids in mm; revision fingerprint agrees with the STEP. Historical/ineligible revisions and flag-off do not offer the IFC path. Revit still requires a separate import test. |
| Locked-layout preview | Reviewed rectangular written shell at locked R2, one opening conflicts, one layout may fit; repeat with two acceptable room orders. | Verified dimensions and 3D clear route, no change to saved project, conflicting option refused, stale or malformed revision refused. Test actual request and response, not synthetic browser response. |
| Layout response order | Hold older successful Compare result, change dimensions and submit again, display the newer result first. Repeat with History and switching projects. | Older reply cannot replace newer cards, display an error in another project, or write a revision. Fresh results remain available. |
| L-DXF file identity | Manual inspect in each local workspace, then change a comment while keeping visible contours and filename. | First pair match the complete file hash. Changed-byte file shows a different hash and unselected contours. No cross-origin transfer, automatic inspection, commit or mutation. This is a human-visible comparison, not cross-workspace enforcement. |
| Protected villa | Vector PDF import with explicit exterior lock, store plot/site and footprint independently, refuse exterior move, then save interior partition and measured doorway movement; restart and reopen. | Project identity and exterior remain unchanged; interior change is the stated amount; actual downloads from prior revisions stay byte-identical and geometry reopens independently. Unsupported sources and revision flags are refused. |
| Chat and History | Preview and cancel a plain-English change, repeat and save; compare Rn→Rn+1; open old revision read-only, then deliberately restore it. | Explicit unsaved vs saved state, no cancel side effect, comparison references the true revisions, old version read-only, restore creates Rn+2, and reload retains the current revision. |

Record fingerprint, fixture, viewport/input type, expected and measured values,
artifact hashes, and failure/refusal for each scenario. Treat cross-browser,
cross-application, complex imports, and additional project families as
unverified until their specific receipt exists. Successful local tests do not
certify public hosting or production access controls.

## Run the browser checks

Use an isolated local checkout with its native CAD dependencies, the Playwright
Python package and an installed Chromium binary. Use a unique output directory
outside the checkout for each invocation; all fixtures are synthetic.

```sh
export ARCHI_ROOT="$PWD"
export PYTHONPATH="$PWD/archi:$PWD/tests:$PYTHONPATH"
export ARCHI_CHROMIUM=/absolute/path/to/chrome-headless-shell
scratch=$(mktemp -d)
python -B tests/live_model_browser_check.py "$PWD" "$ARCHI_CHROMIUM" "$scratch/model"
python -B tests/live_model_browser_check.py "$PWD" "$ARCHI_CHROMIUM" "$scratch/no-webgl" --no-webgl
python -B tests/saved_chat_browser_check.py "$PWD" "$ARCHI_CHROMIUM" "$scratch/saved-chat"
python -B tests/measured_l_handoff_browser.py --chromium "$ARCHI_CHROMIUM" --out "$scratch/dxf"
python -B tests/protected_villa_playwright.py --app "$PWD" --width 1440 --browser "$ARCHI_CHROMIUM" --out "$scratch/villa-desktop"
python -B tests/protected_villa_playwright.py --app "$PWD" --width 390 --browser "$ARCHI_CHROMIUM" --out "$scratch/villa-touch"
mkdir "$scratch/race"
OUTPUT="$scratch/race" python -B tests/locked_layout_race_browser_check.py chromium
```

These checks drive browser controls through real local HTTP. The Model check
verifies its actual mesh and camera movement as pixels and coordinates. Archi
projects triangulated 3D using Canvas 2D; it does not require WebGL. The
delayed-response test intercepts real responses only to change delivery order,
not to simulate geometry.

## Independent STEP readback

For the two synthetic villa receipts from the browser commands, use a Python
environment with FreeCAD's native `FreeCAD` and `Part` modules:

```sh
native_receipts=$(mktemp -d)
python -B tests/verify_synthetic_villa_step.py --receipt-root "$scratch" --out "$native_receipts/villa-step"
```

The verifier opens all eight STEP files with FreeCAD, checks the browser receipt
hashes, and independently compares the occupied volume of exterior walls and
slab against the first revision. It verifies that only the interior partition
changed when the doorway moved 175 mm. This does not verify IFC or Revit.
