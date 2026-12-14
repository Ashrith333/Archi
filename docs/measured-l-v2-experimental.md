# Separate local experiment: a sealed L shell and one interior revision

This is a separate localhost browser experiment, not a published UI or a new
mode in the existing Measured L launcher. The old listener and old v1 data are
untouched. Use only original synthetic inputs for testing. Do not expose this
loopback port externally.

Start explicitly with Python on a local Linux machine. Supply a new or empty,
owner-only directory with no symlink at its final component, not a v1 or normal
Archi data directory. The parent folder already needs to exist.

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
   all unused review tickets but does not affect committed archives. A saved
   R2 makes all later edits stale. Concurrent valid signed edits can result in
   only one new revision; the loser receives 409 without changing either archive.
4. GET /p/{id}/history, /p/{id}/r/1/model or /p/{id}/r/2/model. Both revisions
   expose explicit mesh and STEP; plan-dxf is R1 only, because no R2 plan output
   has been proven. Omit r/N to inspect the latest committed revision. Bytes
   come from the verified asset digest and not regenerated STEP on each request.

Each revision is one bounded, canonical private bundle with typed record,
asset digests and embedded exact bytes. Before sealing either revision, Archi
reopens STEP from memory and verifies each expected native solid by occupied
volume, in addition to the separate independent acceptance readback. Publication stages and fsyncs a regular
temporary owner-only file and uses same-directory atomic no-replace link, then
fsyncs the directory. R2 references the hash of the complete original bundle;
nothing rewrites R1. The filesystem operations are anchored to a no-follow
directory descriptor and reject symlinks, foreign, unowned, non-private or oversized
entries. Back up the marked archive as a whole; no compatibility with a normal
Archi or legacy v1 store is claimed. Tests exercise graceful process restart
and cross-process Save contention, not power-loss/crash recovery or hostile same-
owner tampering. The browser offers two manually bounded steps and explicit pinned history.
No doors, room inference, arbitrary L editing, structural/access claims,
new installation or hosting is implied.
