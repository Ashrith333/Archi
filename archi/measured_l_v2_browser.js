"use strict";
const api="/measured-l-v2", workspace=api+"/workspace";
const el=id=>document.getElementById(id);
const path=location.pathname.match(/^\/measured-l-v2\/workspace(\/p\/([0-9a-f]{32}))$/);
const project=path?.[1], projectId=path?.[2];
let busy=false, sealed=null, draftShell=null, draftPartition=null, latest=0;
const sizeFields=["start_mm","end_mm","centerline_mm","thickness_mm","height_mm"];
function say(text){el("status").textContent=text;}
async function call(route,data){
  const response=await fetch(api+route,data===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  const json=await response.json();
  if(!response.ok)throw Error(json.error||"The local archive request failed.");
  return json;
}
function controls(){
  const partitionEnabled=Boolean(sealed?.revision===1&&latest===1);
  const moveEnabled=Boolean(sealed?.revision===2&&latest===2);
  el("inputs").hidden=Boolean(project);
  el("saved-controls").hidden=!sealed;
  el("shell-confirm").hidden=!draftShell;
  el("partition-form").hidden=!partitionEnabled;
  el("move-form").hidden=!moveEnabled;
  if(moveEnabled)el("move-hint").textContent=`Move only along ${sealed.partition.axis==="x"?"Y":"X"} from the saved ${sealed.partition.centerline_mm} mm centerline. The wall keeps its length, height and thickness.`;
  el("commit-hint").textContent=draftPartition?.revision===2
    ?"Amber shows the proposed location. Only Save adds revision 3."
    :"Amber shows the proposed solid. Only Save adds revision 2.";
  el("partition-confirm").hidden=!draftPartition;
  const toggles=(list,condition)=>list.forEach(id=>{el(id).disabled=condition;});
  toggles(["sample","outer","inner","closed","height","thickness","slab","shell-review"],busy||Boolean(draftShell));
  toggles(["shell-create","shell-cancel"],busy||!draftShell);
  toggles(["partition-review","axis",...sizeFields],busy||!partitionEnabled||Boolean(draftPartition));
  toggles(["move-review","move-center"],busy||!moveEnabled||Boolean(draftPartition));
  toggles(["partition-save","partition-cancel"],busy||!draftPartition);
  toggles(["show-r1","show-r2","show-r3","show-latest"],busy||Boolean(draftPartition));
  el("show-r2").hidden=latest<2;
  el("show-r3").hidden=latest<3;
  el("show-r3").setAttribute("aria-pressed",String(sealed?.revision===3));
  el("show-r1").setAttribute("aria-pressed",String(sealed?.revision===1));
  el("show-r2").setAttribute("aria-pressed",String(sealed?.revision===2));
}
async function run(message,action){
  if(busy)return;
  busy=true;
  controls();
  if(message)say(message);
  try{await action();}
  catch(error){say(error.message);}
  finally{busy=false;controls();}
}
function draw(record,preview=false){
  const panel=el("plan-panel"), partition=el("plan-partition");
  if(!record){
    panel.hidden=true;
    partition.removeAttribute("d");
    el("summary").textContent="";
    el("partition-summary").textContent="";
    return;
  }
  const m=record.measurements,[ox,oy]=record.source_origin_mm;
  const w=Math.max(...m.outer.map(q=>q[0]))-ox,d=Math.max(...m.outer.map(q=>q[1]))-oy;
  const scale=Math.min(620/w,330/d);
  const local=([x,y])=>[(720-w*scale)/2+x*scale,(420+d*scale)/2-y*scale];
  function polygon(points){return points.map((p,i)=>(i?"L":"M")+local(p).join(" ")).join(" ")+" Z";}
  const outline=[m.outer,m.inner].map(points=>polygon(points.map(([x,y])=>[x-ox,y-oy]))).join(" ");
  el("plan-outline").setAttribute("d",outline);
  const bounds=record.change?.bounds_mm;
  if(bounds){
    const [x,y,,X,Y,H]=bounds;
    partition.setAttribute("d",polygon([[x,y],[X,y],[X,Y],[x,Y]]));
    el("partition-summary").textContent=`${preview?"Proposed":"Saved"} partition · ${record.partition.axis.toUpperCase()} ${record.partition.start_mm}–${record.partition.end_mm} mm · centerline ${record.partition.centerline_mm} mm · ${record.partition.thickness_mm} mm thick · ${H} mm high.`;
  }else{
    partition.removeAttribute("d");
    el("partition-summary").textContent="";
  }
  el("plan-panel").dataset.partition=!bounds?"none":preview?"preview":"saved";
  el("summary").textContent=`${w} × ${d} mm outer extents · ${m.thickness} mm walls · ${m.height} mm high · ${m.slab} mm slab. Measured origin (${ox}, ${oy}) mm.`;
  panel.hidden=false;
}
function coordinates(id){
  const rows=el(id).value.trim().split(/\r?\n/);
  if(rows.length!==6||!rows.every(v=>/^\s*-?[0-9]{1,10}\s*,\s*-?[0-9]{1,10}\s*$/.test(v)))throw Error("Enter exactly six whole-mm x,y pairs, one per line.");
  return rows.map(row=>row.split(",").map(Number));
}
function measurements(){return {units:"mm",outer:coordinates("outer"),inner:coordinates("inner"),
    outer_closed:el("closed").checked,inner_closed:el("closed").checked,
    thickness:Number(el("thickness").value),height:Number(el("height").value),slab:Number(el("slab").value)};}
el("sample").onclick=()=>{
  el("outer").value="870,-430\n10170,-430\n10170,3370\n6330,3370\n6330,7170\n870,7170";
  el("inner").value="1080,-220\n9960,-220\n9960,3160\n6120,3160\n6120,6960\n1080,6960";
  el("closed").checked=true;el("thickness").value=210;el("height").value=3020;el("slab").value=174;
};
el("shell-form").onsubmit=event=>{
  event.preventDefault();
  if(draftShell||project)return;
  run("Checking the exact measured contours…",async()=>{
    const measured=measurements(),review=await call("/review",measured);
    if(review.review?.revision!==1||review.review?.exterior_locked!==true||!review.ticket)throw Error("This is not a verified shell preview.");
    draftShell={measurements:measured,ticket:review.ticket};
    draw(review.review,true);
    say("Review only. Nothing was saved.");
  });
};
el("shell-cancel").onclick=()=>{
  if(!draftShell)return;
  run("",async()=>{await call("/cancel",draftShell);draftShell=null;draw(null);say("Shell review canceled. Nothing was saved.");});
};
el("shell-create").onclick=()=>{
  if(!draftShell)return;
  run("Sealing the original STEP and plan DXF…",async()=>{
    const saved=await call("/create",draftShell);
    if(saved.revision!==1||saved.exterior_locked!==true||!/^[0-9a-f]{32}$/.test(saved.id))throw Error("This is not a sealed project.");
    location.assign(workspace+"/p/"+saved.id);
  });
};
async function view(revision){
  const log=await call(project+"/history");
  if(log.id!==projectId||![1,2,3].includes(log.current_revision))throw Error("Unexpected saved history.");
  latest=log.current_revision;
  const n=revision??latest;
  const record=await call(project+"/r/"+n+"/model");
  if(record.revision!==n||record.id!==projectId||record.exterior_locked!==true)throw Error("The saved version no longer matches this project.");
  sealed=record;
  if(n===2)el("move-center").value="";
  draw(sealed);
  el("state").textContent=`Revision ${n} · Exterior locked · ${n===latest?"Latest":"Archived, read-only"}`;
  el("state").dataset.revision=String(n);
  el("step").href=api+project+"/r/"+n+"/step";
  el("step").textContent="Download pinned revision "+n+" STEP";
  el("dxf-row").hidden=false;
  el("dxf").href=api+project+"/r/"+n+(n===1?"/plan-dxf":"/derived-plan-dxf");
  el("dxf").textContent=n===1?"Download pinned revision 1 plan DXF":
    "Download plan DXF derived from revision "+n;
}
for(const [id,n] of [["show-r1",1],["show-r2",2],["show-r3",3],["show-latest",null]])el(id).onclick=()=>{
  if(draftPartition)return;
  run("",async()=>{await view(n);say(sealed.revision===latest?"Showing the latest saved revision.":"Showing a pinned older revision. No model changes.");});
};
el("partition-form").onsubmit=event=>{
  event.preventDefault();
  if(sealed?.revision!==1||latest!==1||draftPartition)return;
  run("Checking exact clearance and native geometry…",async()=>{
    const partition={axis:el("axis").value};
    for(const key of sizeFields)partition[key]=Number(el(key).value);
    const payload={revision:1,partition},r=await call(project+"/interior/propose",payload);
    if(r.kind!=="measured_l_partition_review"||r.id!==projectId||r.revision!==1||r.committed!==false||
       !r.ticket||r.review?.revision!==2||r.review?.exterior_locked!==true)
      throw Error("The preview does not match this saved shell.");
    draftPartition={...payload,ticket:r.ticket};
    draw(r.review,true);
    say("Partition preview. Nothing was saved.");
  });
};
el("move-form").onsubmit=event=>{
  event.preventDefault();
  if(sealed?.revision!==2||latest!==2||draftPartition)return;
  run("Checking the normal-axis move…",async()=>{
    const centerline_mm=Number(el("move-center").value),payload={revision:2,centerline_mm};
    const r=await call(project+"/interior/propose",payload);
    if(r.kind!=="measured_l_partition_move_review"||r.id!==projectId||r.revision!==2||r.committed!==false||
       !r.ticket||r.review?.revision!==3||r.review.exterior_locked!==true||r.review.partition?.centerline_mm!==centerline_mm)
      throw Error("The move preview does not match this saved partition.");
    draftPartition={...payload,ticket:r.ticket};
    draw(r.review,true);
    say("Move preview. Nothing was saved.");
  });
};
el("partition-cancel").onclick=()=>{
  if(!draftPartition)return;
  run("",async()=>{
    await call(project+"/interior/cancel",draftPartition);
    draftPartition=null; draw(sealed);
    say("Partition preview canceled. Nothing was saved.");
  });
};
el("partition-save").onclick=()=>{
  if(!draftPartition)return;
  run("Saving one partition revision…",async()=>{
    const next=draftPartition.revision+1;
    const result=await call(project+"/interior/apply",draftPartition);
    if(result.id!==projectId||result.revision!==next||!result.exterior_locked)throw Error("The new revision does not match the review.");
    draftPartition=null;
    await view(next);
    say(`Revision ${next} saved. The exterior and earlier sealed revisions are unchanged.`);
  });
};
controls();
if(project)run("Opening the sealed project…",async()=>{await view();say("Opened the saved project.");});
