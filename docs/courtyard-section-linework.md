# Courtyard section cut linework

The local editor API offers revision-specific DXF cut linework for supported centered courtyard plans without windows or added assemblies.
With an existing saved project, request
`/api/projects/PROJECT_ID/drawings/C301-section-linework.dxf?revision=N` or the corresponding C302 route.
There is no browser download button for this API yet.

The plotted C301/C302 centre cut stations and underlying native solids also supply this export.
C301 CAD X follows model +Y; C302 CAD X follows +X. CAD Y is model Z, with finished floor at zero.
The DXF is 1:1 millimetre model-space closed cut contours, one layer per native component.
Open court and doorway gaps remain empty; cuts with inner loops are refused, not filled.
No paper layout, dimensions, labels, hatches, styles, hidden projection, structural guidance, or construction-ready drawing is provided.
Existing vector PDF sheets and the unrelated A302 orthogonal DXF are unchanged.
