# Optional editable six-room plan DXF

The ordinary six-room workspace keeps its current STEP, GLB, and native
Plan SVG. For a private loopback test of the additional derived plan, launch
the app with **--enable-six-room-plan-dxf** against your existing private
data directory. There is no need to enable Save just to export an existing
eligible revision.

Open the exact saved six-room revision and use **Derived plan (DXF)** in
Export. The file contains editable closed CAD contours on named wall and
divider layers at 1:1 in model-space millimetres. It is a section cut at
Z = +1,000 mm from the verified sealed STEP. It is not a construction sheet,
DWG, BIM model, or source that can be imported as an editable Archi project.

This test is read-only: it never commits, unlocks geometry, adds files to
History, or changes original outputs. Explicitly selecting an older archive
does not change the current project. The DXF route rejects an older or
unsealed six-room revision, another cut height, and unmatched material.
An unsupported native cut is refused rather than approximated.
