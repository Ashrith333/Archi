# Public V1 acceptance

The first build is a scoped prototype. Public V1 is a separate release gate.
Require independent end-to-end tests with verified inputs and outputs, not just
feature controls that are present in the UI.

1. **Drawing intake:** dimensioned vector and raster PDF, supported DXF and DWG;
   compare against independently labeled references, record unsupported input,
   grounding for source dimensions, and default conflict blocking.
2. **Editable modeling:** verify representative residential, office, façade,
   and industrial workflows, including units, constraints, stable IDs, local
   edits, and recoverable failed changes.
3. **Presentation and handoff:** check drawing scale and annotations; re-open
   each advertised CAD interchange format in the relevant native application.
   Keep experimental BIM export separate until round-trip semantics pass.
4. **Model selection:** benchmark AI planners on held-out examples and compare
   conflict misses, validated handoffs, runtime, retries, and cost. Numerical
   geometry validation remains deterministic.
5. **Release review:** use the same input/prompt across products where permitted;
   compare task success, correctness and time to verified handoff. Report
   pass/fail/not tested, and reserve final acceptance for the product owner.

The [iterative design benchmark](iterative-workflow-acceptance.md) is the
end-to-end acceptance flow for chat, revision continuity, and drawing handoff.

For a synthetic, owner-only deployment rehearsal, follow the
[private courtyard pilot runbook](private-courtyard-pilot.md).
Passing the local receipt is not a substitute for verifying the actual
authenticated host or completing public V1 acceptance.
