# Separate local experiment: a sealed L shell and one movable partition

This is a separate localhost browser experiment, not a published UI or a new
mode in the existing Measured L launcher. The old listener and old v1 data are
untouched. Use only original synthetic inputs for testing. Do not expose this
loopback port externally.

Start explicitly with Python on a local Linux machine. Supply a new or empty
owner-only directory, or an existing marked v2 archive. A previous v2 R1/R2
project opens without a data migration; adding R3 writes only a new bundle.
Do not select a v1 or regular Archi store. The parent folder already needs to
exist, and the archive path cannot be a symlink.

    python archi/measured_l_v2_app.py --data /absolute/private/new-l-v2-store

Open the printed 127.0.0.1 address followed by /measured-l-v2/workspace.
The exact loopback Host is required. Fill the synthetic sample or enter the
measured contours by hand, or open **Pick contours from an original DXF** to
inspect a local ASCII DXF (up to 1 MiB) with declared supported units. Select
two eligible visible, closed orthogonal L contours, and enter wall height and
slab thickness in whole millimetres. Review proves a uniform wall inset;
manual snapping, unsupported geometry, and missing drawing units are not
accepted. Only geometry and provenance (units, selected entity IDs/layers and
a source digest) are archived, not the original file. Other than the three
explicit workspace resources, the local app offers JSON routes and pinned
downloads only. The underlying bounded API is at /measured-l-v2:

1. POST /review with the explicitly measured-L input. POST /create with exact
   measurements and the review ticket. Alternatively use POST /inspect-dxf
   and /review-dxf, then POST /create with the exact DXF selection and its
   ticket; a replaced source file, edited selection, or expired/cancelled
   ticket needs a new review. This uses the same seal and history.
   R1 captures native STEP and its supported plan DXF **once**, in a private
   create-only archive bundle. Byte pinning starts here. Older, previously
   downloaded v1 artifacts are not recovered or migrated. A same-ticket
   successful R1 retry returns the same project while the ticket remains valid.
2. POST /p/{id}/interior/propose with revision=1 and an exact partition:
   axis=x or y, start_mm, end_mm, centerline_mm, thickness_mm, height_mm.
   This supports one whole-mm freestanding concept solid, at FFL, strictly
   clear of shell/notch contact. Preview returns an exact native mesh and
   measured volume. Nothing writes until separately signed Save.
3. POST /p/{id}/interior/apply with the identical object plus the ticket. For
   Cancel, POST /p/{id}/interior/cancel instead. The ticket binds the current
   project, exact source ancestry (the sealed R1 bundle hash), recipe and nonce
   through an instance HMAC. Leases expire after 15 minutes; restart invalidates
   all unused review tickets but does not affect committed archives.
4. At R2, choose **Move the same partition** and enter the new centerline in
   whole millimetres on the normal axis (Y for a wall along X, or X for Y).
   The endpoints along the wall, thickness and height stay fixed. The typed
   propose payload is {"revision":2,"centerline_mm":5070}; apply or cancel
   requires that exact payload and a separate ticket bound to the sealed R2
   bytes and validated R1 ancestry. The partition must stay strictly clear of
   outer walls and notch. Native Boolean comparison must show only the same
   partition moved, with no exterior or slab change. R3 is the final supported
   change. When processes race, only one revision file can publish and stale
   or already applied requests fail without writes.
5. GET /p/{id}/history and /p/{id}/r/N/model (N=1, 2 or 3). Each saved
   revision exposes mesh and pinned STEP; plan-dxf is R1 only. Omit r/N to view
   the latest committed revision. Downloads are the original sealed bytes,
   not regenerated STEP. The separate U-patio experiment remains read-only.

Each revision is one bounded, canonical private bundle with typed record,
asset digests and embedded exact bytes. Before sealing each revision, Archi
reopens STEP from memory and verifies each expected native solid by occupied
volume, in addition to the separate independent acceptance readback. Publication stages and fsyncs a regular
temporary owner-only file and uses same-directory atomic no-replace link, then
fsyncs the directory. Each new revision references the hash of its complete
parent bundle; older ancestor files are never rewritten. The filesystem operations are anchored to a no-follow
directory descriptor and reject symlinks, foreign, unowned, non-private or oversized
entries. Back up the marked archive as a whole; no compatibility with a normal
Archi or legacy v1 store is claimed. Tests exercise graceful process restart
and cross-process Save contention, not power-loss/crash recovery or hostile same-
owner tampering. The browser offers bounded shell, partition and
centerline reviews with explicit pinned history.
No doors, room inference, arbitrary L editing, structural/access claims,
new installation or hosting is implied.


### Describe the one allowed move

When the current saved version is revision 2, expand **Or describe the
move**. Enter one exact request, for example **Move the partition 80 mm
along +Y** or **Move P01 to Y 5070 mm**. Use the normal model axis shown
in your project, not a compass heading. Relative moves need a signed axis
and a positive distance. Both forms accept mm, cm or m only when the
result is in whole millimetres. Enter a sentence or a numeric centerline,
not both. An incomplete or unsupported sentence submits no preview.

The browser translates the sentence to the same numeric preview as the
normal input. The app checks clearance against the exact locked shell.
Only a separate **Save partition** can create revision 3; Cancel and
viewing an earlier revision change nothing. The sentence is not sent to
the archive, and this control does not enable other edits or projects.

### Compare sealed revisions 2 and 3

After saving the one supported partition move, open **History → Compare
revisions 2 → 3**. The overview and close-up overlay only exact material
differences at a fixed **Z = 500 mm** above the model datum. Gray is the R2
cut, green is material newly occupied in R3, and magenta is material vacated
from R2. The cut is always ordered from the original R2 partition to its
saved R3 position, regardless of which revision you are viewing.

The comparison verifies both original sealed STEP files and computes a
real horizontal cut, not a projected floor plan or a change to the model.
It shows occupied cut areas in square metres and separately verified CAD
volume changes in cubic metres. This is not usable floor area, ventilation,
access, structure, or compliance. The archived STEP and existing DXF link
stay pinned; no new revision, output file, geometry change or restore is made.

### Compare two exact partition positions before choosing

With the latest saved revision 2 open, expand **Compare two positions**.
Enter an explicit sentence such as **Compare P01 at Y 5070 mm or Y 5150
mm**, using the perpendicular model axis for both whole-millimetre
centerlines. The example numbers are not a recommendation. Both options
must differ from the saved centerline and from one another.

Archi checks both against the same sealed revision 2 STEP and locked
shell. It shows signed displacement and the exact amount of partition
material added and removed relative to that revision. These are native
geometry measures, not ventilation or compliance estimates. Separate A
and B top plans share the exact same model-unit view and extents. The
dashed outline shows the saved P01; the solid outline shows that
option's verified footprint. These previews are neither drawing sheets
nor two saved alternatives. If either position is invalid, neither
becomes a choice.

**Preview A** or **Preview B** requests a fresh normal, single-move signed
preview. Only the existing **Save partition** creates revision 3. Editing
the sentence or navigating History clears unsaved comparisons. The
comparison does not create a revision or a save ticket. Earlier sealed
artifacts keep their original bytes.

### Review a single partial hosted STEP

The [hosted-partition review](measured-l-hosted-partial-review.md) is a
separate read-only workflow for one explicitly selected DXF wall pair. It
leaves the sealed revision history and browser edit controls unchanged.

For a labelled drawing refused by the geometry picker, see the [read-only annotation layer check](measured-l-dxf-annotation-check.md).
