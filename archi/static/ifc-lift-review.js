// Local, read-only review of explicit IFC4 evidence.
(() => {
  "use strict";
  if (location.protocol !== "http:" || !["127.0.0.1", "localhost"].includes(location.hostname) ||
      !globalThis.crypto?.subtle) return;
  const get = id => document.getElementById(id);
  const form = get("upload-form"), section = get("source-section"), source = get("pdf-file");
  const pane = get("inspect-ifc-lift"), hash = get("inspect-ifc-lift-hash");
  const button = get("inspect-ifc-lift-button"), status = get("inspect-ifc-lift-status");
  const rows = get("inspect-ifc-lift-rows");
  if (![form, section, source, pane, hash, button, status, rows].every(Boolean)) return;
  const selected = () => source.files?.[0];
  const visible = () => !form.hidden && !section.hidden && /\.ifc$/i.test(selected()?.name || "");
  const validHash = value => /^[0-9a-f]{64}$/.test(value);
  const validId = value => typeof value === "string" && /^[0-3][A-Za-z0-9_$]{21}$/.test(value);
  let active;
  function sync() {
    pane.hidden = !visible();
    button.disabled = pane.hidden || !!active || !validHash(hash.value);
  }
  function clear() {
    active?.abort();
    active = null;
    rows.replaceChildren();
    status.textContent = "";
    sync();
  }
  function render(report, expected) {
    if (report?.kind !== "ifc_lift_review" || report.schema !== "IFC4" ||
        report.committed !== false || report.sha256 !== expected ||
        report.served_levels !== "unresolved" || report.landing_door_coverage !== "unresolved" ||
        !Array.isArray(report.elevators)) throw Error("The report does not match this IFC4 file.");
    const fragment = document.createDocumentFragment();
    for (const lift of report.elevators.slice(0, 24)) {
      if (!validId(lift?.lift_guid) || !Array.isArray(lift.linked_doors))
        throw Error("Unexpected lift evidence.");
      const row = document.createElement("li");
      row.textContent = "Elevator " + lift.lift_guid + ": " +
        (lift.linked_doors.length ? lift.linked_doors.length + " direct door records" : "No supported direct door record");
      if (lift.linked_doors.length) {
        const links = document.createElement("ul");
        for (const door of lift.linked_doors.slice(0, 12)) {
          if (!validId(door?.door_guid) || !["multiple_elevators_linked","direct_relationship_recorded"].includes(door.association_status))
            throw Error("Unexpected door evidence.");
          const link = document.createElement("li");
          link.textContent = door.door_guid + (door.association_status === "multiple_elevators_linked" ? " (linked to multiple elevators)" : "");
          links.append(link);
        }
        if (lift.linked_doors.length > 12) {
          const more = document.createElement("li");
          more.textContent = (lift.linked_doors.length - 12) + " more door records not shown.";
          links.append(more);
        }
        row.append(links);
      }
      fragment.append(row);
    }
    rows.replaceChildren(fragment);
    const total = report.elevators.length;
    status.textContent = (total ? total + " explicit elevator records." : "No explicit elevator occurrence records.") +
      (total > 24 ? " Showing the first 24." : "") +
      " Missing records do not prove absence. Served floors, landing-door coverage, operation and compliance remain unverified.";
  }
  button.addEventListener("click", async () => {
    if (button.disabled || !visible()) return;
    clear();
    const file = selected(), expected = hash.value;
    if (!file?.size || file.size > 8 * 1024 * 1024) {
      status.textContent = "Choose a nonempty IFC4 file up to 8 MiB.";
      return;
    }
    const own = active = new AbortController();
    const current = () => own === active && visible() && selected() === file && hash.value === expected;
    sync();
    status.textContent = "Checking lift records…";
    try {
      const actual = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", await file.arrayBuffer())),
        n => n.toString(16).padStart(2, "0")).join("");
      if (!current()) return;
      if (actual !== expected) throw Error("The IFC does not match the recorded SHA-256. No review was sent.");
      const response = await fetch("/api/ifc-lift-review", {
        method: "POST", headers: {"Content-Type":"application/vnd.archi.lift-review"},
        body: new Blob([expected, file]), signal: own.signal, credentials: "same-origin"
      });
      const report = await response.json();
      if (!current()) return;
      if (!response.ok) throw Error(report.error || "Lift evidence check failed.");
      render(report, expected);
    } catch (error) {
      if (current()) status.textContent = error.message;
    } finally {
      if (own === active) { active = null; sync(); }
    }
  });
  source.addEventListener("change", () => { hash.value = ""; clear(); });
  hash.addEventListener("input", clear);
  form.addEventListener("reset", () => queueMicrotask(clear));
  form.addEventListener("submit", clear, true);
  const observe = new MutationObserver(clear);
  for (const el of [section, form]) observe.observe(el, {attributes:true, attributeFilter:["hidden"]});
  sync();
})();
