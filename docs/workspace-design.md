# Workspace interaction design

Use a familiar CAD studio layout with original Archi styling. Design reference:
[Plamo's public editing documentation](https://illoca.com/docs/plamo/edit-your-model)
and [illustrated layer panel](https://static.illoca.com/docs/shots/en/layers-panel.731a5f4e0778.webp).
The relevant observed patterns are the right-side grouped layer list, compact
rows with swatches and visibility controls, and a central interactive model.
The brand, palette, icons, labels, spacing, sources, and component implementation
are Archi's; no artwork or stylesheets from the reference are bundled.

| Region | Interaction |
|---|---|
| Top bar | Project identity, current revision, export. Keep revision visible while browsing. |
| Left panel | Upload, preview a single exact edit, apply, and restore. A proposal is never a commit. |
| Center | Rotatable model, clear empty state, zoom/fit and orientation if supported. Display failure does not block export. |
| Right panel | Group named parts by role. Visibility changes the preview, not the authored model. Isolation is reversible. |
| Export panel | Choose full model or visible parts, and explain each format. Never silently omit or add geometry. |

Use consistent accessibility labels, visible focus, semantic headings and
keyboard controls. A compact layout must keep upload, viewport, layers, and
export reachable without horizontal scrolling.

Export distinctions matter more than making the dialog look identical:
STEP is precise solid geometry; GLB is a visual mesh; 3DM, when supported,
carries named Rhino layers and solids but not a Grasshopper feature history.
The full coordinated PDF drawing set is independent of the viewer and is
not silently cropped to the visible model. Do not advertise unimplemented
formats as downloadable.

## Verified first handoff

Chromium exercised layer visibility and isolation, drawing upload, edit/restore,
and real downloads. Reopening those exports independently confirmed that a
slab-only selection contains only the expected slab as STEP and Rhino 3DM, and
only a single slab mesh node in GLB. The full/scoped Rhino v8 round-trip tests
check millimetres, native named layers, valid closed outward solids, and opening
vertices at the requested revision. These checks do not mean the app was tested
inside Rhino Desktop or that Grasshopper history survives.

## Testing deployment

[GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/creating-a-github-pages-site)
will host the static browser UI, not the Python geometry and AI API. The testing
release needs a separately hosted, authenticated API over HTTPS. Keep runtime
credentials there, restrict allowed origins, use bounded isolated CAD jobs and
explicit project access, and build browser assets for the repository base path.
Do not point a public Pages build at the local prototype or ship an API key
in a public asset. Validate the actual hosted upload, edit, and download path
before inviting users.

## Simplified workspace interaction

Before a model exists, the workspace offers only **Upload a drawing** and
**Describe a model**. The model viewer and object tools appear only after a
model builds. In a project, the header opens Layers, History, or Export as
needed; Layer and Export views share one inspector. Use **New model** to show
the source options without discarding the current geometry. The model editor
shows the instruction first and reveals the exact edit fields on request or
when there is a reviewed change ready to apply. Section and Measure do not
stack their controls.
