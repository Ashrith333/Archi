# Local Rhino face review

This read-only diagnostic answers a narrow question: where do the faces you chose intersect a section line? It does not choose a landing, find all support, or certify access or safety. Run it from the repository after installing the project's requirements.

1. Export a **Rhino 7** (.3dm) file in **millimetres**. Find the Rhino object GUID you wish to inspect (the [Rhino `_What` command](https://docs.mcneel.com/rhino/mac/help/en-us/commands/what.htm) shows the Object ID). Record the SHA-256 of the exact local file. On macOS you can run `shasum -a 256 review.3dm`.
2. List face candidates for that object.

   ```sh
   python tools/review_rhino_faces.py inventory review.3dm --sha256 <digest> --object <object-guid>
   ```

   Repeat `--object` to list up to 16 named objects. A candidate is not a selected or classified face. Compare the candidate's boundary and elevation range with the source model. Unsupported faces have a reason and no selector.
3. Copy the exact `selector` for each reviewed face. Specify a line at constant `y`, a start and end in `x`, and a reference elevation `level`, all integer millimetres in model coordinates.

   ```sh
   python tools/review_rhino_faces.py section review.3dm --sha256 <digest> --face <guid:face-index> --y 55 --start -50 --end 60 --level 3000
   ```

   Repeat `--face` for up to 32 faces. The report shows the highest of the **selected** surfaces at each interval. Fraction strings (e.g. `165/4`) preserve exact values after corner rounding. Elevation values at interval endpoints are one-sided limits. A jump is the difference between adjacent limits where both exist. **Missing** means no selected face crossed that interval, not that the model lacks a floor there.

Supported: valid closed BReps with individually reviewed, untrimmed, planar faces and four straight edges whose XY projection is strictly convex. Corners must be within 0.0000001 mm of integer coordinates. Limits are 16 MB per file, 256 faces per object, and ±100,000 mm coordinates. The tool refuses trimmed faces (including holes), curved/vertical faces and unsupported geometry. It does not handle arbitrary Rhino geometry, full route width, physical continuity, structure, accessibility or code compliance. A changed .3dm digest invalidates the picks; rerun the inventory rather than assuming a face index stayed the same.

## Review a model on a large survey grid

For large source coordinates, supply the **same explicit** `--origin X Y Z` to both commands. These are integer millimetres in the source model, for example `--origin 480000000 1430000000 20000`. The source file is not copied, moved, or rewritten; both commands still require its original digest. Without this option the origin is `0 0 0`.

With an origin, enter `--y`, `--start`, `--end`, and `--level` in the **local review frame**. The JSON `frame.source_origin_mm` records the exact translation. Add that value to local positions to map back to the source: for example, local `y=25` maps to source `y=1430000025` for the origin above. Elevation differences and level jumps are translation-invariant. A face selector identifies an object face in the exact source; the origin is a separate input and is not encoded in the selector.

Each local coordinate is still limited to ±100,000 mm, and each origin component to ±10,000,000,000 mm. The origin only translates stored coordinates; it cannot increase Rhino file precision, make fractional corners integer, relax the existing tolerance, or bypass the 16 MB archive limit. It makes no assumption about units conversion, CRS, orientation, or a real-world surveyed position.

Each entry in `selected_faces` reports `trace_status` and `section_trace`. A contributor has `selected_trace_observed` with exact clipped X endpoints and endpoint delta-Z values relative to the requested level. A selected face with no positive-length intersection reports `no_positive_length_intersection` and a null trace. The interval-level `observation` is either `selected_trace_observed` or `unresolved_no_selected_trace`. A lower selected trace may appear in its face record yet not in the interval's topmost evidence IDs. Unresolved coverage does not establish a physical gap or an absent guard.
