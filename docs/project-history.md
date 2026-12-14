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
