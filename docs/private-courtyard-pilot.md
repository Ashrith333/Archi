# Private courtyard pilot runbook

**Not deployed.** This is a single-owner pilot for the independently drawn,
measured courtyard example. It is not general CAD intake, public V1, or
construction review. GitHub Pages can serve static files, not the Python CAD
process. Do not expose the local app or treat a static preview as acceptance.

## 1. Prove the checkout locally

Use the exact approved candidate, a clean tracked checkout, Python 3.12 on
Linux x86_64, and compatible versions from both requirements files. Record the
commit and the acceptance receipt; do not reuse a receipt from a different
source tree. The optional IFC dependency is required if you advertise IFC.
Record the installed package versions or image digest for reproducibility.

```sh
git rev-parse HEAD
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-ifc.txt
receipt_dir=$(mktemp -d)
env -u OPENAI_API_KEY STUDIO_ASTRA_VERIFY=0 .venv/bin/python \
  tests/run_courtyard_acceptance.py --profile full \
  --receipt "$receipt_dir/courtyard-full.json"
```

For a local rehearsal only, start the app in a new private store. Never bind
it to a public interface, put data into the checkout, or use a real plan in
the pilot.

```sh
umask 077
store=$(mktemp -d)
env -u OPENAI_API_KEY STUDIO_ASTRA_VERIFY=0 .venv/bin/python \
  archi/app.py --host 127.0.0.1 --port 8765 --data "$store"
```

Offline loopback evidence is not hosting evidence: authenticated HTTPS
success, anonymous download rejection, origin rejection, restart and backup
readback were exercised with synthetic data. The test gateway and its
short-lived certificate are not production configuration.

## 2. Go/no-go on an approved host

Proceed only on an approved, durable Linux machine with an approved private
HTTPS name, authenticated owner access, and a private backup destination. Run
the app as a non-root user, behind the host's authenticated reverse proxy, on
loopback. Only the proxy may be reachable off-machine. Validate the one
external Host and enforce exact external HTTPS Origin before forwarding a
mutation. Only then set the upstream Host to the loopback address required by
the app. Do not forward authorization or credential cookies to the app. Give
it a dedicated owner-only (0700) data root with persistent storage. Keep certificates,
credentials, API keys and backups out of the checkout and build artifacts.

Before sending the pilot link, record evidence for **all** of these checks
on the exact host and pinned commit. Any failure blocks the link.

- The browser trusts the HTTPS name/certificate. The backend port isn't
  reachable externally. There is no alternate host or unauthenticated route
  to the UI, project API, assets, drawings, or a known revision download.
- Signed-in same-origin review and save work. Wrong or missing Origin on
  mutation is rejected at the edge, even for authenticated sessions. Check
  that rejected requests leave the current revision unchanged. Native
  export responses are not shared-cacheable. Bound upload size and resource
  use, and confirm an interrupted request does not lose the last revision.
- Restart the service. Confirm that the same project opens with retained
  history, locks and current revision. Stop writes for a consistent backup,
  store it at the approved private destination, and restore into a separate
  empty owner-only location. Confirm unchanged archive hashes for stored
  STEP/PDF, and reopen exported STEP, 3DM and IFC if advertised. Keep the source
  store intact. A restart test is not a backup restore test.

Do not send the link until these tests pass. Record the access scope, tested
release, retrieval/recovery owner, and how to disable the pilot. If its
boundary fails, disable exposure and keep the data and logs private.

## 3. Owner acceptance

Generate the checked-in synthetic fixture as a standalone upload before
starting the session. This writes a new local file, not a project or export.

```sh
sample_dir=$(mktemp -d)
PYTHONPATH=tests .venv/bin/python -B - "$sample_dir/archi-pilot-courtyard.dxf" <<'PY'
from pathlib import Path
import sys
from test_courtyard_authoring_intake import DATA, authored

with Path(sys.argv[1]).open("xb") as sample:
    sample.write(authored(DATA[0]))
PY
```

In an authenticated phone-sized and desktop browser, open a project from the
synthetic measured DXF. Review Plan and 3D. With the exterior locked, try to
move the entrance: it must refuse. Then ask:
`Add a passage between the north and east rooms, station 11.23 m, width 91 cm, height 2185 mm`.
Inspect the opening before saving, cancel once, and confirm no revision was
written. Review again and save; there must be exactly one new revision, and
the old one must remain selectable. Export and open its sheet and native CAD.
Report any step that fails or cannot be verified; this does not claim broader
product parity. Do not accept real client files or additional users in this
single-owner pilot.
