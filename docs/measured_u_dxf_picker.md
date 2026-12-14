# Measured U patio: explicit local DXF contour selection

Use **Pick U contours from an ASCII DXF** in the existing measured-v2 U
workspace. Inspect is read-only. Select the exact outer and inner entities
separately and enter whole-millimetre wall height and slab thickness. Review
shows the measured uniform offset, exact converted vertices and original
units; no guessed thickness or guessed units. Only explicit Create seals
revision 1, preserving the same R1 STEP and two-contour plan export contract.

Bounded R2010/R2013/R2018 visible XY linework in model space only; declared
millimetres, centimetres, metres, inches or feet. Only closed eight-edge,
axis-aligned single-notch U polylines at exact whole millimetres can be
selected. Off/frozen used layers, custom blocks/references, paper space
and unsupported mixed content refuse. Duplicate, open, crossing or
fractional candidates are ineligible, and the selected inner must be the
exact positive uniform wall inset. No automatic picking or inference.

This does not save the input file or unrelated linework. It saves only the
reviewed choices and provenance (source SHA-256, version, units and chosen
entity positions/layers); native files are newly generated from the selected
geometry in local model millimetres. R2 partition rules are unchanged.
