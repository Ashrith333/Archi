# Save one measured six-room courtyard revision

This is a private localhost engineering preview, off by default. On an eligible
four-room project with an explicitly measured centered court, original South
entry and locked exterior, separately preview the North and West drafts, then
preview the combined six-room option. It leaves your project unchanged.

**Prepare six-room Save** validates both exact drafts and the live revision
again. **Save six-room revision** separately authorizes those exact measurements
after acknowledging the view/export limits. Cancel, reload, a draft change or
a later project revision invalidates the pending review. Nothing is saved by
either constituent preview or by Prepare.

A confirmed Save adds one terminal revision to the same project. The two
changed interior hosts have four actual openings to the walk; the South entry,
court and exterior remain fixed. The saved revision offers native Plan and 3D,
complete STEP and GLB, and the pinned plan SVG. Generic editing, restore, IFC,
A3 and full Sheets aren't offered for this six-room revision. An extra
[derived DXF opt-in](six_room_derived_dxf.md) is view/export only; it doesn't
enable edits or change any stored drawing artifacts. Older
compatible revisions can be reopened and exported through History; reopening
doesn't change the current project. This concept isn't construction or
accessibility guidance.

For local engineering tests only, start the normal app on loopback using
`--enable-measured-composite-save` with a dedicated private data directory.
Stop any earlier Archi processes or direct writers before using the directory.
The standard service rejects another writable launcher over the same
local directory; don't move or synchronize it while running. Separate
measured L-v2/U archives retain their own create-only competing-edit protocol;
they can't share a standard store.
There is no account or tenant/authentication layer; do not expose this publicly.
