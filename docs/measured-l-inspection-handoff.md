# Inspect DXF: possible L outlines

This is a manual check between two independent local workspaces. The separate
[Measured L v2 experiment](measured-l-v2-experimental.md) is for **synthetic
test drawings only**. It is not a project import into the main workspace.

1. In the main upload form select a supported test DXF and choose **Inspect DXF**.
   The preview may show **Two possible L outlines** for exactly two closed,
   axis-aligned six-corner traces with matching apparent insets. Extra entities,
   off/frozen layers and other shapes deliberately suppress this narrow hint.
   Preview floats can lose precision. Neither the hint nor matching hashes
   confirms exact geometry, eligibility, units, source visibility or suitability.
2. To continue, use the separate local archive described above. Re-select the
   original synthetic file under **Pick contours from an original DXF**, then
   **Inspect drawing**. Compare all eight SHA-256 groups. Stop if unavailable
   or different. A match checks bytes only, not permissions or project identity.
3. Choose both contours explicitly, supply measured wall height and slab
   thickness, and review before saving a new fixed-exterior shell. Only the
   archive checks the original precise coordinates and validates the native
   model. No shell, inferred openings, selections, existing edits, rules,
   revision history, review tickets or credentials transfer between tools.

There is no shared origin, session or project authority. This feature adds no
port, automatic launch, server discovery, cross-origin message, file forwarding
or persistent browser storage. Ordinary same-origin drawing inspection still
sends the selected file to the workspace where you explicitly inspect it.
The main preview computes its own SHA-256 locally. The archive displays the
digest from its existing independent inspection response.
