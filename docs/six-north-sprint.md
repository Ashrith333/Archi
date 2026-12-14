# Local review contract: consent at creation, then at most one North move

Base: 4241bdb. This is a separate disabled-by-default private backend candidate.
Run archi/app.py with --enable-six-room-north-move. The original
--enable-measured-composite-save flag enables only the terminal workflow.
Neither flag migrates old saves. Disabling the new flag preserves read access
to both new revision kinds and prevents new approvals.

Use POST /api/projects/{id}/ with one of these subpaths:
* six-room-opt-in/prepare: existing locked four-room measured North + West
  draft object. Show the measured rooms and access receipt; explicitly offer
  "Save six rooms with one future North divider edit" separately from the
  original view-only Save. Do not default to this path.
* six-room-opt-in/apply: {draft, approval, approve_six_room_with_one_north_edit:true}.
* six-room-north/prepare: {"base_revision":3,"divider":"room_divider_north_split","delta_x_mm":100}.
  Use the real current revision, signed whole mm (+ east, − west). Present
  receipt.before_mm, after_mm, delta_x_mm, unchanged_native_bodies, door_access,
  and measured room areas. This does not write files.
* six-room-north/apply: {draft, approval, approve_exact_north_move:true}.
  One explicit confirmation for this reviewed movement. The successor is
  terminal. Do not automatically retry an uncertain outcome. Reopen first.
* Each family provides /cancel with {"approval":"..."}.

Use exact original drafts unchanged; approvals are process-bound and expire
after 180 seconds. Do not log tokens. Ordinary edits and restore stay off.
For the private UI, enable both Save and North flags and append /?sixNorth=1. History and the STEP, GLB, mesh and split-plan
selectors use the original revision query. Generic CAD edits, arbitrary
imports, multiple moves, independent persistent signatures, and building-code
compliance are outside this experiment.

Before merging with the wider preview, the standalone localhost test: test_six_north_move.SingleNorth.test_consent_move_reopen
passed in 622.448 seconds (one CPU, concurrent host load). Positive +100 mm
X translation only. This does not establish browser or general parity.
The original r4 apply took ~78 s under load. Before a production rollout, perform
type/shape/name/whole-mm validation before expensive native work, leaving
source replay, sealed assets, exact current pointer checks, expiry and
writer-lock validation in force. Avoid broadening deadlines as a substitute.

Future derived export adapter: under the project lock, use the validated
exact_registry and its item at n. For MOVED, call derive(registry.read(n-2),
registry.read(n-1), item["request"], MOVED). For OPT or FORMAT use the
immediate predecessor as both arguments. Check the returned graph with
sealed_model(graph, item["format"]) against item["model"]; use the actual
named solids returned by stage_assets.reopen_checked(registry.asset(n,
"model.step"), bodies), not the original measured draft. Keep DXF/A3 off
until fixture verification checks the displaced divider in the output.

The combined preview additionally tests denial of derived DXF/A3 on both new revision types, even when the derived flags are on. This extended native run and integrated browser behavior require independent verification.
