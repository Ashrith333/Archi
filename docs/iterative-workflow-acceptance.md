# Iterative design acceptance

Judge Archi on a complete project workflow, not an isolated button or prompt.
Use a new synthetic benchmark, not a private design from another product.

## Benchmark sequence

1. **A written brief**: Ask for a one-storey courtyard house on an identified
   test plot, with enough sleeping places for a small group. Leave approach,
   surveyed levels, required setbacks and drainage unresolved. Archi should
   distinguish user requirements, assumptions and unresolved site data. Its
   first concept should make rooms and circulation explicit and check the
   footprint, courtyard, access and the stated occupancy.
2. **A plain-English revision**: Ask for a traditional treatment of the
   windows without supplying object IDs. Archi should resolve the relevant
   window set from the current saved project and propose an understandable
   change. It must preserve locked opening sizes, walls, footprint and
   circulation unless the user explicitly enables changes to them. Review
   visual differences before committing a new revision to the same project.
3. **A handoff from the current model**: Ask for dimensioned plan, elevation
   and sections from the saved design. Each view and export should identify
   its source revision, units and plot scale, and dimensions should be
   measured from the validated geometry. Distinguish design measurements
   from survey or construction data. Reopen each advertised file before
   claiming successful handoff.
4. **Revisit a decision**: Reopen an older saved version in read-only view,
   compare it to the current version, and restore it as a new revision.
   Reopen the app and resume the latest context without re-uploading a file.

## Design rules

- Summarize the active brief, assumptions and locks as structured project
  state. Persist decisions and validation results alongside immutable
  revision IDs. Do not rely on replaying a private raw conversation.
- Start from the committed revision, resolve user intent into exact,
  allowlisted operations, preview, validate, then commit only the approved
  operation. Ask a narrow clarification before a consequential ambiguous
  change. Reject failures without altering the saved model.
- Surface a short, factual activity record: reviewed inputs, assumptions,
  proposed scope, validation, saved revision and generated artifacts. A
  failed solve and its recovery are useful when they affect the outcome;
  internal deliberation and routine calls are not the interface.
- Keep the drawing central, a plain-language composer readily available, and
  only the relevant inspector open. Detailed activity, layer controls, exact
  settings and comparison stay on demand. Clearly distinguish an unsaved
  preview, latest revision, and read-only history.

Today the project, exact opening moves, visual proposal, immutable history,
enforced opt-in exterior protection, structured project assumptions, exact
geometry checks and bounded export formats form a tested foundation. The full concept, window-style changes, general intent
resolution, complete drawing set, broad DWG validation and this full
sequence have not passed and must not be described as released.
