"use strict";
// Archi-generated immutable fixture revisions are the only geometry source.
const revisions=window.ARCHI_SAMPLE.revisions;
let revision=1, selected=null, pending=false;
const get=id=>document.getElementById(id);
const svg=(tag,attrs)=>{
  const n=document.createElementNS("http://www.w3.org/2000/svg",tag);
  for(const [key,value] of Object.entries(attrs)) n.setAttribute(key,value);
  return n;
};
function box(parent,x,y,width,height,cls){
  const rect=svg("rect",{x,y,width,height,class:cls});
  parent.append(rect);
  return rect;
}
function draw(){
  const row=revisions[revision-1],m=row.model,d=m.openings[0],w=m.openings[1];
  const t=m.thickness,L=m.length,D=m.depth,dx=d.center-d.width/2,wy=D-w.center-w.width/2;
  const g=get("geometry");g.replaceChildren();
  box(g,0,0,L,D,"slab");
  box(g,0,0,L,t,"wall"); box(g,0,t,t,D-2*t,"wall");
  box(g,0,D-t,dx,t,"wall"); box(g,dx+d.width,D-t,L-dx-d.width,t,"wall");
  box(g,L-t,t,t,wy-t,"wall"); box(g,L-t,wy+w.width,t,D-t-wy-w.width,"wall");
  function opening(x,y,u,v,which){
    const el=box(g,x,y,u,v,"opening"+(selected===which?" chosen":""));
    el.dataset.entity=which;
    el.addEventListener("click",()=>setSelected(which));
  }
  opening(dx,D-t,d.width,t,"D31"); opening(L-t,wy,t,w.width,"W42");
  if(pending){
    const next=revisions[1].model.openings[0];
    box(g,next.center-next.width/2,D-t,next.width,t,"opening ghost");
  }
  const desc="South door centre "+d.center+" mm from the west. East window centre "+w.center+" mm from the south.";
  get("plan-description").textContent=desc;
  get("revision").textContent=pending?"R1 · Preview (not applied)":"Revision R"+revision;
  get("door").setAttribute("aria-pressed",selected==="D31");
  get("window").setAttribute("aria-pressed",selected==="W42");
  get("properties").textContent=selected==="D31"?"Width "+d.width+" mm · Centre "+d.center+" mm from west":
    selected==="W42"?"Width "+w.width+" mm · Sill "+w.base+" mm · View-only element":"Select an element in the plan or from the list.";
  get("preview").disabled=revision!==1||selected!=="D31"||pending;
  get("apply").disabled=!pending;
  get("undo").disabled=!pending&&revision===1;
  get("reset").disabled=!selected&&!pending&&revision===1;
  const a=get("download");
  a.download=row.filename; a.href="./"+row.filename; a.dataset.sha256=row.sha256;
  a.textContent="Download R"+revision+" solid STEP";
}
function setSelected(value){
  selected=value; pending=false; draw();
  get("status").textContent=value+" selected.";
}
get("door").onclick=()=>setSelected("D31");
get("window").onclick=()=>setSelected("W42");
get("preview").onclick=()=>{
  if(get("preview").disabled)return;
  pending=true; draw(); get("status").textContent="Preview: door centre 2,180 → 2,980 mm. Download still uses R1 until you apply."; get("apply").focus();
};
get("apply").onclick=()=>{
  if(!pending)return;
  pending=false; revision=2; draw(); get("status").textContent="R2 displayed. The window and shell dimensions are unchanged."; get("undo").focus();
};
get("undo").onclick=()=>{
  if(get("undo").disabled)return;
  const wasPreview=pending; pending=false; revision=1; draw(); get("status").textContent=wasPreview?"Preview cancelled.":"Original R1 restored."; get("preview").focus();
};
get("reset").onclick=()=>{
  selected=null; pending=false; revision=1; draw(); get("status").textContent="Sample reset to R1."; get("door").focus();
};
draw();get("workspace").hidden=false;
