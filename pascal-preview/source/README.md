# Archi + Pascal sample preview

Read-only, synthetic example. The page uses Pascal Viewer 1.1.6 to draw a GLB made directly from the original verified IFC geometry. The cutaway hides the upper walls in the viewer; no architecture, export, or saved state is changed. Never substitute a stock Pascal IFC re-export for the original Archi model.

To rebuild in a separate checkout with Node 24 and npm, copy these source files into an empty directory. Create a public directory and copy the sample.ifc, sample.glb, and PASCAL-LICENSE.txt from the preview into it. Run npm ci --ignore-scripts, then npx vite build --base=./. Serve dist over HTTP. Do not serve node_modules.

Pascal Viewer is MIT-licensed; see the notices at the preview root. The sample is synthetic; do not add private drawings, analytics or upload controls to this release.
