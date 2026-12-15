# Saved projects and history

## V17 midpoint preview: use a separate store

**Do not upgrade in place or downgrade a working store.** For the supported
two-divider project, stop all writers, keep a separate untouched, verified
pre-upgrade backup (including all revisions and assets), and start V17 with
`--data` pointing at a new, private working copy. Check the same project ID,
R6 layout, lock, history and downloads before proceeding. In V17, try
“Center D65”, review the change and confirm to save R7 on the same project.
Keep using the V17 reader for this copy, even after later edits.

V16 does not understand the midpoint operation. When R7 is current it can
reject the project and earlier pinned revisions; after a context-only R8 it
may appear to open but omit R7. Neither case is supported, even for reading.
There is no automatic downgrade protection or migration. If recovery is
needed, stop the service, preserve the V17 copy, and reopen a separate copy
of the verified pre-upgrade backup with its original version. That backup
does not include later work. Never edit the current pointer or splice stores.

## Offline working copy for the locked two-divider project

Use a fresh sibling data folder before an edit or upgrade. This local tool is
for a trusted Archi store you own, not for importing downloads. It copies
**one** project with its existing ID and every committed revision. It is
not an independent backup against disk loss. Keep the original and its
compatible reader separately.

1. Stop every server and writer for this store. Use a private, local POSIX
   filesystem with directory locks, a trusted owner-controlled parent, and
   absolute physical paths (no symlinks). Activate the compatible Archi
   environment in this checkout. Use the saved project's 32-character ID.
2. Preview the copy. The destination must **not exist**, even as an empty
   directory. Pick a descriptive version name.

~~~sh
DATA="$(pwd -P)/local-projects"
NEW="$(pwd -P)/villa-before-centering-r6"
ID='replace-with-the-real-project-id'
python -B archi/working_copy.py --data "$DATA" --project "$ID" --new-data "$NEW"
~~~

3. Verify the project ID and revision in the dry-run JSON. Copy the exact
   value of `confirm` into the next command. It binds those paths and
   all the saved bytes. Changed files require a fresh review.

~~~sh
python -B archi/working_copy.py --data "$DATA" --project "$ID" --new-data "$NEW" --confirm 'paste-confirm-here'
~~~

4. Only after `"status": "verified"`, start the compatible reader on the
   **new** folder. Check the project name, latest revision, earlier plans
   and exports before editing. The hidden store-level file
   `.archi-working-copy-v2.json` records the **staged** fingerprint before
   the project is made visible. Its SHA-256 must match `receipt_sha256` in
   the successful command output. The receipt alone does not prove final
   installation and does not track later edits.

   A failure or interruption can leave an unused folder or even a visible
   project if final readback failed. Do not launch, merge or reuse that
   destination. The app does not enforce this check. Keep the source,
   choose a fresh path and repeat the preview. With all services stopped,
   inspect the abandoned directory separately and remove it manually only
   after ruling out any unique work. No crash recovery or protection from
   uncooperative writers is provided.

~~~sh
python archi/app.py --host 127.0.0.1 --port 8765 --data "$NEW"
~~~

Supported sequence: locked Envelope V4 import at R1, up to three ordinary
doorway moves at R2–R4, then optionally the R5 spanning shift, R6 pair and R7
midpoint. This reader also accepts R8–R15 only for the verified
[reviewed doorway sequence](v4-follow-ups.md), including Brief changes.
A direct tool move, rules change, restore or other unsupported step anywhere
in that tail disqualifies the copy, even if the latest edit is a Brief.
R15 can be copied but has no reviewed doorway moves left. Do not use the
older R1–R7 copy tool or reader for the new tail. No experimental
or composite stores, incomplete history, additional project files, links or
unrecognized formats. Size limit: 128 MiB total, per revision 32 MiB STEP,
8 MiB GLB, 4 MiB mesh, 256 KiB manifest. Other projects and root-level files
are not copied. No source DXF, session credentials or live approvals transfer.

The command replays manifests, validates the optional display-name record,
checks STEP container delimiters and the seven named mesh layers against
their GLB, and compares SHA-256 inventories for the current pointer, name
and all revision JSON, unfiltered STEP, mesh and GLB files. This verifies
copy fidelity, not STEP geometry, historic consent or the authenticity of
the original store. Sheets and PDFs for this profile, filtered exports,
DXF, Rhino and IFC are derived on request when supported. Different reader
versions, fonts or dependencies can change those results. Do not downgrade
a store or assume an older reader can safely inspect it.

## Opening a saved project

Use **Projects** to reopen a project saved in the current Archi data folder,
including after refreshing the browser. The list shows generated project
labels and revision numbers, not source documents or original written briefs.
There is no cloud sync, multi-user library, or public project access in the
local prototype.

Open **History** in a project to inspect a committed revision. While an old
revision is open, ordinary editing is disabled. Geometry, section and
measurement tools, and downloads read the opened revision. Choose **Back to
latest** to return without making changes. **Restore revision** is a distinct
write operation: it makes a new revision, leaving the original history intact.

Local HTTP reads:

```text
GET /api/projects
GET /api/projects/{id}/history
GET /api/projects/{id}?revision=N
```

Requests without a revision open the current committed model. List and history
use compact, normalized metadata from app-owned project directories. Incomplete
or unsafe records are not opened as projects. The local-only access boundary
still applies; a public backend needs per-user access control and storage
isolation before deployment.

The browser regression reopened a model after refresh, inspected its older
revision with edit controls disabled, and downloaded a STEP that matched the
original geometry. Returning to latest produced no additional revision.
Independent storage tests verify that linked, altered, or uncommitted entries
do not become visible as legitimate project history.

### Download the same drawing from two saved revisions

In a supported rectangular project, open **History → Compare saved revisions**.
Choose two different saved revisions and choose one drawing: A101 plan,
A301 north–south section, A302 east–west section, or A401 approach elevation.
**Download revision sheets · PDF** keeps the chosen order, with a bookmark
for each page. The file contains the two original vector landscape A3
sheets at their saved 1:50 scale. It does not overlay, rescale, or annotate
the drawings. Print actual size on A3, not Fit to page. For A401, both
revisions must show the same approach façade; otherwise choose a section
or plan. The two revisions may both be archived. The download does not
change project geometry or history and does not include courtyard projects.
