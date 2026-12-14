# Exterior opening schedule (optional CSV)

Launch the local server with --enable-openings-csv. Choose a saved revision,
then Export → Exterior openings (CSV). The download covers **every exterior
opening in that revision**, not visible layers, previews or the latest model.
Only plain rectangular PDF/DXF/IFC shells with one or more unfilled openings
are eligible. No partitions, frames, brief-only, courtyard or split models.

GET /api/projects/{id}/export/openings-csv?revision=N requires exactly one
positive committed revision and no layer filter. The UTF-8 comma-separated
file has a header, CRLF endings and a stable mark order. Each row includes
the original source kind (not proof of source accuracy), project reference,
revision and mark. Coordinates are millimetres in the local model. Along the
south and north walls read from west to east; on east and west read from
south to north. Jambs equal centre ± half width; head equals base above
finished floor plus opening height. Dimensions describe modeled voids only,
not leaf sizes, installed clearances, hardware, material estimates or code checks.
No source transcript, custom label or user-entered project title is exported.

From the repository root: python -m unittest discover -s tests -p 'test_opening_csv*.py' -v
