# Archi project progress
This public-only static dashboard works at any GitHub Pages path, including the `progress/` folder of the existing **gh-pages** branch. Do not put private drawings, raw scans, personal information, or private links here.
- Update `progress-data.js` from verified releases. Use UTC ISO 8601 commit timestamps; the site displays IST. Keep work in progress separate from published evidence. Use the commit SHA for each release. Append real check and action results to `checkIns`; use UTC ISO 8601 timestamps and do not log unverified claims.
- The score is derived from the 20 scored groups. Only change a group after the evidence crosses its existing acceptance threshold; the roadmap is independent.
- Preview with `python3 -m http.server 8080 --bind 127.0.0.1 --directory docs` and open `http://127.0.0.1:8080/progress/`. No build step or external scripts are required.

For workstream refreshes, update `work-status.json` after a documented checkpoint. Use exact UTC timestamps (second precision), running states (`coding`, `testing`), `blocked`, `shipped`, or `queued` only as evidenced, plus public-safe task, scope, evidence, and next step. The page checks the published JSON every minute in a visible tab and on request. It does not stream tools or prove an agent is currently running. A snapshot older than 90 minutes is labeled stale.
