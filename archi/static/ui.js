"use strict";
const $ = id => document.getElementById(id);
const canvas = $("geometry"), ctx = canvas.getContext("2d");
let project=null, meshes=[], azimuth=-0.64, elevation=0.61, busy=false;
function status(message,error=false){$("status").textContent=message;$("status").dataset.error=error;}
function setBusy(v){
  busy=v;$("upload-button").disabled=v;
  for(const id of ["opening","delta","apply-edit","instruction","plan-edit","restore-revision","restore"]) $(id).disabled=v||!project;
}
async function request(url,options={}){
  const res=await fetch(url,options);
  const data=await res.json();
  if(!res.ok) throw Error(data.error||"Request failed.");
  return data;
}
const send=(url,d)=>request(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(d)});
function route(suffix=""){return `/api/projects/${project.id}${suffix}`;}
async function load(data){
  project=data;
  $("revision").textContent="REVISION "+data.revision;
  $("revision").dataset.revision=data.revision;
  $("result").hidden=false;
  $("opening").replaceChildren(...data.model.openings.map(o=>new Option(`${o.id} · ${o.wall} · center ${o.center} mm`,o.id)));
  $("restore-revision").max=data.revision;
  $("restore-revision").value=Math.max(1,data.revision-1);
  $("warnings").replaceChildren(...data.warnings.map(w=>{const li=document.createElement("li");li.textContent=w;return li;}));
  $("dimensions").textContent=`${data.model.length} × ${data.model.depth} mm exterior · ${data.checks.solids} valid solids · ${(data.checks.volume_mm3/1e9).toFixed(4)} m³`;
  for(const format of ["step","pdf","glb"]) $("export-"+format).href=route("/export/"+format)+"?revision="+data.revision;
  meshes=await request(route("/export/mesh")+"?revision="+data.revision);
  canvas.dataset.ready=true;
  canvas.dataset.parts=meshes.length;
  $("empty-view").hidden=true;
  draw();
  const op=data.operation;
  status(op.type==="opening_center_shift"?`${op.opening}: ${op.from_mm} → ${op.to_mm} mm. Revision validated.`:
    op.type==="restore"?`Restored revision ${op.restored_from} as revision ${data.revision}.`:
    `Model built and validated. ${data.planner}.`);
}
function action(form,message,fn){
  $(form).addEventListener("submit",async e=>{
    e.preventDefault();if(busy)return;
    // Read FormData before disabling controls.
    const payload=new FormData(e.currentTarget);
    setBusy(true);status(message);
    try{await load(await fn(payload)); if(form==="upload-form") resetResolution();}
    catch(e){status(e.message,true);if(form==="upload-form" && e.message.includes("Choose A101 or A201")) $("conflict-resolution").hidden=false;}finally{setBusy(false);}
  });
}
function resetResolution(){$("conflict-resolution").hidden=true;$("door-width-source").value="";}
$("pdf-file").addEventListener("change",resetResolution);
action("upload-form","Reading drawings and building solids…",body=>request("/api/projects",{method:"POST",body}));
action("edit-form","Regenerating scoped geometry…",()=>send(route("/edit"),{opening:$("opening").value,delta_mm:Number($("delta").value),revision:project.revision}));
$("plan-form").addEventListener("submit",async e=>{
  e.preventDefault();if(busy||!project)return;
  const instruction=$("instruction").value;
  setBusy(true);status("Checking the requested move…");
  try{
    const {operation:op}=await send(route("/plan"),{instruction,revision:project.revision});
    $("opening").value=op.opening;
    $("delta").value=op.delta_mm;
    status(`Proposed: ${op.opening} ${op.from_mm} → ${op.to_mm} mm. No change yet. Select Apply exact shift to commit.`);
  }catch(e){status(e.message,true);}finally{setBusy(false);}
});
action("restore-form","Restoring the selected revision…",()=>send(route("/restore"),{revision:Number($("restore-revision").value)}));
function draw(){
  const {width:w,height:h}=canvas;
  ctx.clearRect(0,0,w,h);if(!meshes.length)return;
  const m=project.model, c=Math.cos(azimuth),s=Math.sin(azimuth), v=Math.cos(elevation),t=Math.sin(elevation);
  const scale=0.74*Math.min(w,h)/Math.max(Math.hypot(m.length,m.depth),m.height);
  function projectPoint([a,b,z]){
    const x=a-m.length/2,y=b-m.depth/2;z-=m.height/2;
    let horizontal=x*c-y*s,flat=x*s+y*c;
    return [w/2+scale*horizontal,h/2-scale*(z*v-flat*t),flat*v+z*t];
  }
  const faces=[];
  for(const p of meshes){
    const q=p.vertices.map(projectPoint);
    for(const i of p.triangles){
      const pts=i.map(j=>q[j]); const [A,B,C]=i.map(j=>p.vertices[j]);
      const U=B.map((v,j)=>v-A[j]),V=C.map((v,j)=>v-A[j]),N=[U[1]*V[2]-U[2]*V[1],U[2]*V[0]-U[0]*V[2],U[0]*V[1]-U[1]*V[0]],length=Math.hypot(...N)||1;
      const light=Math.round(149+39*Math.abs((N[0]*.3+N[1]*.35+N[2]*.68)/length)-(p.name==="slab"?25:0));
      faces.push({pts,depth:pts.reduce((a,b)=>a+b[2],0)/3,color:`rgb(${light-18},${light+25},${light+14})`});
    }
  }
  faces.sort((a,b)=>a.depth-b.depth);
  for(const f of faces){
    ctx.beginPath();f.pts.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.closePath();
    ctx.fillStyle=ctx.strokeStyle=f.color;ctx.lineWidth=.7;ctx.fill();ctx.stroke();
  }
}
let drag=null;
canvas.addEventListener("pointerdown",e=>{if(meshes.length){drag=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId);}});
canvas.addEventListener("pointermove",e=>{if(!drag)return;azimuth+=(e.clientX-drag[0])*.012;elevation=Math.min(1.4,Math.max(.13,elevation+(e.clientY-drag[1])*.01));drag=[e.clientX,e.clientY];draw();});
for(const event of ["pointerup","pointercancel"])canvas.addEventListener(event,()=>drag=null);
canvas.addEventListener("keydown",e=>{if(!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(e.key)||!meshes.length)return;e.preventDefault();azimuth+=e.key==="ArrowLeft"?-.16:e.key==="ArrowRight"?.16:0;elevation=Math.min(1.4,Math.max(.13,elevation+(e.key==="ArrowUp"?.09:e.key==="ArrowDown"?-.09:0)));draw();});
