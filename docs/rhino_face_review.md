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
