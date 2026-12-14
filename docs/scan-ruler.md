# Scan ruler (local opt-in)

Start Archi with `--enable-scan-ruler`. In **New model**, choose
**Measure a scan** to open the separate local ruler. Choose a simple, flat,
image-only PDF with exactly one full-page scan and one scale. The ruler is
independent of Build model: it does not infer walls, create a model,
attach the scan to a project, or save any revisions.

1. Mark both endpoints of a known dimension as Reference A. Type the
   known length and choose mm, cm, m, ft or in. Use the labelled X/Y
   fields if you prefer keyboard entry.
2. Mark a separate, perpendicular dimension and enter Reference B.
   Each span must cover at least 200 pixels in the inspection grid. The
   references must not cross or touch.
3. Choose **Check scale**. Confirm only after verifying both displayed
   conversions and scale agreement. If the scales differ by more than 1%,
   no measurement is available. The ruler uses A, not an average.
4. Choose **Measure** and select two points. The result is an estimate in
   millimetres. Changing either reference or choosing another file clears
   the scale confirmation and all readings.

The 1% check is agreement between the two selected references, not a
claim of measurement accuracy. Use only as a reference and verify on
site. Perspective, stretched sheets and plans with several scales are
not reliable. Selecting an image does not establish that it is flat or
accurate throughout.

## Accepted PDF envelope

One conventional, unlocked image-only PDF up to 8 MiB, 8 million source
pixels and 8,192 pixels per side, with one opaque 8-bit grayscale or RGB
image covering the page. OCR text, vector overlays, annotations, crop,
stretch, encryption, multiple pages and packed or incremental object
tables are refused. The preview is at most four million pixels (large
source scans require even dimensions for exact downsampling).
The PDF's quarter-turn orientation is handled once. DPI, apparent wall
geometry, paper dimensions and title-block scales are never used to
choose a scale.

Preview decoding uses a separate local process with memory, CPU and wall
clock limits. No model provider or project store receives the scan.
This is a loopback-only tool and not an OS-level security sandbox; do not
make the decoder publicly accessible. The temporary review digest ties
the reading to the same displayed inputs, not to a user identity or
signature.

## Reproduction

With Archi's local dependencies and Playwright Python installed:

```sh
export PYTHONPATH="$PWD/archi:$PWD/tests:$PYTHONPATH"
python -m unittest -v test_scan_ruler test_scan_ruler_wire test_scan_preflight test_bounded_preview_worker test_scan_preview_worker test_scan_http
node --test tests/scan_ruler_ui.test.cjs
scratch=$(mktemp -d)
export ARCHI_CHROMIUM=/absolute/path/to/chrome-headless-shell
python -B tests/scan_ruler_browser_check.py "$ARCHI_CHROMIUM" "$scratch/browser"
mkdir "$scratch/race"
OUTPUT="$scratch/race" python -B tests/scan_ruler_race_browser_check.py
```

The browser script makes its own synthetic PDF and loopback store. It
does not require existing projects, a customer drawing or online access.
