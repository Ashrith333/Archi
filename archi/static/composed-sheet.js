"use strict";
(() => {
  const field = suffix => document.getElementById("custom-sheet" + (suffix ? "-" + suffix : ""));
  const root = field(""), form = field("form"), title = field("title"), style = field("layout");
  const save = field("save"), download = field("export"), note = field("status");
  const slots = ["first", "second", "third"].map(field);
  const actualSize = "single-1-50", printNote = field("print");
  const viewIds = ["A101", "A301", "A302", "A401"];
  const pinPattern = /^[a-f0-9]{64}$/;
  const layoutVersion = value => typeof value === "string" && /^[a-f0-9]{32}$/.test(value);
  const titlePattern = /^[A-Za-z0-9][A-Za-z0-9 .,_&()+/:-]{0,63}$/;
  let target = null, bound = null, serial = 0, refreshWhenReopened = false;

  function key(t) { return "archi:composed-sheet:v1:" + t.id + ":r" + t.revision; }
  function route(t, path) { return "/api/projects/" + t.id + "/" + path; }
  function same(a, b) { return a && b && a.id === b.id && a.revision === b.revision; }
  async function error(response) {
    const data = await response.json().catch(() => null);
    return new Error(typeof data?.error === "string" ? data.error : "The custom sheet could not be opened.");
  }
  function valid(v, t) {
    return v && typeof v.title === "string" && v.title === v.title.trim() && titlePattern.test(v.title)
      && Array.isArray(v.views) && [1, 2, 3].includes(v.views.length)
      && new Set(v.views).size === v.views.length
      && v.views.every(id => typeof id === "string" && t.views.some(view => view.id === id))
      && (v.layout === actualSize && v.views.length === 1
          || v.layout === "grid" && v.views.length >= 2 || v.layout === "stacked" && v.views.length === 2)
      && v.revision === t.revision && v.pin === t.pin;
  }
  function updateMode() {
    const scaled = style.value === actualSize;
    for (const slot of slots.slice(1)) {
      slot.closest("label").hidden = scaled;
      slot.disabled = scaled;
    }
    printNote.hidden = !scaled;
  }
  style.addEventListener("change",updateMode);
  function paint(t, selected = null) {
    const views = selected?.views || [t.views[0].id, t.views[1].id];
    title.value = selected?.title || "Design review";
    style.value = selected?.layout || "grid";
    for (const [i, slot] of slots.entries()) {
      slot.replaceChildren();
      if (i === 2) slot.add(new Option("None", ""));
      for (const {id, title: name} of t.views) slot.add(new Option(id + " · " + name, id));
      slot.value = views[i] || (i === 1 ? t.views.find(v => v.id !== views[0]).id : "");
    }
    updateMode();
    form.hidden = false;
  }
  async function load() {
    if (!target || !root.open || bound) return;
    const t = target, epoch = ++serial;
    note.textContent = "Checking saved revision R" + t.revision + "…";
    try {
      const response = await fetch(route(t,"compose-sheet") + "?revision=" + t.revision, {cache:"no-store"});
      if (!response.ok) throw await error(response);
      const data = await response.json();
      if (epoch !== serial || !same(target, t) || !root.open) return;
      if (!same(data,t) || typeof data.pin !== "string" || !pinPattern.test(data.pin)
          || !Array.isArray(data.views) || data.views.length !== viewIds.length
          || !data.views.every((v,i) => v && v.id === viewIds[i] && typeof v.title === "string" && v.title)) {
        throw new Error("The composer did not receive the exact saved views.");
      }
      if (!Number.isSafeInteger(data.current_revision) || data.current_revision < t.revision
          || !(data.saved_layout === null && data.layout_version === null
               || layoutVersion(data.layout_version) && valid(data.saved_layout,data))) {
        throw new Error("The saved project layout could not be verified.");
      }
      bound = data;
      const status = "Saved revision R" + t.revision + (data.current_revision > t.revision ? " (archived)" : "");
      if (data.saved_layout) {
        paint(bound, data.saved_layout);
        note.textContent = status + " · Project layout reopened.";
        return;
      }
      // Keep old browser-only preferences as a starting point, never migrate on read.
      let saved, storage = true, hadSaved = false;
      try {
        const raw = localStorage.getItem(key(t));
        hadSaved = raw !== null;
        if (raw) saved = JSON.parse(raw);
      } catch (_) { storage = false; }
      const restored = valid(saved, bound);
      paint(bound, restored ? saved : null);
      note.textContent = status + (restored ? " · Older browser-only layout reopened. Save project layout to keep it in this project store." :
        !storage ? " · An older browser-only layout could not be read." :
        hadSaved ? " · The older browser-only layout no longer matches these drawings." : ".");
    } catch (err) {
      if (epoch === serial) note.textContent = err.message;
    }
  }
  function selection() {
    if (!same(bound, target) || !root.open || form.hidden) return null;
    const draft = {title: title.value.trim(), layout: style.value, views:(style.value === actualSize ? slots.slice(0,1) : slots).map(s=>s.value).filter(Boolean),
                   revision:bound.revision, pin:bound.pin};
    if (!valid(draft, bound)) {
      note.textContent = "Use a short title with basic punctuation. Actual size uses one view; Fit grid two or three; Fit stack exactly two.";
      return null;
    }
    return draft;
  }
  form.addEventListener("submit", async e => {
    e.preventDefault();
    const draft = selection();
    if (!draft || save.disabled) return;
    const t = target, epoch = serial, {layout_version,current_revision} = bound;
    save.disabled = download.disabled = true;
    note.textContent = "Saving layout to the local project store…";
    try {
      const response = await fetch(route(t,"compose-sheet/layout"), {method:"POST",cache:"no-store",
        headers:{"Content-Type":"application/json"},
        body:JSON.stringify({layout:draft,current_revision,layout_version})});
      if (!response.ok) {
        if (response.status === 409 && epoch === serial) refreshWhenReopened = true;
        throw await error(response);
      }
      const data = await response.json();
      if (epoch !== serial || !same(t,target)) return;
      const copy = data.saved_layout;
      if (!same(t,data) || data.current_revision !== current_revision
          || !layoutVersion(data.layout_version) || !valid(copy,bound)
          || copy.title !== draft.title || copy.layout !== draft.layout
          || copy.views.join(",") !== draft.views.join(",")) {
        throw new Error("The server did not verify the saved layout.");
      }
      bound = {...bound, layout_version:data.layout_version, saved_layout:copy};
      note.textContent = "Project layout saved for R" + draft.revision + ". The model is unchanged.";
    } catch (err) {
      if (epoch === serial) note.textContent = err.message;
    } finally {
      if (epoch === serial) save.disabled = download.disabled = false;
    }
  });
  download.addEventListener("click", async () => {
    const draft = selection();
    if (!draft) return;
    const t = target, epoch = serial;
    save.disabled = download.disabled = true;
    note.textContent = "Composing the vector PDF…";
    try {
      const response = await fetch(route(t,"compose-sheet.pdf"), {method:"POST", cache:"no-store",
        headers:{"Content-Type":"application/json"},body:JSON.stringify(draft)});
      if (!response.ok) {
        if (response.status === 409 && epoch === serial) refreshWhenReopened = true;
        throw await error(response);
      }
      if (response.headers.get("content-type")?.split(";")[0] !== "application/pdf")
        throw new Error("The server did not return a PDF.");
      const file = await response.blob();
      if (epoch !== serial || !same(t,target) || !root.open) return;
      const url = URL.createObjectURL(file), a = document.createElement("a");
      a.href = url; a.download = "archi-custom-sheet-r" + t.revision + ".pdf";
      document.body.append(a); a.click(); a.remove();
      setTimeout(()=>URL.revokeObjectURL(url), 30000);
      note.textContent = "Custom sheet downloaded for revision R" + t.revision + "." +
        (draft.layout === actualSize ? " Print Actual Size (100%); turn Fit off." : "");
    } catch (err) {
      if (epoch === serial) note.textContent = err.message;
    } finally {
      if (epoch === serial) save.disabled = download.disabled = false;
    }
  });
  root.addEventListener("toggle", () => {
    if (!root.open) return;
    if (refreshWhenReopened) {
      refreshWhenReopened = false;
      bound = null;
      form.hidden = true;
    }
    load();
  });
  globalThis.archiComposedSheet = {
    choose(view) {
      const supported = /^[a-f0-9]{32}$/.test(view?.id || "") && Number.isSafeInteger(view.revision)
        && view.revision > 0 && view.model?.schema !== "courtyard-ring-v1"
        && !view.model?.window_assemblies?.length && view.export_formats?.includes("drawing-set");
      if (supported && same(view,target)) return;
      ++serial;
      bound = null;
      refreshWhenReopened = false;
      target = supported ? {id:view.id,revision:view.revision} : null;
      root.hidden = !target;
      root.open = false;
      form.hidden = true;
      save.disabled = download.disabled = false;
      note.textContent = "";
    }
  };
})();
