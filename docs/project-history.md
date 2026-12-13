# Saved projects and history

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
