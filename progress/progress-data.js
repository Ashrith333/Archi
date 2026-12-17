/* Edit this public-only snapshot when a milestone is independently verified. */
window.archiProgress = {
  main: "c543b1228875fe265de8b2f9f056c87bbab49c4d",
  auditedCommit: "81b5f6d6fbc27b02260dfedd1872dcbc148a1ef3",
  auditDate: "16 Dec 2026",
  checkIns: [
    {"at":"2026-12-17T00:04:10.698Z","title":"Direct elevation sheet navigation released","detail":"Verified saved revisions keep their own elevation sheets, and the selected drawing is visible on mobile. The full suite passed. No parity-score change."},
    {"at":"2026-12-16T23:44:10.925Z","title":"Elevation vectors verified; phone navigation being corrected","detail":"Saved revisions reopened with the correct elevation sheets. A phone check found the result offscreen after selection. Separately, real LiDAR files were identified, but download failed and no real metrics were produced."},
    {"at":"2026-12-16T23:30:39.883Z","title":"Exterior elevation and LiDAR validation started","detail":"Main still contains the verified doorway sections. Work is underway on a revision-backed elevation and a separate real scan benchmark. The multi-storey school remains on hold for independently verified dimensions."},
    {"at":"2026-12-16T22:48:57.611Z","title":"Named doorway sections released","detail":"Contents now opens an exact saved-revision cut through supported modeled interior openings. Full regression and both viewports verified. No parity-score change."},
    {"at":"2026-12-16T22:30:28.150Z","title":"Named doorway sections passed browser checks","detail":"Mouse and touch opened the requested native cut in the current and archived saved revision. Native regression running; no product release yet."},
    {"at":"2026-12-16T22:27:36.626Z","title":"Named model section work started","detail":"Main still contains the verified IFC doorway release. The school remains on hold for independent structural dimensions. Work moved to a model-backed section in Contents."},
    {"at":"2026-12-16T21:51:23.644Z","title":"IFC doorway evidence release verified","detail":"433 native tests and 61 JavaScript tests passed, plus actual IFC desktop and touch checks. This does not change the published parity score."},
    {"at":"2026-12-16T21:31:59.684Z","title":"Integrated check passed in the browser","detail":"Five actual IFC cases passed on both desktop and touch. The full native regression is running; nothing released."},
    {"at":"2026-12-16T21:29:29.407Z","title":"Doorway check integration started","detail":"Main unchanged. API and inspection panel work started in parallel. Multi-storey intake still needs independent structural dimensions."},
    {"at":"2026-12-16T20:31:57.361Z","title":"Doorway geometry prototype passed four cases","detail":"Native IFC solids confirmed a clear opening, a misplaced opening, and a physical obstruction. Unsupported geometry stayed unresolved. This was a prototype; product main is unchanged."},
    {"at":"2026-12-16T20:29:13.307Z","title":"02:00 IST check: doorway geometry review started","detail":"No new product release. Export warnings are verified live. Next, test whether a supported doorway can be independently checked in a reopened model, not just listed as unresolved."},
    {"at":"2026-12-16T19:49:35Z","title":"Export review warnings published","detail":"Desktop and touch passed. All 424 native and 59 JavaScript tests passed. The panel lists unverified details without changing downloads."},
    {"at":"2026-12-16T19:26:46.132Z","title":"01:00 IST check: architecture warnings in progress","detail":"No new product release. The real drawing still needs independent structural dimensions; work moved in parallel to making unsupported architectural checks visible before export."},
    {"at":"2026-12-16T18:34:05.519Z","title":"Structural controls matched; geometry still gated","detail":"12 column marks matched across each drawing panel. Desktop and touch read-only review passed. The plotted differences were measured, but no structural dimensions were approved and no real export was produced."},
    {"at":"2026-12-16T18:32:44.601Z","title":"Midnight check: structural grid review started","detail":"No new product release. The five-storey synthetic export was verified; the next task is to compare shared structural controls across the real drawing panels."},
    {"at":"2026-12-16T18:22:56Z","title":"Rhino export evidence review published","detail":"Passed 424 native tests and 59 JavaScript tests. The CLI verifies actual native presentation materials; architectural geometry checks remain open."},
    {at:"2026-12-16T18:02:39Z",title:"Architectural review: regression running",detail:"Targeted checks passed for reading materials from a native export. The broader regression was started; not shipped."},
    {at:"2026-12-16T18:00:30Z",title:"Multi-storey review: approval flow verified",detail:"Reviewed dimension selection passed desktop and touch in a private trial. Export is still disabled."},
    {at:"2026-12-16T17:58:00Z",title:"GitHub checkpoint checked",detail:"Searchable Contents remained the latest published code. No parity threshold changed."}
  ],
  lanes: [
    {priority:"P0",stage:"In validation",title:"Multi-storey drawing intake",now:"Dimension review is proven privately; editable export on real plans is not.",gate:"One real dimensioned plan and an unseen second example produce correctly scaled editable levels, stable geometry, and a reopened IFC export."},
    {priority:"P0",stage:"Partial release",title:"Architectural completeness",now:"The local CLI verifies native Rhino material bindings. Export now flags unresolved rail, balcony, and lift checks without claiming geometry verification.",gate:"Test missing and partial elements, show review warnings, and recheck native materials and layers from the reopened export."},
    {priority:"P1",stage:"Shipped in scope",title:"Contents and view coverage",now:"Search opens supported saved views and sheets. It does not create additional views.",gate:"Verify revision-linked floor plans, sections, elevations, and cutaways for a representative multi-storey model."},
    {priority:"P1",stage:"Pending benchmark",title:"Exterior LiDAR and scan-to-BIM",now:"Industrial scan-to-BIM is unverified. CADground’s roof is a textured mesh for inspection; a separate true LiDAR fixture is needed for labeling and reconstruction.",gate:"Use a real scan with independent measurements, show scan evidence for each claim, leave occlusion unresolved, and validate an editable result."},
    {priority:"P1",stage:"Pending integration",title:"Revit handoff",now:"Scoped IFC interchange is available. Native Revit family and template control is not shipped.",gate:"A Revit user opens a native model, changes a mapped family type, and sees the change in a plan and schedule."},
    {priority:"P2",stage:"Backlog",title:"Broader product coverage",now:"Other CAD formats, styled rendering, shared workspaces, and production administration are unshipped.",gate:"Use separate acceptance tests per format, render workflow, sharing role, and production control; no bundled credit."}
  ],
  // A group is a scoped match, partial, or missing under the original same-weight rubric.
  groups: [
    ["Revision reopening","match","Reopen a previous saved revision in the same project.","docs/project-history.md"],
    ["Layer visibility","match","Show, hide and isolate supported model layers.","README.md"],
    ["Solid STEP","match","Export supported models and saved revisions as solid STEP.","README.md"],
    ["GLB viewing export","match","Export GLB for 3D viewing, not editable CAD.","README.md"],
    ["Layered Rhino 3DM","match","Layered native geometry and named presentation materials in supported exports; not a finish specification.","README.md"],
    ["Chat edits","partial","Measured commands and some follow-ups work; general instructions remain out of scope.","docs/project-chat.md"],
    ["Brief to model","partial","Defined layouts work; arbitrary building types are not supported.","docs/written-brief.md"],
    ["Drawing and model import","partial","Scoped PDF, DXF, IFC and controlled PNG workflows; general inputs and real multi-storey reconstruction remain open.","docs/drawing-intake.md"],
    ["Parametric editing","partial","Supported wall, opening and interior edits; not general model editing.","docs/interior-partitions.md"],
    ["Plans, sections, elevations and 3D views","partial","Supported views and local bookmarks are searchable in Contents. Broader named views and arbitrary saved cameras remain open.","docs/model-views.md"],
    ["Sheets and drawing exports","partial","Scoped PDF/DXF export and sheet composition; no general sheet authoring.","archi/composed_sheet.py"],
    ["IFC and BIM","partial","Scoped typed IFC4 workflows and partition editing; broader interchange and native Revit remain open.","docs/ifc-handoff.md"],
    ["Project management","partial","Local project saving, naming and reopening; no shared workspace organization.","archi/project_library.py"],
    ["Layer and exterior protection","partial","Tested exterior and selected layer locks; not general locking, grouping or styling.","archi/layer_locks.py"],
    ["Image, sketch and redline interpretation","partial","Controlled image-to-model and read-only drawing review; no general sketch or photo parsing.","docs/drawing-intake.md"],
    ["Reusable firm skills and checklists","partial","Scoped checklist preview; broader reusable assets and team templates remain open.","archi/north_checklist.py"],
    ["Other CAD formats","missing","DWG, SketchUp, Grasshopper and STL coverage remain open.","README.md"],
    ["Styled rendering","missing","Named materials and basic presentation do not establish styled rendering.",null],
    ["Shared workspaces and roles","missing","Multi-user workspace, permissions and collaboration are not available.","README.md"],
    ["Production accounts, admin, billing and SSO","missing","Not validated or shipped as production functionality.","README.md"]
  ],
  releases: [
    {"sha":"c543b1228875fe265de8b2f9f056c87bbab49c4d","at":"2026-12-17T00:03:42Z","title":"Searchable exterior elevation sheets","detail":"Direct access from Contents to existing revision-bound sheets. Tested orientation, vector outlines and mobile placement. No new projection engine."},
    {"sha":"7793c4f57126af5982fdca9cad278e353ffe4705","at":"2026-12-16T22:48:22Z","title":"Named native doorway sections in Contents","detail":"One click opens an exact geometry cut of the active revision. Verified archive behavior and read-only state on desktop and touch; 433 native and 61 JavaScript tests passed."},
    {"sha":"042e8917a739dc748dba94d971d89e5a0338653d","at":"2026-12-16T21:50:57Z","title":"Read-only IFC doorway checks","detail":"Checks supported unfilled rectangular openings through their declared wall and identifies modeled obstructions. Does not verify access or egress; no parity-score change."},
    {"sha":"9eb2ebbfde54b7c941c194cb208f95b61f6fc7e9","at":"2026-12-16T19:49:35Z","title":"Unresolved checks beside Export","detail":"Review warnings cover stairs, balconies and lifts and distinguish presentation materials from native readback. No new geometry verification or parity score change."},
    {"sha":"af002772233255b1b64ee84d63d4bb817d83b9c4","at":"2026-12-16T18:22:56Z","title":"Rhino export evidence review","detail":"The local reviewer reopens the exact supplied Rhino export to verify named material bindings. Unresolved design checks stay visible; no parity-score change."},
    {sha:"a2447487c24438fe33798cc5f0ab7ac8159af365",at:"2026-12-16T12:45:42Z",title:"Searchable Contents beside Layers",detail:"Opens existing saved model views and sheets. Desktop and touch verified; 423 native and 59 JavaScript tests passed. No score change."},
    {sha:"81b5f6d6fbc27b02260dfedd1872dcbc148a1ef3",at:"2026-12-16T07:38:45Z",title:"Named Rhino presentation materials",detail:"Native readback validates layer-bound materials and transparency on supported exports. Existing Rhino group remains a scoped match."},
    {sha:"0a894f0aacdda8447ea008206581f5a79882ea79",at:"2026-12-16T05:46:11Z",title:"Guided drawing evidence review",detail:"Read-only checks for annotated plan geometry and conflicting dimensions; does not generate BIM from the annotated image."},
    {sha:"18d64bd1c2a981e2d282ffe4467e0536265e56f5",at:"2026-12-16T04:24:55Z",title:"Two editable doors from a calibrated image",detail:"Narrow clean-plan profile supports independently editable door openings and scoped IFC round-trip verification."}
  ]
};
