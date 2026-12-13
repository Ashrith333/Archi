# Engineering baseline

## Verification for the initial commit

Independent checks used the same original vector and raster fixtures as a
comparison product, without using its code. The archived reference files are
not dependencies or repository contents.

- 16 black-box workflow checks passed: exact STEP geometry versus dimensional
  ground truth and reference exports, 300 mm scoped door shift, unchanged
  neighboring parts, stale and invalid edit rejection, revision restore,
  PDF/GLB validation, and explicit raster conflict resolution.
- 12 digital sheet checks passed: two vector A3 pages and measured 1:50
  dimensions. No physical printer calibration was performed.
- 10 Chromium UI checks passed, including the plain-English edit preview before
  commit, keyboard rotation, downloads, restore, and scanned drawing conflict.
- An additional original workshop fixture exercises the HTTP workflow in
  `python -m unittest discover -s tests -v`.

These are narrow synthetic cases. Open tooling, general drawing conventions,
live AI planning, native CAD/BIM handoff, and production operations are not
covered by these results.

## Candidate open-source components

| Gap | Candidate | First acceptance test |
|---|---|---|
| Exact geometry | [CadQuery / OCCT](https://github.com/CadQuery/cadquery), already in use | Reopen valid B-reps independently and prove unchanged occupied geometry after a scoped edit. |
| DXF | [ezdxf](https://github.com/mozman/ezdxf) | Preserve units, layer IDs, blocks, and the agreed set of entities on import/export. Treat DWG as a separate adapter. |
| IFC | [IfcOpenShell](https://github.com/IfcOpenShell/IfcOpenShell), using [buildingSMART fixtures](https://github.com/buildingSMART/Sample-Test-Files) | Round-trip storeys, wall/opening relationships, and units independently. IFC is not a promise of native RVT authoring. |
| Web 3D | [Three.js](https://github.com/mrdoob/three.js) | Verify picking, stable object IDs, and a fallback on browsers without WebGL. Never make mesh geometry or sheet export depend on the viewer. |
| PDF and OCR | Evaluate [pdfplumber](https://github.com/jsvine/pdfplumber) for text/paths, [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) for rendering, and [Tesseract](https://github.com/tesseract-ocr/tesseract) for OCR | Preserve text and coordinate fidelity on vector drawings and fail closed on unreadable scans. Review all dependency terms before distribution. Prototype PyMuPDF is offered on AGPL and commercial terms. |

Start with DXF after the supported PDF envelope is clear. Add IFC semantics
separately from viewer upgrades. Introduce an adapter only when tests verify
its real downstream behavior; a file extension alone does not count.

## Model selection

[GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra)
is the first candidate for drawing extraction and validated edit proposals.
The current opt-in hook is an experimental extraction cross-check only.
Do not count it as live-tested or replace the deterministic CAD engine with
model-generated geometry. Compare candidates on the same held-out plans:
dimension/source accuracy, missed conflicts, scope errors, exact CAD validity,
elapsed time, and cost per verified handoff. The
[AEC Geometric Bench](https://github.com/KamaiEnterprises/aec-geometric-bench)
is a reference for scorer design, not a substitute for independent Archi tests
or permission to redistribute its data.

[McNeel's RhinoAI](https://github.com/mcneel/RhinoAI) is a useful public
reference for the tool boundary between a model and CAD, but it is a Rhino
plugin, not Plamo's code or a standalone CAD service. [rhino3dm](https://github.com/mcneel/rhino3dm)
can help with 3DM file interchange. It does not preserve or recreate a
Grasshopper feature graph by itself.
