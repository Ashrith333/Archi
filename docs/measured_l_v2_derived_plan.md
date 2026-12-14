# Measured L v2: editable plan DXF derived from a saved interior revision

In your private measured-v2 workspace, open an L project and select revision
2 or 3 in History. **Download plan DXF derived from revision 2/3** follows
that exact selected revision, even when a later one exists. Revision 1
continues to download its original sealed plan; STEP remains sealed for
every revision. The derived file is generated on demand from validated
archive records. It is not a stored, byte-pinned artifact and does not
write, migrate or modify the archive or project. Filename identifies the
revision without exposing the internal project ID.

The R2018 file is 1:1 millimetres in XY model space (`$INSUNITS=4`,
`$MEASUREMENT=1`). It contains two closed shell boundary polylines
(`ARCHI_L_OUTER` and `ARCHI_L_INNER`) and one closed rectangular
partition footprint (`ARCHI_PARTITION_P01`). It uses the same local
model origin as sealed STEP and preserves exact half-millimetre edges
for odd wall thicknesses. Does not contain paper space geometry, native
dimensions, heights, rooms, materials, schedules, IFC or source drawing
content. Editing its linework does not write back to Archi. It is not a
construction drawing or compliance check, and is unavailable for draft,
unrelated profile, unpinned or unsupported revisions.
