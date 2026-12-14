# Three-bay corridor preview (local opt-in)

Earlier independent experiments used a synthetic core; this app path deliberately does **not** accept one. Five stored shell solids are mandatory. Do not use for a source with missing obstacles, locks, services or incomplete dimensions.

The optional local --enable-locked-corridor-preview switch is independent of the two-room switch. There is no default capability, edit, apply, export, generated file, approval token or new V3/V4 support. The sole endpoint is POST /api/projects/{id}/locked-corridor-preview. It checks the chosen order only, never substitutes an unrequested one. Preview response is an ephemeral horizontal cut, room extents and clearance evidence. D9002–D9004 are temporary opening labels, not project marks. No doors, structure, ventilation, accessibility or egress certification.

## Source and geometry gate
Only the current revision 2 immediately following an exterior lock on a rectangular deterministic written brief. Require origin revision 1 with identical project ID, model and authorized typed source; preserve provenance without returning private source text. Require exactly one south threshold-free entry near the west side. Reject richer sources, windows/doors at spine or separator contacts, imported plans, existing partitions, injected locks, fractional measurements and unsupported room counts. No arbitrary client CAD, source or lock fields. Fingerprint is domain-separated from the two-room capability and rechecked on the server, not an authorization token.

The entry center determines the west corridor width by symmetry. Client provides exactly three unique bay IDs, clear depths and increasing doorway stations measured north from the south wall's inside face, all in mm. Program reserves a 150 mm longitudinal spine and two 150 mm dividers, one centered-station 1,000 × 2,200 clear void in each bay, at least 200 mm at either jamb, and 900 × 2,100 clear trunk and branches. These are fixed study choices, not design requirements. Exact room depths plus dividers must fill the protected interior. Each bay extends to the east inner face. Contact with a projected exterior aperture rejects that order.

Reopen saved STEP and verify the five solids against checked source using bounds + native common volumes. Use the saved bodies directly, build three additional solids only in memory, verify their volumes and pairwise noninterference, check all three voids and each connected path segment by native material intersection and positive-volume overlap, check exact closed separator/spine outlines at +1000, recheck selected head. Fail closed. This is an isolated geometric check, not a native authoring topology.

## Reproduction and acceptance
With native dependencies configured, from the checkout root:

    export PYTHONPATH="$PWD/archi:$PWD/tests:$PYTHONPATH"
    python -m unittest -v test_locked_corridor_preview test_locked_layout_preview
    export ARCHI_CHROMIUM=/absolute/path/to/chrome-headless-shell
    python tests/locked_corridor_browser_check.py "$(mktemp -d)"

The browser check uses a fresh loopback synthetic store, explicit R1 create and R2 lock, no other writes. Require valid measured polygons and prism on 1440 click and 390 touch, no horizontal overflow; reject Study first at the existing W01 band; stale drawings must disappear; revision 1 unavailable; malformed, extra, stale and apply cases refused; no saved-file hash changes; restart disabled must hide feature and return 404. Also require full integrated regression and dedicated provenance/STEP corruption and combined-switch checks before release.

For combined-switch and provenance tests, set ARCHI_ROOT to the checkout root and run:

    python tests/locked_layout_provenance_browser_check.py "$(mktemp -d)"

It uses separate synthetic stores to verify both flags together and reject source drift,
a valid but foreign STEP, and an empty STEP without a new write or stale drawing.
