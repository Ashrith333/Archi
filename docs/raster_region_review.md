# Review a selected pixel region in a PNG

In **Build from a calibrated PNG**, select either of the supported layouts and open
**Use a selected pixel region**. Choose **Preview original to select corners**
to load a local, unmeasured preview before inspection. Click or tap opposite
corners around the entire plan (in either order), then check the populated
numeric fields. For exact edges or keyboard-only use, enter or edit the four
integer bounds directly from the original image's top-left: left, top, right (exclusive), and bottom (exclusive). Include
the complete wall frame and keep at least two white pixels around it on every
side. Clear a partial selection before inspecting the whole image. All four fields blank uses the whole image as before.

This works only when the selected region itself is exact black wall pixels on a
white background and matches the selected supported layout: a rectangular
shell and one partition with a doorway gap, or the same shell with two
nonmeeting parallel or perpendicular partitions and a doorway gap in each. The original must still be a bounded,
simple PNG, at most 1 MiB, with the same format and pixel limits as full-image
intake. Notes, titles, and dimensions outside the rectangle are ignored;
labels, gray pixels, open or clipped wall frames and ambiguous geometry inside it
are not cleaned up. Nothing estimates dimensions from the notes.

Inspect the **purple region on the original image** and the translated blue,
orange, and green overlay. Then supply two independently known physical outer
dimensions and the three vertical dimensions in whole millimetres, confirm the
doorway (both D01 and D02 for the two-partition option), and review before
creating. A region edit sends you back to inspect and review. On the preview
canvas and its accessible labels the gaps use original-image coordinates; the
saved calibrated evidence and dual confirmation use selected-region coordinates.

The saved source record retains the exact original PNG's SHA-256, its
width/height, the four source-image coordinates, and the SHA-256 of the
unmodified crop's decoded row-major bytes (one value per pixel, 0 or 255).
Geometry evidence uses local region coordinates, so add left/top to recover
source-image pixel positions. Review and save both recheck the original image,
pixel region, structure, explicit gap confirmation, and scale. An already
reviewed token cannot approve a new rectangle, even if its geometry is equal, or
a source that changed only outside the region. The original file is not modified.
No OCR, automatic cropping, or general architectural interpretation is included.
