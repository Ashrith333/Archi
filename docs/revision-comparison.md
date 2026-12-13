# Compare model geometry between revisions

Open **History**, expand **Compare geometry**, choose two committed revisions
of the same project, and click **Compare**. Archi measures material occupied
by only one revision at a time using exact CAD solids, separately by layer.
The browser shows added and removed volumes in cubic metres and lists only
layers that changed.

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
Nothing is written, exported or applied by this view.
