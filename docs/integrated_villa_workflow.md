# Work on an existing measured villa plan

Archi can reopen a supported measured vector PDF or tagged DXF, keep the
recognized exterior fixed, and keep approved edits in one project. This
is measured concept geometry, not a general drawing-to-BIM converter.

1. On import, select **Keep exterior unchanged** before creating the
   project if those walls, slab and façade openings must stay fixed. Fix
   missing or contradictory measurements instead of guessing them.
2. In **Project brief**, save a declared plot size and house footprint
   separately. Both are reference facts: saving them does not move or resize
   the model. Keep an approximate source marked approximate. Inputs
   marked unknown stay unknown.
3. Preview a supported interior edit. Check what will move, what will stay
   fixed, and any measured fit issues. Saving appends a revision; a preview
   or a clarification does not save a geometry change. Earlier revisions
   reopen without becoming the current version.
4. Export the supported plans and measured CAD files from the selected
   revision. Where available, **Presentation image** makes a local technical
   PNG from the saved mesh; it doesn't invent finishing details, make a model
   edit, or include an unsaved proposal. It is not a photorealistic render.

## Separate measured courtyard options

The six-room courtyard profile comes from an eligible measured four-room
courtyard; it is **not** a feature of every imported rectangular villa plan.
The original terminal six-room Save remains a read-only view/export
revision. With the corresponding local flags, that terminal profile can
offer [layered DXF](six_room_derived_dxf.md) and a single measured A3 concept
sheet at 1:50. Local launch flags: --enable-six-room-plan-dxf and
--enable-six-room-plan-a3. A3 is not a complete construction sheet set.

A separate opt-in [North divider follow-on](six-north-sprint.md) allows
one exact measured move, only for revisions created with that explicit
consent. Older terminal saves remain uneditable. The editable profile
does not offer the terminal DXF or A3 exports until its own native cut is
supported; STEP, 3D view, and native plan remain available on supported
revisions. Do not expose these local-only tools on an unauthenticated
public server.
