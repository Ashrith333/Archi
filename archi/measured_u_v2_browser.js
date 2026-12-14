"use strict";
const base="/measured-l-v2/patio", root=base+"/workspace";
const el=id=>document.getElementById(id);
const fields=["outer","inner","closed","thickness","height","slab","sample","review"];
let pending=null, busy=false;
function status(s){ el("status").textContent=s; }
function controls(){
  dxfControls();
  for(const x of fields) el(x).disabled=busy||Boolean(pending);
  for(const x of ["create","cancel"])el(x).disabled=busy;
  el("confirm").hidden=!pending;
}
async function call(path,body){
  const response=await fetch(base+path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});
  const x=await response.json();
  if(!response.ok) throw Error(x.error||"The local request failed.");
  return x;
}
function coords(name){
  const lines=el(name).value.trim().split(/\r?\n/);
  if(lines.length!==8||lines.some(line=>!/^\s*-?\d{1,10}\s*,\s*-?\d{1,10}\s*$/.test(line))) {
    throw Error("Enter eight whole-millimetre x,y pairs for each contour.");
  }
  return lines.map(l=>l.split(",").map(Number));
}
function read(){
  return {units:"mm",outer:coords("outer"),inner:coords("inner"),
    outer_closed:el("closed").checked,inner_closed:el("closed").checked,
    thickness:Number(el("thickness").value),height:Number(el("height").value),slab:Number(el("slab").value)};
}
function draw(record){
  if((record.revision===1?record.schema!=="measured_orthogonal_u_patio_v1":
      record.revision!==2||record.schema!=="measured_orthogonal_u_patio_partition_v1")||!record.exterior_locked)
    throw Error("Not a saved or reviewed measured U patio.");
  const m=record.measurements, xs=m.outer.map(p=>p[0]),ys=m.outer.map(p=>p[1]);
  const x=Math.min(...xs), y=Math.max(...ys), w=Math.max(...xs)-x, d=y-Math.min(...ys);
  const z=Math.min(640/w,350/d);
  const path=polygon=>polygon.map(([a,b],i)=>{
    const px=(720-z*w)/2+(a-x)*z,py=(420-z*d)/2+(y-b)*z;
    return `${i?"L":"M"}${px} ${py}`;
  }).join(" ")+" Z";
  const outer=path(m.outer);
  el("patio-slab").setAttribute("d",outer);
  el("plan-outline").setAttribute("d",outer+" "+path(m.inner));
  const fmt=new Intl.NumberFormat("en-US");
  el("extent-summary").textContent=`Overall: ${fmt.format(w)} × ${fmt.format(d)} mm · Walls: ${fmt.format(m.thickness)} mm thick, ${fmt.format(m.height)} mm tall · Slab: ${fmt.format(m.slab)} mm thick`;
  const part=record.partition;
  if(part){
    const [a,b,zz,c,d]=record.change.bounds_mm;
    el("plan-partition").setAttribute("d",path([[a+x,b+Math.min(...ys)],[c+x,b+Math.min(...ys)],
      [c+x,d+Math.min(...ys)],[a+x,d+Math.min(...ys)]]));
    el("wall-summary").textContent=`Partition: ${part.axis.toUpperCase()} · center ${part.centerline_mm} mm · ${part.thickness_mm} mm thick`;
  }else el("plan-partition").removeAttribute("d");
  el("wall-summary").hidden=!part;
  showDxfSource(record);
  el("plan-panel").hidden=false;
}
function clearPlan(){
  showDxfSource({});
  el("plan-panel").hidden=true;
  for(const id of ["patio-slab","plan-outline"])el(id).removeAttribute("d");
  el("extent-summary").textContent="";
}
let dxfPrepared=null;
const dxfIds=["dxf-source","inspect-dxf","dxf-outer","dxf-inner","dxf-height","dxf-slab","review-dxf"];
function dxfControls(){
  for(const id of dxfIds)el(id).disabled=busy||Boolean(pending);
}
function clearDxf(){
  dxfPrepared=null;
  el("dxf-choices").hidden=true;
  el("dxf-status").textContent="";
  for(const id of ["dxf-outer","dxf-inner"])el(id).replaceChildren();
}
function showDxfSource(record){
  const p=record.dxf_source;
  el("source-readback").hidden=!p;
  el("source-vertices").hidden=!p;
  if(!p){
    el("source-readback").textContent="";
    el("vertex-values").textContent="";
    return;
  }
  el("source-readback").textContent=`Original DXF units: ${p.source_length_unit}. Outer #${p.outer.index} (${p.outer.layer}); inner #${p.inner.index} (${p.inner.layer}). No source drawing stored.`;
  const describe=p=>p.map(([x,y])=>`(${x}, ${y})`).join(" · ");
  el("vertex-values").textContent=`Outer: ${describe(record.measurements.outer)}\nInner: ${describe(record.measurements.inner)}`;
}
el("dxf-source").onchange=clearDxf;
function contourOption(c){
  const x=c.points_mm.map(p=>p[0]), y=c.points_mm.map(p=>p[1]);
  return new Option(`#${c.index} · ${c.layer} · ${Math.max(...x)-Math.min(...x)} × ${Math.max(...y)-Math.min(...y)} mm`,String(c.index));
}
el("inspect-dxf").onclick=async ()=>{
  if(busy||pending)return;
  const file=el("dxf-source").files[0];
  if(!file||!file.size||file.size>1048576){el("dxf-status").textContent="Choose an ASCII DXF up to 1 MiB.";return;}
  clearDxf();busy=true;controls();
  try{
    const bytes=new Uint8Array(await file.arrayBuffer());
    let plain="";
    for(let i=0;i<bytes.length;i+=8192)plain+=String.fromCharCode(...bytes.subarray(i,i+8192));
    const dxf_base64=btoa(plain);
    const reply=await call("/inspect-dxf",{dxf_base64});
    el("dxf-status").textContent=`${reply.dxf_version} · Source units: ${reply.source_length_unit} · ${reply.contours.length} eligible U contours`+
      (reply.ambiguous_contours?` · ${reply.ambiguous_contours} duplicate contours excluded`:"");
    if(reply.contours.length<2)return;
    for(const id of ["dxf-outer","dxf-inner"]){
      const choice=el(id);
      choice.append(new Option("Choose explicitly",""));
      for(const candidate of reply.contours)choice.append(contourOption(candidate));
    }
    dxfPrepared=dxf_base64;
    el("dxf-choices").hidden=false;
  }catch(e){el("dxf-status").textContent=e.message;}
  finally{busy=false;controls();}
};
el("review-dxf").onclick=async ()=>{
  if(busy||pending||!dxfPrepared)return;
  busy=true;controls();status("Checking the exact selected U contours…");
  try{
    const dxf={dxf_base64:dxfPrepared,outer_index:Number(el("dxf-outer").value),inner_index:Number(el("dxf-inner").value),
      height:Number(el("dxf-height").value),slab:Number(el("dxf-slab").value)};
    const result=await call("/review-dxf",dxf);
    draw(result.review);
    pending={dxf,ticket:result.ticket};
    status("Review only. Nothing is saved.");
  }catch(e){clearPlan();status(e.message);}
  finally{busy=false;controls();}
};

