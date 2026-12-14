# Locked two-room layout preview (local opt-in)

Start the loopback app with `--enable-locked-layout-preview`. With the flag off no preview capability is offered and POST returns 404. Only the current revision 2 after locking an unmodified rectangular written brief is eligible. Open the current project, expand **Compare two-room layouts**, choose a saved threshold-free entry, and supply both short room IDs, clear depths, divider thickness, opening width/height, and straight path width/height, in whole millimetres. Compare is explicitly user-triggered and never saves a revision. An eligible card can download its unsaved STEP preview. There is no free-form model input, new project, or apply endpoint for this workflow.

The entry determines the direction of travel. Each room spans the full clear width. The two exact depths and the divider thickness must consume the other clear dimension exactly. Both room orders are examined; a projected exterior opening touching a divider blocks that order even if the opening lies above the horizontal cut. The room marks are preview labels only. P9001 and D9001 are temporary synthetic marks, not reservations. The route is a geometric prism, not an accessibility, fire, ventilation, site or construction determination.

POST /api/projects/{id}/locked-layout-preview takes an exact field set: revision, fingerprint, entry, first, second, first_depth, second_depth, thickness, door_width, door_height, path_width and path_height. Fingerprint comes from project_features.locked_layout_preview. The application uses trusted storage, verifies R1 and R2 source + model agreement and reopens the current STEP. Five source solids, a single spanning partition, butt connections and side-opening bands, exact doorway gap at +1000 mm, zero volumetric path obstruction and unchanged shell are independently checked before native vector contours are returned. No raw source or candidate save authority is returned. More complex models, unverified source kinds, extra keys, fractional input, and historic targets are outside this narrow contract. Internal packing primitives are not a general room generator UI.

## Download the selected preview

Choose **Download preview STEP** on a verified option card. The file contains the unchanged exterior shell and the proposed interior divider. Its name includes `preview`; it is not a saved revision. The source project and its R1/R2 archives are unchanged. Changing the room inputs or the active revision requires reviewing a new layout before downloading again. Refused layouts have no download button.

`POST /api/projects/{id}/locked-layout-preview/step` takes the same exact preview fields plus `entry_order`, the two room IDs in the order returned by that option. No query string is accepted. The server rechecks current R2 and both original STEP shells, recomputes the chosen order, and reopens the generated STEP before returning it as a non-cacheable attachment. If the original geometry or order no longer matches, the request is refused. Only STEP preview is supported; this route neither saves R3 nor returns IFC or GLB.

## Synthetic fixture

8,400 × 7,400 shell, walls 200 mm, south D01, west W07. Living 3200 / Studio 3650 / divider 150 leaves Studio first; Living first touches W07. At 2600 / 4250 both orders fit. Enter a 960 × 2150 opening and 900 × 2100 path. The first fixture preserves an 8000 × 7000 interior. Stored project file hashes must not change during previews.

## Checks

With app native dependencies and Playwright installed, run from the checkout root:

    export PYTHONPATH="$PWD/archi:$PWD/tests:$PYTHONPATH"
    python -m unittest -v test_layout_alternatives test_layout_v3_certificate test_locked_layout_preview
    export ARCHI_CHROMIUM=/absolute/path/to/chrome-headless-shell
    python tests/locked_layout_browser_check.py "$(mktemp -d)" --browser

The browser proof uses a fresh local temporary synthetic store and launches its own loopback server. Omit --browser to run HTTP checks only. Keep test output separate from the repository. The browser proof supplements the full integration and regression suite.
