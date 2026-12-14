// Independent read-only review. No background upload, project creation or editor state.
(() => {
  "use strict";
  const get=id=>document.getElementById(id);
  const file=get("pdf-file"), form=get("upload-form"), section=get("source-section");
  const build=get("upload-button"), button=get("inspect-ifc-button"), panel=get("inspect-ifc-panel");
  const status=get("inspect-ifc-status"), summary=get("inspect-ifc-summary");
  const rows=get("inspect-ifc-rows"), note=get("inspect-ifc-note");
  if(!file||!button||!panel||!section||!form||!build)return;
  let pending=null;
  const source=()=>file.files?.[0];
  const sync=()=>{
    button.hidden=!/\.ifc$/i.test(source()?.name||"");
    button.disabled=build.disabled||pending!==null;
  };
  function clear(){
    pending?.abort();
    pending=null;
    panel.hidden=true;
    status.textContent=summary.textContent=note.textContent="";
    rows.replaceChildren();
    sync();
  }
  const counts=c=>Object.entries({walls:"wall",slabs:"slab",doors:"door",windows:"window"})
    .map(([key,name])=>c[key]+" "+name+(c[key]===1?"":"s")).join(", ");
  function render(data){
    if(data.kind!=="ifc_inspection"||data.committed!==false||data.schema!=="IFC4"||
       typeof data.profile_match!=="boolean"||!Array.isArray(data.storeys)||data.storeys.length>128)
      throw Error("Unexpected IFC report. Check this file again.");
    const n=data.storeys.length;
    status.textContent=data.profile_match?
      "Matches the import profile. Choose Build model to create a project.":
      "Cannot build this file. "+data.reason+(n>1?
        " Export one rectangular storey separately with its four walls, slab and supported voids.":"");
    summary.textContent="IFC4 · "+data.source_unit+" · "+n+(n===1?" storey":" storeys")+
      " · "+counts(data.totals)+" · opening elements: "+data.opening_elements;
    for(const row of data.storeys){
      const li=document.createElement("li");
      const elevation=row.elevation_mm===null?"not declared":row.elevation_mm.toLocaleString(undefined,{maximumFractionDigits:6})+" mm";
      li.textContent="STEP #"+row.step_id+" · elevation "+elevation+" · "+counts(row);
      rows.append(li);
    }
    const missing=Object.values(data.unresolved).some(Boolean)?
      "Not directly assigned to one storey: "+counts(data.unresolved)+". ":"";
    note.textContent=missing+"Declared elevations, not measured heights. Storey rows count direct assignments only. Door and window products are separate from openings. No project saved.";
  }
  button.addEventListener("click",async()=>{
    if(button.disabled||button.hidden||form.hidden||section.hidden)return;
    clear();
    const input=source();
    if(!input||button.hidden)return;
    panel.hidden=false;
    if(!input.size||input.size>8*1024*1024){status.textContent="Choose a nonempty IFC4 file up to 8 MiB.";return;}
    const own=pending=new AbortController();
    const current=()=>own===pending&&source()===input&&!section.hidden&&!form.hidden;
    sync();
    status.textContent="Checking IFC structure…";
    try{
      const r=await fetch("/api/ifc-inspection",{method:"POST",headers:{"Content-Type":"application/x-step"},
        body:input,signal:own.signal});
      const data=await r.json();
      if(!current())return;
      if(!r.ok)throw Error(data.error||"IFC check failed.");
      render(data);
    }catch(error){
      if(current()){rows.replaceChildren();summary.textContent=note.textContent="";status.textContent=error.message;}
    }finally{if(own===pending){pending=null;sync();}}
  });
  file.addEventListener("change",clear);
  form.addEventListener("submit",clear,true);
  form.addEventListener("reset",()=>queueMicrotask(clear));
  const visibility=new MutationObserver(clear);
  for(const el of [section,form])visibility.observe(el,{attributes:true,attributeFilter:["hidden"]});
  new MutationObserver(sync).observe(build,{attributes:true,attributeFilter:["disabled"]});
  sync();
})();
