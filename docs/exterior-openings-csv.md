# Exterior opening schedule CSV (local opt-in)

Start Archi with `--enable-openings-csv`. On an eligible saved revision,
choose **Export → Exterior openings (CSV)**. The download is for the
explicit revision you're viewing, not a live or latest project report.
The CSV stays revision-pinned when you open an older version in History.
Full-model scope only: it cannot depend on visible/selected layers.

The schedule includes the validated opening mark, wall host, datum, center,
jambs, width, base above finished floor, head and height. All lengths are
in millimetres. Stations on north or south walls increase west to east;
stations on east or west walls increase south to north. No project title,
free-form labels, prices, quantities, inferred door assemblies or construction
approval claims are included. It describes exterior openings only.

The first profile is limited to supported ordinary rectangular PDF, DXF or
IFC source models with unfilled exterior openings. Authored composites,
courtyards, partitions, window assemblies and unsupported revisions refuse
the export. Invalid scopes or missing revision numbers never fall back.

For the original synthetic workshop, D01 moves 300 mm east from 1,750 mm
to 2,050 mm. The archived CSV and STEP must remain byte-identical; W01
remains fixed. The browser proof downloads both formats before and after
the edit and from History. The separate FreeCAD test subtracts the
actual host-wall solids from their intact envelopes, then verifies the
through-void geometry against the CSV.

```sh
export PYTHONPATH="$PWD/archi:$PWD/tests:$PYTHONPATH"
python -m unittest discover -s tests -p 'test_opening_csv*.py' -v
scratch=$(mktemp -d)
python -B tests/opening_csv_browser_check.py \
  --chromium /absolute/path/to/chrome-headless-shell --out "$scratch/browser"
native=$(mktemp -d)
# Use a Python environment that can import FreeCAD and Part:
python -B tests/verify_synthetic_opening_csv.py \
  --receipt-root "$scratch/browser/desktop" --out "$native/openings"
```
