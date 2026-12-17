"use strict";
(() => {
  const el = id => document.getElementById(id);
  const form = el("stack-form"), pdf = el("stack-pdf"), manifest = el("stack-manifest");
  const button = el("stack-review"), status = el("stack-status"), result = el("stack-result");
  const levels = el("stack-levels"), footprint = el("stack-footprint"), voidNote = el("stack-void");
  const download = el("stack-download"), downloadStatus = el("stack-download-status");
  let active = null, reviewed = null;
  const update = () => {
    button.disabled = !!active || !pdf.files[0] || !manifest.files[0];
    download.disabled = !!active || !reviewed || reviewed.void !== "L2";
  };
  function clear() {
    if (active) active.abort();
    active = reviewed = null;
    downloadStatus.textContent = "";
    downloadStatus.dataset.error = "false";
    result.hidden = true;
    levels.replaceChildren();
    footprint.textContent = voidNote.textContent = "";
    status.textContent = "Select both files, then review.";
    status.dataset.error = "false";
    update();
  }
  pdf.addEventListener("change", clear);
  manifest.addEventListener("change", clear);
  window.addEventListener("pagehide", clear);
  window.addEventListener("pageshow", clear);
  const rational = x => typeof x === "string" && /^-?[0-9]{1,45}(?:\/[1-9][0-9]{0,44})?$/.test(x);
  const dimensions = x => Array.isArray(x) && x.length === 4 && x.every(rational);
  function millimetres(x) {
    const [a,b] = x.split("/").map(Number);
    if (!b) return x + " mm";
    const n = a / b;
    return (Math.abs(n * b - a) < 1e-9 && String(n).length < 14 ? String(n) : x) + " mm";
  }
  const hex = bytes => Array.from(new Uint8Array(bytes), x => x.toString(16).padStart(2,"0")).join("");
  function draw(data) {
    if (data.kind !== "multi_level_vector_review" || data.status !== "evidence_only" ||
        data.can_generate_geometry !== false || !dimensions(data.footprint_mm) ||
        !dimensions(data.void?.box_mm) || !/^L[1-5]$/.test(data.void?.level) ||
        !Array.isArray(data.levels) || data.levels.length !== 5 ||
        !data.levels.every((l,i) => l.id === "L"+(i+1) && rational(l.elevation_mm) && rational(l.slab_thickness_mm))) {
      throw new Error("The reviewer did not return usable evidence.");
    }
    const width = millimetres(data.footprint_mm[2]), depth = millimetres(data.footprint_mm[3]);
    const names = ["Ground","First floor","Upper level 3","Upper level 4","Upper level 5"];
    const [x0,y0,x1,y1] = data.void.box_mm.map(millimetres);
    footprint.textContent = `Shared drawn footprint: ${width} × ${depth}.`;
    voidNote.textContent = `Drawn void on ${names[Number(data.void.level.slice(1))-1]} only: local X ${x0} to ${x1}, Y ${y0} to ${y1}.`;
    data.levels.forEach((l,i) => {
      const item = document.createElement("li");
      item.textContent = `${names[i]} (${l.id}): slab top ${millimetres(l.elevation_mm)}; thickness ${millimetres(l.slab_thickness_mm)}.`;
      levels.append(item);
    });
    result.hidden = false;
  }
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const a = pdf.files[0], b = manifest.files[0];
    if (active || !a || !b) return;
    clear();
    if (!(a.size > 0 && a.size <= 262144 && b.size > 0 && b.size <= 32768)) {
      status.textContent = "The PDF must be at most 256 KiB and the manifest at most 32 KiB.";
      status.dataset.error = "true";
      return;
    }
    const controller = new AbortController();
    active = controller;
    update();
    const current = () => active === controller && pdf.files[0] === a && manifest.files[0] === b;
    status.textContent = "Checking the marked PDF against the manifest…";
    try {
      const [p,m] = await Promise.all([a.arrayBuffer(), b.arrayBuffer()]);
      if (!current()) return;
      const [hp,hm] = await Promise.all([p,m].map(x => crypto.subtle.digest("SHA-256", x).then(hex)));
      if (!current()) return;
      const length = new DataView(new ArrayBuffer(4));
      length.setUint32(0,p.byteLength);
      const reply = await fetch("/api/review-marked-stack", {
        method:"POST", headers:{"Content-Type":"application/octet-stream"},
        cache:"no-store", credentials:"same-origin", redirect:"error", signal:controller.signal,
        body:new Blob([length.buffer,p,m]),
      });
      const data = await reply.json();
      if (!current()) return;
      if (!reply.ok) throw new Error(typeof data.error === "string" ? data.error : "This review was refused.");
      if (data.pdf_sha256 !== hp || data.manifest_sha256 !== hm) throw new Error("Evidence does not match the selected files.");
      draw(data);
      reviewed = {a,b,hp,hm,void:data.void.level};
      if (reviewed.void !== "L2") downloadStatus.textContent = "IFC4 requires the void on the first floor.";
      status.textContent = "Checked. No project or file was created.";
      if (window.matchMedia("(max-width: 720px)").matches) result.scrollIntoView({block:"start"});
    } catch (error) {
      if (current()) {
        status.dataset.error = "true";
        status.textContent = error.message || "The review could not finish.";
      }
    } finally {
      if (active === controller) { active = null; update(); }
    }
  });
  download.addEventListener("click", async () => {
    const saved = reviewed;
    if (active || !saved || saved.void !== "L2" || pdf.files[0] !== saved.a || manifest.files[0] !== saved.b)
      return;
    const controller = new AbortController();
    active = controller;
    update();
    const current = () => active === controller && reviewed === saved &&
      pdf.files[0] === saved.a && manifest.files[0] === saved.b;
    downloadStatus.dataset.error = "false";
    downloadStatus.textContent = "Rechecking both files and verifying the IFC4…";
    try {
      const [p,m] = await Promise.all([saved.a.arrayBuffer(), saved.b.arrayBuffer()]);
      if (!current()) return;
      const [hp,hm] = await Promise.all([p,m].map(x => crypto.subtle.digest("SHA-256", x).then(hex)));
      if (!current()) return;
      if (hp !== saved.hp || hm !== saved.hm) {
        reviewed = null;
        throw new Error("The files changed. Review them again.");
      }
      const length = new DataView(new ArrayBuffer(4));
      length.setUint32(0,p.byteLength);
      const reply = await fetch("/api/download-marked-stack-ifc", {
        method:"POST", headers:{"Content-Type":"application/octet-stream","X-Archi-Confirm":"five-level-slab-ifc4"},
        cache:"no-store", credentials:"same-origin", redirect:"error", signal:controller.signal,
        body:new Blob([length.buffer,p,m]),
      });
      if (!current()) return;
      if (!reply.ok) {
        const data = await reply.json();
        throw new Error(typeof data.error === "string" ? data.error : "IFC4 download refused.");
      }
      const size = Number(reply.headers.get("Content-Length"));
      if (reply.headers.get("Content-Type") !== "application/octet-stream" ||
          !Number.isSafeInteger(size) || size <= 0 || size > 262144 ||
          reply.headers.get("X-Archi-Pdf-Sha256") !== hp ||
          reply.headers.get("X-Archi-Manifest-Sha256") !== hm) {
        throw new Error("The IFC4 response does not match the reviewed files.");
      }
      const bytes = await reply.arrayBuffer();
      if (!current()) return;
      if (bytes.byteLength !== size ||
          hex(await crypto.subtle.digest("SHA-256",bytes)) !== reply.headers.get("X-Archi-Ifc-Sha256")) {
        throw new Error("The IFC4 response did not pass its byte check.");
      }
      if (!current()) return;
      const url = URL.createObjectURL(new Blob([bytes],{type:"application/octet-stream"}));
      const anchor = document.createElement("a");
      anchor.hidden = true;
      anchor.href = url;
      anchor.download = "archi-five-level-slabs.ifc";
      document.body.append(anchor);
      try { anchor.click(); }
      finally {
        anchor.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
      downloadStatus.textContent = "IFC4 download requested. No project was saved.";
    } catch (error) {
      if (active === controller && pdf.files[0] === saved.a && manifest.files[0] === saved.b) {
        downloadStatus.dataset.error = "true";
        downloadStatus.textContent = error.message || "The IFC4 download could not finish.";
      }
    } finally {
      if (active === controller) { active = null; update(); }
    }
  });
  clear();
})();
