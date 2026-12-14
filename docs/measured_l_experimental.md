# Experimental: measured L-shaped shell

This is a separate opt-in local Archi workspace, not a new mode in your existing project's editor. The normal Archi command and normal project data are unchanged. This preview is not a claim of production coverage or Plamo parity.

From the repository root, with the same Python environment used by Archi. This launcher uses a POSIX filesystem; the release checks ran on Linux, and other platforms have not been independently verified:

```sh
python archi/measured_l_app.py --data "$HOME/Archi-Measured-L-Preview"
```

The parent folder must already exist. Use a new or empty folder you own. An existing standard Archi project folder is intentionally rejected. The command prints a loopback URL such as `http://127.0.0.1:53142`. Open it with `/measured-l-shell` appended. This listener serves only that experimental workspace, not the normal Archi API. Optional `--port 8766` keeps saved browser URLs convenient; default uses a free port. Do not publish, tunnel, or open a proxy to this localhost-only service.

Use **Fill synthetic sample** for a non-private test, or enter your own explicitly measured six-corner boundaries in XY millimetres. Confirm closure and supply the measured uniform wall thickness, wall height, and slab thickness. **Review** shows a rotatable native wireframe without saving. **Top plan** shows the exact measured outer and inner contours, overall width and depth, and wall thickness. Model +Y is up; this is not a compass bearing, scaled drawing sheet, or file download. **Cancel review** makes that review token unusable. **Create locked shell** saves revision 1 and opens its project URL. Bookmark its `/measured-l-shell/p/…` path. Re-run with the same owner folder to reopen; if the port changes, use the new printed URL with the same saved path. Unsaved reviews expire on process restart or after 15 minutes. Native STEP is available only from the saved revision and carries its project ID in the filename. Back up the marked data folder to retain saved records; this version has no project list.

**Or pick two contours from a supported DXF.** Open the DXF picker and use **Inspect drawing** (nothing is saved). Select the measured outer and inner outlines yourself and enter whole-mm wall height and slab thickness. Only visible, closed native six-vertex axis-aligned L polylines at exact whole millimetres qualify after explicit unit conversion. Unsupported drawing records, used hidden layers, custom blocks, external references and paper-space content are refused. Review displays the exact vertices and measured uniform wall offset. Confirmation is bound to the file bytes and both selections; only selected measurements and the source fingerprint/indices/units are saved, not the DXF.

Supported: two explicitly entered or explicitly selected, nested six-corner L contours, exact constant wall thickness, closed wall-band and slab solids, one fixed-height floor, shape viewing, immutable save/reopen, revision-specific STEP and 1:1 model-space plan DXF. No rounding or guessing. Not supported: general DXF-to-model conversion, general orthogonal/multi-floor models, room recognition, openings, edits or restores, chat, drawing sheets, IFC, other DXF views, materials, history comparison, account sharing, or structural/code/survey claims. The visible intra-face lines come from tessellation and the view does not hide back edges. The downloaded STEP is the solid handoff. Use the plan DXF for 2D contour linework.


## Editable DXF plan contours

From a saved, locked revision 1 use **Download revision 1 plan DXF**. The file
contains exactly two closed model-space LWPOLYLINE entities: `ARCHI_L_OUTER`
and `ARCHI_L_INNER`. Geometry is 1:1 in millimetres (`$INSUNITS=4`,
`$MEASUREMENT=1`), lies in XY at Z=0, and uses the same local origin as STEP
(minimum X/Y of the measured outer boundary). The source drawing coordinates
are not site georeferencing. This is a newly authored CAD linework handoff,
not the original DXF, dimensioned drawing or sheet. It carries no dimensions,
construction information, architecture metadata beyond layer intent, or
display/reference entities from the source. The two contours may be edited in a
DXF-capable CAD editor, but imported edits do not modify this locked project.
