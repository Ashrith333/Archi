# Optional IFC4 concept handoff for the original terminal six-room save

Local operation only. Install the optional geometry dependency listed in requirements-ifc.txt using the same environment as the app. Start with --enable-six-room-ifc. To create a new terminal six-room revision also use --enable-measured-composite-save. This does not enable the separate North-move workflow. No additional edit or extra saved revision is created by exporting.

Open a saved terminal North + West composite, choose Export → Six-room concept (IFC4). The download is the full selected revision, not the visible layers, selection, latest fallback or unsaved draft. The local read-only GET endpoint /api/projects/{id}/export/split-ifc?revision=N accepts exactly one explicit revision. Example filename: archi-six-room-r3-concept.ifc. IFC-SPF attachment MIME application/x-step follows [buildingSMART IFC formats](https://technical.buildingsmart.org/standards/ifc/ifc-formats/). Export is hidden without the option, the needed optional engine or an eligible revision. Requests then refuse rather than return a substitute file.

The handoff contains 14 walls, 4 floor strips, 4 canopy panels, 6 named spaces and 7 hosted unfilled wall openings. The six volumes end at wall height; they exclude circulation and the court. An opening is a wall cut, not a door leaf, frame, hardware or certified clearance. Coordinates are millimetres from exterior southwest with finished floor Z=0 (+X east, +Y north). It is a local design concept, not georeferenced, not an engineered or regulatory model, and not an IFC import, native Revit or editable Archi round trip. Inspect the model in your receiving BIM system before downstream use.

The origin is a sealed terminal revision only (archi-north-west-composite-save:v1). The separate North-move consent version, its edited successor, drafts, pending states and all earlier profiles are excluded from this path. The existing generic IFC path is unchanged in scope. Project/class/role GUIDs remain stable; the project description includes the revision and STEP digest. Timestamps may differ. The server independently reopens its temporary IFC and checks schema, room placements, hosted voids and material against the 22 sealed STEP solids before returning bytes. Room labels and geometry travel with the file.

Optional acceptance checks, run in an isolated workspace with the normal CAD dependencies, Playwright, and archi + tests on PYTHONPATH:
- python -m unittest discover -s tests -p test_composite_ifc_contract.py -v
- python -m unittest discover -s tests -p test_six_ifc_http.py -v
- python tests/six_ifc_browser.py --chromium PATH --out NEW_DIRECTORY
- python tests/six_ifc_receipt.py NEW_DIRECTORY/1440/archi-six-room-r3-concept.ifc NEW_DIRECTORY/source.step

These checks read the output in a separate test harness with IfcOpenShell and OCP, not with proprietary BIM software. Also run the existing general IFC, courtyard and original composite export regressions before promotion.

## Receiving desktop BIM acceptance (not yet verified)

Keep the synthetic IFC, matching source STEP and independent JSON receipt.
Check the IFC SHA-256 against the receipt, and verify that
`IfcProject.Description` is `archi-six-r3-<STEP SHA-256>`. This verifies
consistency with the fixture, not authorship or a digital signature.

1. In a second engine (for example, Revit Desktop), **open the IFC itself**
   using a clean project. Record the application/importer versions, mapping,
   warnings and any defaults. Do not substitute the STEP or enable automatic
   room creation to hide an IFC import issue.
2. Use a plan at Z=1,000 mm and a dimensioned section. For this fixture check
   a 16,300 × 12,300 mm shell, 14 walls, four floor strips and four canopy
   panels. Check the six retained named spaces and their bounds against
   `receipt.spaces`, with Z=0–3,200 mm. Compare with the same floor datum,
   units and orientation.
3. Check seven actual openings in their 190 mm wall hosts. For this fixture
   five are 930 × 2,130 mm and two are 900 × 2,100 mm at finished floor.
   Use `receipt.openings` for individual tags, hosts, bounds and GUIDs;
   do not expect door leaves or fills. Check dimensions to ±1 mm and record
   any import warning, omission or automatic repair.
4. Save a receiving-app copy and reopen it. Recheck geometry and separately
   record retained names, GUIDs and queryable wall/void associations. A
   visible hole with no recoverable association passes a geometry check,
   not semantic preservation. Retain images and the mapping/warning record.

Passing the independent IfcOpenShell/OCP checks above is not evidence that
this receiving-app protocol has passed.
