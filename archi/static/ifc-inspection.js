// Independent read-only review. No background upload, project creation or editor state.
(() => {
  "use strict";
  const get=id=>document.getElementById(id);
  const file=get("pdf-file"), form=get("upload-form"), section=get("source-section");
  const build=get("upload-button"), button=get("inspect-ifc-button"), panel=get("inspect-ifc-panel");
  const status=get("inspect-ifc-status"), summary=get("inspect-ifc-summary");
  const rows=get("inspect-ifc-rows"), note=get("inspect-ifc-note");
  if(!file||!button||!panel||!section||!form||!build)return;
  const doorways=get("inspect-ifc-doorways"), doorwayScope=get("inspect-ifc-doorway-scope");
  const doorwayRows=get("inspect-ifc-doorway-rows"), doorwayNote=get("inspect-ifc-doorway-note");
  const MAX_APERTURES=64, MAX_BLOCKER_IDS=4;
  const doorwayStatuses=new Map([
    ["verified","Through-opening confirmed within wall"],
    ["host_mismatch","Does not pass through its declared wall"],
    ["obstructed","Overlaps another modeled element"],
    ["unresolved","Not verified"]
  ]);
  const reasonableDimension=n=>Number.isFinite(n)&&n>0&&n<=1e11;
  const boundedNote=value=>typeof value==="string"?value.trim().slice(0,240):"";
  let pending=null;
  function clearDoorways(){
    if(!doorways)return;
    doorways.hidden=true;
    doorwayScope.textContent=doorwayNote.textContent="";
    doorwayRows.replaceChildren();
  }
  function renderDoorways(report){
    if(!doorways||!Array.isArray(report?.rows))return;
    const limited=report.rows.slice(0,MAX_APERTURES);
    if(!limited.length&&!boundedNote(report.reason))return;
    doorways.hidden=false;
    doorwayScope.textContent="Checks unfilled rectangular openings through the wall only. Does not check access, egress, or construction compliance.";
    for(const row of limited){
      const mark=typeof row?.mark==="string"&&/^D[0-9]{1,4}$/i.test(row.mark)?row.mark:"Doorway";
      let label=doorwayStatuses.get(row?.status)||doorwayStatuses.get("unresolved");
      let detail=boundedNote(row?.reason);
      if(row?.status==="verified"){
        const dims=[row.width_mm,row.height_mm,row.thickness_mm];
        if(dims.every(reasonableDimension)){
          const formatted=dims.map(x=>x.toLocaleString(undefined,{maximumFractionDigits:3})).join(" × ");
          detail=formatted+" mm (width × height × wall thickness)";
        }else{
          label=doorwayStatuses.get("unresolved");
          detail="The report does not include valid opening dimensions.";
        }
      }
      if(row?.status==="obstructed"&&Array.isArray(row.blocking_guids)){
        const ids=row.blocking_guids.slice(0,MAX_BLOCKER_IDS)
          .filter(id=>typeof id==="string"&&/^[0-3][A-Za-z0-9_$]{21}$/.test(id));
        if(ids.length)detail="Blocking IFC IDs: "+ids.join(", ")+(row.blocking_guids.length>MAX_BLOCKER_IDS?" (first four reported)":"");
      }
      const li=document.createElement("li");
      li.textContent=mark+" · "+label+(detail?". "+detail:"");
      doorwayRows.append(li);
    }
    const limitedText=report.rows.length>MAX_APERTURES?"Only the first "+MAX_APERTURES+" doorway results are shown.":"";
    doorwayNote.textContent=[boundedNote(report.reason),limitedText].filter(Boolean).join(" ");
  }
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
    clearDoorways();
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
    renderDoorways(data.doorway_geometry);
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
      if(current()){rows.replaceChildren();clearDoorways();summary.textContent=note.textContent="";status.textContent=error.message;}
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
