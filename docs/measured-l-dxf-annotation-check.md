# Diagnose a refused labelled DXF

Open the experimental local Measured L v2 workspace and select the original
ASCII DXF. Open **Diagnose a refused labelled drawing**, enter the exact visible
annotation layer name, and select **Check annotation layer**.

This explains one narrow refusal: the reviewer-declared layer contains bounded,
plain ASCII model-space TEXT records only, and the other entries passed the
existing supported linework parser. The original file fingerprint, explicit
source unit, record count and deterministic inventory fingerprint are reported.
The record inventory returned by the API uses original entity numbers, handles
and hashes; it does not expose note text.

The check still refuses mixed annotation/geometry layers, hidden or frozen
layers, missing units, unselected text, dimension entities, blocks, MTEXT and
linked or unsupported content. A pass is not a contour review and does not
establish that the drawing is a valid L shell. The original annotated source
remains unsupported for modeling. Review and intentionally export a separate
geometry-only DXF in your CAD editor; that separate source requires its own
fingerprint and new review. Nothing is modified, downloaded or saved by this
check.

Local API: POST `{"dxf_base64":"<original bytes>","annotation_layer":"EXACT_NAME"}`
to `/measured-l-v2/check-dxf-annotation-layer` under the exact loopback origin.
