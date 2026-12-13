# Compare model geometry between revisions

Open **History**, expand **Compare geometry**, choose two committed revisions
of the same project, and click **Compare**. Archi measures material occupied
by only one revision at a time using exact CAD solids, separately by layer.
The browser shows added and removed volumes in cubic metres and lists only
layers that changed.

Choose **Download geometry report** after a successful comparison to save a
JSON record of the verified pair. It includes all measured layers, totals,
and CAD tolerances in cubic millimetres (`mm3`), including unchanged layers.
The filename names both revisions; choosing a different pair clears the
previous download until that pair is compared. It excludes the project ID,
brief, chat, model, and courtyard schedule. This is not a CAD or quantity
takeoff file, and downloading it does not save a project revision.

A 300 mm move of a 2100 mm-high door through a 200 mm wall can add and remove
exactly 0.126 m³ of wall material even though the total volume does not change.
The comparison detects this; it does not simply subtract total volumes.
If a Boolean result is invalid or cannot be reconciled, the tool refuses
rather than silently calling it unchanged.

The tool is read-only and independent of preview visibility. It compares the
immovable geometry stored at each revision, not annotation text, materials,
file bytes, or graphical style. A layer's reassignment is evaluated within
its named layer, so the sums are per-layer totals, not a union across all
layers. There is no colored 3D overlay in this first version.

```text
GET /api/projects/{id}/compare?from_revision=1&to_revision=2
```

Both revisions are explicit; the API reports native Boolean added/removed
volume in cubic millimetres with per-layer tolerances. No revision is created.

## Courtyard decision schedule

Courtyard comparisons of two committed revisions of the same project include
a read-only schedule alongside the native Boolean volume results. It reports
each named room's clear inner-wall plan area, the court and covered-walk plan
areas, and changes to named openings and their actual hosts. Freestanding
screen footprints are not deducted from room area. Opening station, width,
height, sill, and position through the host are measured from the saved model.
The response also identifies direct modeled links and opening marks per host.

The recorded lock columns describe the selected versions; only the latest
version governs the next edit. Source context distinguishes the original
measured authoring profile and its declared height annotations from figures
derived from the saved revision. Neither a schedule nor native differences
verify occupants, ventilation, code, accessibility, egress, or site survey.
The schedule itself is not exported or applied by this view.

## See where a plan cut changed

On a rectangular CAD project, choose two saved revisions in **History →
Compare geometry** and select **Show plan overlay**. The cut is at a local
Z height in millimetres; the view looks down with north up. The muted outline
is the selected **From** cut. Green shows material occupied only in the
**Compare with** cut; magenta shows material occupied only in **From**. **Focus changes**
zooms to changed contours without changing the cut or saved model.

The overlay cuts both native CAD models with the same plane and computes
two directional occupied-area differences. It is not a whole-model
projection, colour-coded layer list, or volume indication. A plane above a
moved doorway can show no changes even though the 3D comparison detects
them. Separate 3D totals still use the existing **Compare** action. A cut
on an existing CAD face, or outside either saved model, is rejected; choose
a slightly different height. Layer visibility does not change this result.
The initial overlay supports 2D horizontal cuts on rectangular projects,
not courtyard profiles, other axes, or 3D overlay.

The cut is read-only, uses only the explicitly selected pair, and does not
reopen either revision as the working model or alter export history.