el("sample").onclick=()=>{
  el("outer").value="365,-780\n14425,-780\n14425,8680\n9115,8680\n9115,3970\n3775,3970\n3775,8680\n365,8680";
  el("inner").value="580,-565\n14210,-565\n14210,8465\n9330,8465\n9330,3755\n3560,3755\n3560,8465\n580,8465";
  el("closed").checked=true;el("thickness").value="215";el("height").value="3050";el("slab").value="190";
};
el("patio-form").onsubmit=async event=>{
  event.preventDefault();
  if(busy||pending)return;
  busy=true;controls();status("Checking the measured U contours…");
  try{
    const measurements=read(),response=await call("/review",measurements);
    draw(response.review);
    pending={measurements,ticket:response.ticket};
    status("Review only. Nothing is saved.");
  }catch(e){clearPlan();status(e.message);}
  finally{busy=false;controls();}
};
async function cancel(){
  if(busy||!pending)return false;
  busy=true;controls();
  try{
    await call("/cancel",pending);
    pending=null;clearPlan();status("U review cancelled. Nothing was saved.");
    return true;
  }catch(e){status(e.message+" Reload to start again.");return false;}
  finally{busy=false;controls();}
}
el("cancel").onclick=cancel;
el("back-l").onclick=async event=>{
  if(!pending&&!busy)return;
  event.preventDefault();
  if(!busy&&window.confirm("Cancel this unsaved U review and return to the L workspace?")&&await cancel()){
    location.assign(el("back-l").href);
  }
};
el("create").onclick=async ()=>{
  if(busy||!pending)return;
  busy=true;controls();
  try{
    const r=await call("/create",pending);
    if(!/^[a-f0-9]{32}$/.test(r.id))throw Error("The saved project did not have a valid identifier.");
    location.assign(root+"/p/"+r.id);
  }catch(e){status(e.message);busy=false;controls();}
};
let savedU=null, headU=0, wallDraft=null, projectU=null, wallBusy=false;
const wallFields=["wall-axis","wall-start","wall-end","wall-center","wall-thickness","wall-height"];
function partitionControls(){
  el("wall-form").hidden=!savedU||savedU.revision!==1||headU!==1||Boolean(wallDraft);
  el("confirm-wall").hidden=!wallDraft;
  el("history").hidden=!savedU;
  el("show-r2").hidden=headU!==2;
  for(const id of [...wallFields,"review-wall","save-wall","cancel-wall","show-r1","show-r2"])
    el(id).disabled=wallBusy||((id==="show-r1"||id==="show-r2")&&Boolean(wallDraft));
  el("show-r1").setAttribute("aria-pressed",String(savedU?.revision===1));
  el("show-r2").setAttribute("aria-pressed",String(savedU?.revision===2));
}
async function selectU(n){
  const log=await call(projectU+"/history");
  if(log.id!==projectU.slice(3)||![1,2].includes(log.current_revision))throw Error("Unexpected U archive history.");
  headU=log.current_revision;
  const rev=n??headU;
  const route=projectU+"/r/"+rev;
  const record=await call(route+"/model");
  if(record.id!==log.id||record.revision!==rev||!record.capabilities.step)throw Error("Saved U revision unavailable.");
  draw(record);
  savedU=record;
  el("step").href=base+route+"/step";
  el("step").textContent=rev===1?"Download pinned U STEP":"Download pinned U revision 2 STEP";
  el("dxf-row").hidden=rev!==1;
  if(rev===1) el("dxf").href=base+route+"/plan-dxf";
  else el("dxf").removeAttribute("href");
  el("downloads").hidden=false;
  status(rev===1&&headU===1?"U patio · Revision 1 · Locked and read-only":
    `U patio · Revision ${rev} · Exterior locked · ${rev===headU?"Latest":"Archived, read-only"}`);
  partitionControls();
}
async function wallRun(fn){
  if(wallBusy)return;
  wallBusy=true;partitionControls();
  try{await fn();}
  catch(error){status(error.message);}
  finally{wallBusy=false;partitionControls();}
}
for(const n of [1,2]){
  el("show-r"+n).onclick=()=>{
    if(!wallDraft)wallRun(()=>selectU(n));
  };
}
el("wall-form").onsubmit=event=>{
  event.preventDefault();
  if(headU!==1||savedU?.revision!==1||wallDraft)return;
  wallRun(async()=>{
    const partition={axis:el("wall-axis").value,start_mm:Number(el("wall-start").value),
      end_mm:Number(el("wall-end").value),centerline_mm:Number(el("wall-center").value),
      thickness_mm:Number(el("wall-thickness").value),height_mm:Number(el("wall-height").value)};
    const response=await call(projectU+"/interior/propose",{revision:1,partition});
    if(response.id!==savedU.id||response.committed!==false)throw Error("Unexpected U partition review.");
    draw(response.review);
    wallDraft={revision:1,partition,ticket:response.ticket};
    status("Partition review only. Nothing is saved.");
  });
};
el("cancel-wall").onclick=()=>wallRun(async()=>{
  if(!wallDraft)return;
  await call(projectU+"/interior/cancel",wallDraft);
  wallDraft=null;
  await selectU(1);
  status("U partition review cancelled. Nothing was saved.");
});
el("save-wall").onclick=()=>wallRun(async()=>{
  if(!wallDraft)return;
  const saved=await call(projectU+"/interior/apply",wallDraft);
  if(saved.id!==savedU.id||saved.revision!==2)throw Error("Unexpected saved U partition revision.");
  wallDraft=null;
  await selectU(2);
});
el("back-l").addEventListener("click",async event=>{
  if(!wallDraft&&!wallBusy)return;
  event.preventDefault();event.stopImmediatePropagation();
  if(wallBusy||!window.confirm("Cancel this unsaved U partition review and return to the L workspace?"))return;
  await wallRun(async()=>{
    await call(projectU+"/interior/cancel",wallDraft);
    wallDraft=null;
    location.assign(el("back-l").href);
  });
},true);
async function reopen(){
  const match=location.pathname.match(/^\/measured-l-v2\/patio\/workspace\/p\/([a-f0-9]{32})$/);
  if(!match)return;
  el("inputs").hidden=true;
  status("Opening the saved U patio…");
  projectU="/p/"+match[1];
  await wallRun(()=>selectU(null));
}
reopen();
