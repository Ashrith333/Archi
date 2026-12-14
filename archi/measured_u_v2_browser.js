"use strict";
const base="/measured-l-v2/patio", root=base+"/workspace";
const el=id=>document.getElementById(id);
const fields=["outer","inner","closed","thickness","height","slab","sample","review"];
let pending=null, busy=false;
function status(s){ el("status").textContent=s; }
function controls(){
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
  if(record.schema!=="measured_orthogonal_u_patio_v1"||record.revision!==1||!record.exterior_locked)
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
  el("plan-panel").hidden=false;
}
function clearPlan(){
  el("plan-panel").hidden=true;
  for(const id of ["patio-slab","plan-outline"])el(id).removeAttribute("d");
  el("extent-summary").textContent="";
}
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
async function reopen(){
  const match=location.pathname.match(/^\/measured-l-v2\/patio\/workspace\/p\/([a-f0-9]{32})$/);
  if(!match)return;
  el("inputs").hidden=true;
  status("Opening saved U revision 1…");
  try{
    const r1="/p/"+match[1]+"/r/1";
    const record=await call(r1+"/model");
    if(record.id!==match[1]||!record.capabilities.step||!record.capabilities.plan_dxf)throw Error("Saved U handoff is unavailable.");
    draw(record);
    el("step").href=base+r1+"/step";
    el("dxf").href=base+r1+"/plan-dxf";
    el("downloads").hidden=false;
    status("U patio · Revision 1 · Locked and read-only");
  }catch(e){status(e.message);}
}
reopen();
