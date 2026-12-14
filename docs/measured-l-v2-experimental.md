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
measured contours by hand. No upload is available. Other than the three
explicit workspace resources, the local app offers JSON routes and pinned
downloads only. The underlying bounded API is at /measured-l-v2:

1. POST /review with the explicitly measured-L input. POST /create with exact
   measurements and the review ticket.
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
