# Optional IFC4 concept handoff for the original terminal six-room save

Local operation only. Install the optional geometry dependency listed in requirements-ifc.txt using the same environment as the app. Start with --enable-six-room-ifc. To create a new terminal six-room revision also use --enable-measured-composite-save. This does not enable the separate North-move workflow. No additional edit or extra saved revision is created by exporting.

Open a saved terminal North + West composite, choose Export → Six-room concept (IFC4). The download is the full selected revision, not the visible layers, selection, latest fallback or unsaved draft. The local read-only GET endpoint /api/projects/{id}/export/split-ifc?revision=N accepts exactly one explicit revision. Example filename: archi-six-room-r3-concept.ifc. IFC-SPF attachment MIME application/x-step follows [buildingSMART IFC formats](https://technical.buildingsmart.org/standards/ifc/ifc-formats/). Export is hidden without the option, the needed optional engine or an eligible revision. Requests then refuse rather than return a substitute file.

The handoff contains 14 walls, 4 floor strips, 4 canopy panels, 6 named spaces and 7 hosted unfilled wall openings. The six volumes end at wall height; they exclude circulation and the court. An opening is a wall cut, not a door leaf, frame, hardware or certified clearance. Coordinates are millimetres from exterior southwest with finished floor Z=0 (+X east, +Y north). It is a local design concept, not georeferenced, not an engineered or regulatory model, and not an IFC import, native Revit or editable Archi round trip. Inspect the model in your receiving BIM system before downstream use.

The origin is a sealed terminal revision only (archi-north-west-composite-save:v1). The separate North-move consent version, its edited successor, drafts, pending states and all earlier profiles are excluded from this path. The existing generic IFC path is unchanged in scope. Project/class/role GUIDs remain stable; the project description includes the revision and STEP digest. Timestamps may differ. The server independently reopens its temporary IFC and checks schema, room placements, hosted voids and material against the 22 sealed STEP solids before returning bytes. Room labels and geometry travel with the file.

Optional acceptance checks, run in an isolated workspace with the normal CAD dependencies, Playwright, and archi + tests on PYTHONPATH:
- python tests/test_composite_ifc_contract.py
- python tests/test_six_ifc_http.py -v
- python tests/six_ifc_browser.py --chromium PATH --out NEW_DIRECTORY
- python tests/six_ifc_receipt.py NEW_DIRECTORY/1440/archi-six-room-r3-concept.ifc NEW_DIRECTORY/source.step

These checks read the output in a separate test harness with IfcOpenShell and OCP, not with proprietary BIM software. Also run the existing general IFC, courtyard and original composite export regressions before promotion.
