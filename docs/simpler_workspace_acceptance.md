# Test the simpler local workspace

Use synthetic fixtures only. Start Archi on loopback with a new private
data directory. The optional North composer, two-wing suggestion and six-room
Save are independent launch flags. They are not enabled by default. The brief
check is read-only without a flag.

## Case 1: Short brief to a precise question
1. Open the written-brief tools. Enter “Site location: Pine Ridge; style:
   Modern tropical; rooms around a central courtyard; plot about 80 by 82 ft
   for 8–10 people.”
2. Select **Check brief details**. Expected: approximate plot size, the
   occupancy range and labeled style/site. No house footprint, model or project
   is created. Answering the displayed question in the brief editor is still
   an input change; it doesn't build anything.
3. Expand **See wording from the brief**. Each excerpt must actually appear in
   the input. Changing the brief discards the prior check and its excerpts.
4. Repeat with conflicting site labels. The checker must not silently pick one.
   Editing the text or switching sources must never present stale details.

## Case 2: Two one-sentence edits to the same project
1. With **--enable-north-room-composer**, open the latest eligible North
   five-room revision whose exterior is locked. Keep the earlier revision's STEP.
2. Ask to move the divider 420 east between the exact room names. Reply “mm”
   to the missing-unit question. The exact proposed cut should appear, but
   History should not change until you explicitly Save.
3. Ask to move the North walk doorway for an exact room 10 cm east. Only the
   named doorway should move; save this separately. The two edits should appear
   as separate revisions of the same project.
4. Reopen the original revision, download STEP, and check the file is
   byte-for-byte identical. In the current plan verify the exterior, courtyard
   and unselected North doorway have not changed.
5. A request to “move it a bit”, a mixed request, or a proposal from an out-of-date
   revision must not auto-apply. Cancel must leave model and History unchanged.

## Case 3: Balanced drafts without an accidental Save
1. With **--enable-balanced-six-room-suggestion**, on an eligible locked
   four-room concept, provide four clear room names, a shared divider
   thickness and the two shared doorway sizes.
2. Select **Use these measurements**. Both sets of fields should fill. The
   app must not perform another preview, Save or History update until you ask.
3. Check both measured wings and the combined proposal. Four clear walk
   openings and the existing court must remain. A width that will not fit
   either wing must fail as a pair rather than silently narrowing openings.
4. If six-room Save is enabled, use Prepare and confirm in separate steps.
   Expect one terminal view/export revision, and unchanged start files in
   History. Confirm STEP, GLB and SVG; do not expect a six-room PDF, DXF or IFC.

Run at desktop and narrow touch widths. These are concept and software
checks, not site, permit, ventilation or construction verification.
