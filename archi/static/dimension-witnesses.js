"use strict";
(() => {
  const el=id=>document.getElementById(id);
  const form=el("witness-form"), file=el("witness-file"), digest=el("witness-hash");
  const result=el("witness-result"), panels=el("witness-panels"), status=el("witness-status");
  const button=form.querySelector("button");
  const fields=["site_x","site_y","building_x","building_y"];
  const labels={site_x:"Site X",site_y:"Site Y",building_x:"Building X",building_y:"Building Y"};
  let seq=0, pending=null;
  function refresh() {
    button.disabled=!!pending || !file.files.length || !/^[a-f0-9]{64}$/.test(digest.value);
  }
  function invalidate() {
    ++seq;
    if(pending) pending.abort();
    pending=null;
    status.textContent="Select the transcription and enter its digest.";
    panels.replaceChildren();
    result.hidden=true;
    refresh();
  }
  file.addEventListener("change",invalidate);
  digest.addEventListener("input",invalidate);
  form.addEventListener("submit",async event=>{
    event.preventDefault();
    if(button.disabled) return;
    const source=file.files[0], proof=digest.value, request=++seq;
    if(!source.size || source.size > 32768) {
      status.textContent="Select a nonempty transcription JSON up to 32 KiB.";
      return;
    }
    pending=new AbortController();
    refresh();
    status.textContent="Comparing locally…";
    result.hidden=true;
    panels.replaceChildren();
    try {
      const response=await fetch("/api/review-dimension-witnesses",{
        method:"POST",headers:{"Content-Type":"application/json","X-Archi-Witness-SHA256":proof},
        body:source,signal:pending.signal,cache:"no-store",redirect:"error"
      });
      const value=await response.json();
      if(request!==seq) return;
      if(!response.ok) throw Error(value.error || "The local comparison refused the transcription.");
      if(value.manifest_sha256!==proof || value.measurement_provenance!=="manual_transcription_not_verified" ||
         value.can_construct_model!==false) throw Error("The result did not match this transcription.");
      el("witness-summary").textContent=value.exact_shared_scale_exists
        ?"One scale fits the reviewer-entered numbers exactly. The drawing remains unverified."
        :"No single exact scale fits all reviewer-entered witnesses.";
      for(const [id,panel] of Object.entries(value.panels)) {
        const heading=document.createElement("h2"), list=document.createElement("ul");
        heading.textContent=id+(panel.exact_single_panel_scale_exists?" · panel fits exactly":" · panel conflict");
        for(const key of fields) {
          const row=document.createElement("li"), anchor=panel.anchors[key];
          row.textContent=labels[key]+" anchor ("+anchor.mm_per_pt_exact+" mm/pt): "+
            fields.map(f=>labels[f]+" "+anchor.plot_minus_written_mm_exact[f]).join("; ");
          list.append(row);
        }
        panels.append(heading,list);
      }
      result.hidden=false;
      status.textContent="Local comparison complete.";
    } catch(error) {
      if(request===seq) status.textContent=error.message;
    } finally {
      if(request===seq) {pending=null;refresh();}
    }
  });
  refresh();
})();
