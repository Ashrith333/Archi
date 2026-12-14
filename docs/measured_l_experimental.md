# Experimental: measured L-shaped shell

This is a separate opt-in local Archi workspace, not a new mode in your existing project's editor. The normal Archi command and normal project data are unchanged. This preview is not a claim of production coverage or Plamo parity.

From the repository root, with the same Python environment used by Archi. This launcher uses a POSIX filesystem; the release checks ran on Linux, and other platforms have not been independently verified:

```sh
python archi/measured_l_app.py --data "$HOME/Archi-Measured-L-Preview"
```

The parent folder must already exist. Use a new or empty folder you own. An existing standard Archi project folder is intentionally rejected. The command prints a loopback URL such as `http://127.0.0.1:53142`. Open it with `/measured-l-shell` appended. This listener serves only that experimental workspace, not the normal Archi API. Optional `--port 8766` keeps saved browser URLs convenient; default uses a free port. Do not publish, tunnel, or open a proxy to this localhost-only service.

Use **Fill synthetic sample** for a non-private test, or enter your own explicitly measured six-corner boundaries in XY millimetres. Confirm closure and supply the measured uniform wall thickness, wall height, and slab thickness. **Review** shows a rotatable native wireframe without saving. **Top plan** shows the exact measured outer and inner contours, overall width and depth, and wall thickness. Model +Y is up; this is not a compass bearing, scaled drawing sheet, or new export. **Cancel review** makes that review token unusable. **Create locked shell** saves revision 1 and opens its project URL. Bookmark its `/measured-l-shell/p/…` path. Re-run with the same owner folder to reopen; if the port changes, use the new printed URL with the same saved path. Unsaved reviews expire on process restart or after 15 minutes. Native STEP is available only from the saved revision and carries its project ID in the filename. Back up the marked data folder to retain saved records; this version has no project list.

Supported: two explicitly entered, nested six-corner L contours, exact constant wall thickness, closed wall-band and slab solids, one fixed-height floor, shape viewing, immutable save/reopen, revision-specific STEP. No rounding or guessing. Not supported: DXF file input to this command, general orthogonal/multi-floor models, room recognition, openings, edits or restores, chat, drawing sheets, IFC, DXF export, materials, history comparison, account sharing, or structural/code/survey claims. The visible intra-face lines come from tessellation and the view does not hide back edges. The downloaded STEP, not the wireframe, is the geometry handoff.
