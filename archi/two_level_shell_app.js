"use strict";
const prefix="/two-level-shell";
const f=document.querySelector("form"), state=document.querySelector("#status");
const output=document.querySelector("#preview"), save=document.querySelector("#create");
const cancel=document.querySelector("#cancel");
const link=document.querySelector("#export");
const ifcLink=document.querySelector("#export-ifc");
const intake=document.querySelector("#ifc-intake"), fileControl=document.querySelector("#ifc-file");
const sourceNote=document.querySelector("#review-source");
let pending=null, generation=0, busy=false, shownMeasurements=null;
const elevationButton=document.querySelector("#show-elevation"), sectionButton=document.querySelector("#show-section");
function number(key){return f.elements.namedItem(key).valueAsNumber;}
function measured(){
  return {profile:"measured_two_level_shell_v1",units:"mm",
    length_mm:number("length"),depth_mm:number("depth"),wall_mm:number("wall"),
    levels:[{id:"L00",ffl_mm:0,slab_mm:number("slab0"),wall_height_mm:number("wall0")},
      {id:"L01",ffl_mm:number("ffl1"),slab_mm:number("slab1"),wall_height_mm:number("wall1")}]};
}
async function call(route, values){
  const resp=await fetch(prefix+route,values===undefined?{}:
    {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(values)});
  const doc=await resp.json();
  if(!resp.ok) throw Error(doc.error||"This operation could not be completed.");
  return doc;
}
function renderShellView(m, section=false){
  elevationButton.setAttribute("aria-pressed", String(!section));
  sectionButton.setAttribute("aria-pressed", String(section));
  document.querySelector("#elevation-title").textContent=section?"Centre section through the lower and upper shell":"Front elevation preview with lower and upper walls and slabs";
  document.querySelector("#shell-view-caption").textContent=section
    ? "Vertical centre section across the width. Blue shows cut walls; gray shows cut slabs. Shell only, not a construction drawing."
    : "Front elevation preview. Walls are blue; slabs are gray. Not a construction drawing.";
  const g=document.querySelector("#elevation-geometry");
  g.replaceChildren();
  const svg=(kind,attrs,text=null)=>{
    const e=document.createElementNS("http://www.w3.org/2000/svg",kind);
    for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
    if(text!==null)e.textContent=text;
    g.append(e);return e;
  };
  const lo=m.levels[0], hi=m.levels[1];
  const bottom=lo.ffl_mm-lo.slab_mm, top=hi.ffl_mm+hi.wall_height_mm;
  const scale=Math.min(352/m.length_mm,214/(top-bottom));
  const left=211-m.length_mm*scale/2;
  const y=z=>24+(top-z)*scale;
  const build=(name,z1,z2,cls,x1=0,x2=m.length_mm)=>{
    svg("rect",{x:left+x1*scale,y:y(z2),width:(x2-x1)*scale,height:(z2-z1)*scale,
      class:cls,"data-solid-group":name,"data-from-mm":z1,"data-to-mm":z2,
      "data-x-from-mm":x1,"data-x-to-mm":x2});
  };
  for(const row of m.levels){
    build(row.id+"-slab",row.ffl_mm-row.slab_mm,row.ffl_mm,"slab-shape");
    const wall=(suffix,x1,x2)=>build(row.id+suffix,row.ffl_mm,row.ffl_mm+row.wall_height_mm,"wall-shape",x1,x2);
    if(section){
      wall("-left-wall",0,m.wall_mm);
      wall("-right-wall",m.length_mm-m.wall_mm,m.length_mm);
    }else wall("-walls",0,m.length_mm);
  }
  const annotation=(z,label)=>{
    svg("line",{x1:left-16,x2:406,y1:y(z),y2:y(z),class:"level-datum"});
    svg("text",{x:414,y:y(z)+4},label);
  };
  annotation(hi.ffl_mm,"Upper floor");
  annotation(lo.ffl_mm,"Ground floor");
  svg("text",{x:211,y:268,"text-anchor":"middle"},m.length_mm+" mm");
}
function show(record,fromIfc=false){
  sourceNote.hidden=!fromIfc;
  sourceNote.textContent=fromIfc?"Recovered from the IFC4 solids and placements. The figure and table describe the same measured model. Confirm to save it as a separate project.":"";
  const m=record.measurements, body=output.querySelector("tbody");
  body.replaceChildren(); document.querySelector("#footprint").textContent=
    m.length_mm+" × "+m.depth_mm+" mm footprint; "+m.wall_mm+" mm walls.";
  for(const row of m.levels){
    for(const [label,a,b] of [[row.id+" slab",row.ffl_mm-row.slab_mm,row.ffl_mm],
        [row.id+" walls",row.ffl_mm,row.ffl_mm+row.wall_height_mm]]){
      const tr=body.insertRow(); for(const x of [label,a,b]) tr.insertCell().textContent=x;
    }
  }
  shownMeasurements=m; renderShellView(m);
  output.hidden=false; save.hidden=cancel.hidden=Boolean(record.id);
  document.querySelector("#saved").textContent=record.id?"Saved read-only revision 1.":"Review does not save a project.";
  link.hidden=!record.id; if(record.id) link.href=prefix+"/p/"+record.id+"/step";
  ifcLink.hidden=!(record.id && record.capabilities?.ifc===true);
  if(!ifcLink.hidden) ifcLink.href=prefix+"/p/"+record.id+"/ifc";
}
elevationButton.addEventListener("click",()=>{if(shownMeasurements)renderShellView(shownMeasurements);});
sectionButton.addEventListener("click",()=>{if(shownMeasurements)renderShellView(shownMeasurements,true);});
function clear(){generation++; pending=null; shownMeasurements=null; output.hidden=true; f.hidden=false; state.textContent="";}
function ifcStatus(message){state.textContent=message;state.focus();}
f.addEventListener("input",clear);
fileControl.addEventListener("change",clear);
document.querySelector("#ifc-review").addEventListener("click",async()=>{
  if(busy)return;
  clear();
  const gen=generation, file=fileControl.files[0];
  if(!file||!file.size||file.size>256*1024){ifcStatus("Choose an IFC4 file up to 256 KiB.");return;}
  try{
    let binary="";
    const bytes=new Uint8Array(await file.arrayBuffer());
    for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
    const ifc_base64=btoa(binary);
    if(gen!==generation)return;
    const r=await call("/review-ifc",{ifc_base64});
    if(gen!==generation)return;
    pending={measurements:r.preview.measurements,ticket:r.ticket,ifc_base64};
    show(r.preview,true);f.hidden=true;document.querySelector("#preview-heading").focus();
  }catch(e){if(gen===generation)ifcStatus(e.message);}
});
document.querySelector("#example").addEventListener("click",()=>{
  if(busy)return;
  for(const [k,v] of Object.entries({length:11940,depth:8270,wall:187,slab0:183,wall0:2917,ffl1:3121,slab1:204,wall1:2773}))
    f.elements.namedItem(k).value=v;
  clear();
});
f.addEventListener("submit",async e=>{
  e.preventDefault(); if(busy)return;
  clear();const gen=generation, measurements=measured();
  try{
    const r=await call("/review",measurements);
    if(gen!==generation)return;
    pending={measurements,ticket:r.ticket};show(r.preview);
  }catch(e){if(gen===generation)state.textContent=e.message;}
});
async function action(route){
  if(!pending||busy)return;
  busy=true;
  const fromIfc=Boolean(pending.ifc_base64);
  document.querySelector("#input").disabled=true;fileControl.disabled=true;
  try{
    const r=await call(route+(fromIfc?"-ifc":""),pending);clear();fileControl.value="";
    if(r.id){
      f.hidden=true;intake.hidden=true;history.replaceState(null,"",prefix+"/p/"+r.id);show(r);
      if(fromIfc)document.querySelector("#preview-heading").focus();
    }else if(fromIfc)ifcStatus("Review cancelled. No project was saved.");
    else state.textContent="Review cancelled. No project was saved.";
  }catch(e){if(fromIfc){clear();ifcStatus(e.message);}else state.textContent=e.message;}
  finally{busy=false;document.querySelector("#input").disabled=false;fileControl.disabled=false;}
}
save.addEventListener("click",()=>action("/create"));cancel.addEventListener("click",()=>action("/cancel"));
const id=location.pathname.match(/\/p\/([a-f0-9]{32})$/);
if(id){
  f.hidden=true;
  call("/p/"+id[1]+"/model").then(show).catch(e=>state.textContent=e.message);
}else{
  call("/features").then(x=>{if(!f.hidden)intake.hidden=x.ifc_recover!==true;}).catch(()=>{});
}
