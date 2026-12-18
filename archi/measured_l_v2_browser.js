"use strict";
const api="/measured-l-v2", workspace=api+"/workspace";
const el=id=>document.getElementById(id);
const path=location.pathname.match(/^\/measured-l-v2\/workspace(\/p\/([0-9a-f]{32}))$/);
const project=path?.[1], projectId=path?.[2];
let busy=false, sealed=null, draftShell=null, draftPartition=null, latest=0, inspectedFile=null, inspectedDigest=null, inspectedMatch=null;
let moveOptions=null,optionsEpoch=0,alternativeDraft=false;
const sizeFields=["start_mm","end_mm","centerline_mm","thickness_mm","height_mm"];
function say(text){el("status").textContent=text;}
async function call(route,data){
  const response=await fetch(api+route,data===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  const json=await response.json();
  if(!response.ok)throw Error(json.error||"The local archive request failed.");
  return json;
}
// Only selects a numeric candidate; no sentence is sent to the archive or grants approval.
function measuredMoveTarget(text,record){
  const partition=record?.partition;
  if(record?.revision!==2||record.exterior_locked!==true||!["x","y"].includes(partition?.axis)||
     !Number.isSafeInteger(partition.centerline_mm)||partition.centerline_mm<=0||partition.centerline_mm>100000)
    throw Error("Open the current saved revision 2 with one partition first.");
  const axis=partition.axis==="x"?"Y":"X";
  const guidance=`Specify P01, an exact distance with mm, cm or m, and the model axis: for example, Move the partition 80 mm along +${axis} or Move P01 to ${axis} 5070 mm. No compass directions.`;
  if(typeof text!=="string"||text.length>140||/[^\x20-\x7e]/.test(text))throw Error(guidance);
  const wording=text.trim().replace(/ +/g," ");
  const prefix="(?:(?:can|could|would) you )?(?:please )?(?:move|shift) (?:the partition|partition P01|P01) ";
  const amount="([0-9]{1,6})(?:\\.([0-9]{1,3}))? ?(mm|cm|m)";
  const relative=new RegExp("^"+prefix+"(?:by )?"+amount+" along ([+-])([XY])[.?]?$","i");
  const absolute=new RegExp("^"+prefix+"to ([XY]) "+amount+"[.?]?$","i");
  const r=relative.exec(wording),a=absolute.exec(wording);
  if(!r&&!a)throw Error(guidance);
  const stated=(r?r[5]:a[1]).toUpperCase();
  if(stated!==axis)throw Error(`P01 can move only along model ${axis}, perpendicular to its length. Nothing was saved.`);
  const [whole,decimal,unit]=(r?r.slice(1,4):a.slice(2,5));
  const thousandths=1000*Number(whole)+Number((decimal??"").padEnd(3,"0"));
  const scale={mm:1,cm:10,m:1000}[unit.toLowerCase()];
  const numerator=thousandths*scale;
  if(numerator%1000!==0||numerator===0)throw Error("Use a positive measurement that resolves to whole millimetres.");
  const mm=numerator/1000;
  const target=r?partition.centerline_mm+(r[4]==="+"?mm:-mm):mm;
  if(target<=0||target>100000||target===partition.centerline_mm)
    throw Error("Choose a different whole-millimetre centerline within the measured shell.");
  return target;
}
function measuredOptionTargets(text,record){
  const p=record?.partition;
  const axis=p?.axis==="x"?"y":p?.axis==="y"?"x":null;
  const valid=n=>Number.isSafeInteger(n)&&n>0&&n<=100000;
  const help="Use: Compare P01 at Y 5070 mm or Y 5150 mm. Use the same model axis and two whole-mm positions.";
  if(record?.revision!==2||record.exterior_locked!==true||!axis||!valid(p.centerline_mm))
    throw Error("Open the current saved revision 2 with one partition first.");
  if(typeof text!=="string"||text.length>110||/[^\x20-\x7e]/.test(text))throw Error(help);
  const match=/^compare P01 at ([XY]) ([0-9]{1,6}) mm (?:or|and) ([XY]) ([0-9]{1,6}) mm[.?]?$/i.exec(text.trim().replace(/ +/g," "));
  if(!match)throw Error(help);
  if(match[1].toLowerCase()!==axis||match[3].toLowerCase()!==axis)throw Error("Use model "+axis.toUpperCase()+" for both options, perpendicular to P01.");
  const centers=[Number(match[2]),Number(match[4])];
  if(!centers.every(valid)||centers[0]===centers[1]||centers.includes(p.centerline_mm))
    throw Error("Choose two different whole-mm positions, neither the current centerline.");
  return {revision:2,normal_axis:axis,centerlines_mm:centers};
}
// Shared plan in local model millimetres, projected with +Y upward. Never a drawn sheet.
function measuredOptionsPlan(base,options){
  const m=base?.measurements,p=base?.partition,origin=base?.source_origin_mm;
  const wrong=()=>{throw Error("The option footprints did not match the saved drawing. Neither option can be previewed.");};
  const valid=n=>Number.isSafeInteger(n)&&Math.abs(n)<=1000000000;
  const points=loop=>Array.isArray(loop)&&loop.length===6&&loop.every(v=>Array.isArray(v)&&v.length===2&&v.every(valid));
  if(base?.revision!==2||base.exterior_locked!==true||m?.units!=="mm"||
     m.outer_closed!==true||m.inner_closed!==true||!points(m.outer)||!points(m.inner)||
     !Array.isArray(origin)||origin.length!==2||!origin.every(valid)||
     !["x","y"].includes(p?.axis)||[p.start_mm,p.end_mm,p.centerline_mm,p.thickness_mm,p.height_mm]
       .some(n=>!valid(n)||n<=0)||p.end_mm<=p.start_mm||!valid(m.thickness)||m.thickness<=0||
     !Array.isArray(options)||options.length!==2)wrong();
  const [ox,oy]=origin;
  const xs=m.outer.map(q=>q[0]),ys=m.outer.map(q=>q[1]);
  const w=Math.max(...xs)-ox,d=Math.max(...ys)-oy;
  if(ox!==Math.min(...xs)||oy!==Math.min(...ys)||!(w>0&&d>0))wrong();
  const normalize=loop=>loop.map(([x,y])=>[x-ox,y-oy]);
  if(normalize(m.inner).some(([x,y])=>x<=0||x>=w||y<=0||y>=d))wrong();
  const polygon=loop=>loop.map(([x,y],i)=>(i?"L":"M")+x+" "+(-y)).join(" ")+" Z";
  const outline=[m.outer,m.inner].map(loop=>polygon(normalize(loop))).join(" ");
  const pad=Math.max(w,d)/20;
  const viewBox=[-pad,-d-pad,w+2*pad,d+2*pad].join(" ");
  const verifiedBox=(center,raw)=>{
    if(!valid(center)||center<=0)wrong();
    const low=center-p.thickness_mm/2,high=center+p.thickness_mm/2;
    const dims=p.axis==="x"?[p.start_mm,low,0,p.end_mm,high,p.height_mm]
                           :[low,p.start_mm,0,high,p.end_mm,p.height_mm];
    if(!Array.isArray(raw)||raw.length!==6||dims.some((n,i)=>n!==raw[i]))wrong();
    const [x,y,,X,Y]=dims;
    if(x<=0||y<=0||X>=w||Y>=d)wrong();
    return polygon([[x,y],[X,y],[X,Y],[x,Y]]);
  };
  const saved=verifiedBox(p.centerline_mm,base.change?.bounds_mm);
  const paths=options.map(o=>verifiedBox(o?.centerline_mm,o?.bounds_mm));
  return {w,d,wall:m.thickness,viewBox,outline,saved,paths};
}
function clearMoveOptions(){
  optionsEpoch++;moveOptions=null;
  el("move-options-result").hidden=true;
  el("move-option-a").textContent=el("move-option-b").textContent="";
  el("move-options-dimensions").textContent="";
  for(const key of ["a","b"]){
    el("move-option-"+key+"-plot").removeAttribute("viewBox");
    el("move-option-"+key+"-description").textContent="";
    for(const name of ["shell","saved","target"])el("move-option-"+key+"-"+name).removeAttribute("d");
  }
}
function showMoveOptions(result,payload,base){
  const x=result.options;
  if(result.kind!=="measured_l_move_options"||result.id!==projectId||result.revision!==2||
     !/^[a-f0-9]{64}$/.test(result.revision_sha256)||result.partition!=="P01"||
     result.normal_axis!==payload.normal_axis||result.current_centerline_mm!==base.partition.centerline_mm||
     result.exterior_locked!==true||result.committed!==false||"ticket" in result||!Array.isArray(x)||x.length!==2||
     !x.every((r,i)=>r?.centerline_mm===payload.centerlines_mm[i]&&
        r.delta_mm===r.centerline_mm-result.current_centerline_mm&&
        Array.isArray(r.bounds_mm)&&r.bounds_mm.length===6&&r.bounds_mm.every(n=>Number.isFinite(n)&&Math.abs(n)<=1000000)&&
        Number.isSafeInteger(r.added_mm3)&&r.added_mm3>0&&r.removed_mm3===r.added_mm3))
    throw Error("The options did not match this exact saved partition. Nothing was saved.");
  const plan=measuredOptionsPlan(base,x);
  const fmt=new Intl.NumberFormat(undefined);
  for(const [i,key] of ["a","b"].entries()){
    const o=x[i],delta=(o.delta_mm>0?"+":"")+fmt.format(o.delta_mm);
    el("move-option-"+key).textContent=`${key.toUpperCase()}: ${result.normal_axis.toUpperCase()} ${o.centerline_mm} mm · ${delta} mm from saved · ${fmt.format(o.added_mm3)} mm³ added and removed.`;
    const prefix="move-option-"+key+"-";
    el(prefix+"plot").setAttribute("viewBox",plan.viewBox);
    el(prefix+"shell").setAttribute("d",plan.outline);
    el(prefix+"saved").setAttribute("d",plan.saved);
    el(prefix+"target").setAttribute("d",plan.paths[i]);
    el(prefix+"description").textContent=`Locked ${plan.w} by ${plan.d} millimetre shell. Dashed footprint: saved P01 at ${result.current_centerline_mm} mm. Solid footprint: option ${key.toUpperCase()} at ${o.centerline_mm} mm on model ${result.normal_axis.toUpperCase()}.`;
  }
  el("move-options-dimensions").textContent=`Same locked shell in both views: ${fmt.format(plan.w)} × ${fmt.format(plan.d)} mm, ${fmt.format(plan.wall)} mm exterior walls.`;
  moveOptions={base,centers:[...payload.centerlines_mm]};
  el("move-options-result").hidden=false;
}
function controls(){
  const partitionEnabled=Boolean(sealed?.revision===1&&latest===1);
  const moveEnabled=Boolean(sealed?.revision===2&&latest===2);
  el("inputs").hidden=Boolean(project);
  el("saved-controls").hidden=!sealed;
  el("shell-confirm").hidden=!draftShell;
  el("partition-form").hidden=!partitionEnabled;
  el("move-form").hidden=!moveEnabled;
  const hosted=hostedActive();
  el("hosted-partial").hidden=!hosted;
  for(const id of ["hosted-file","hosted-inspect",...hostedIds,"hosted-review"])el(id).disabled=busy||!hosted;
  el("hosted-approve").disabled=busy||!hosted||!hostedReview;
  el("hosted-download").disabled=busy||!hosted||!hostedReview||!el("hosted-approve").checked;
  el("move-options").hidden=!moveEnabled;
  if(moveEnabled){
    const normal=sealed.partition.axis==="x"?"Y":"X";
    el("move-hint").textContent=`Move only along ${normal} from the saved ${sealed.partition.centerline_mm} mm centerline. P01 keeps its length, height and thickness. X and Y are model axes.`;
    const station=sealed.partition.centerline_mm, sign=station>99840?-1:1;
    el("move-options-example").textContent=`Example format: Compare P01 at ${normal} ${station+80*sign} mm or ${normal} ${station+160*sign} mm.`;
    el("move-example").textContent=`Example: Move the partition 80 mm along +${normal}. Use a signed model direction, not a compass heading, or enter an exact model coordinate.`;
  }
  el("commit-hint").textContent=draftPartition?.revision===2
    ?"Amber shows the proposed location. Only Save adds revision 3."
    :"Amber shows the proposed solid. Only Save adds revision 2.";
  el("partition-confirm").hidden=!draftPartition;
  const toggles=(list,condition)=>list.forEach(id=>{el(id).disabled=condition;});
  toggles(["sample","outer","inner","closed","height","thickness","slab","shell-review"],busy||Boolean(draftShell));
  toggles(["dxf-file","dxf-inspect","dxf-annotation-layer","dxf-annotation-check","dxf-outer","dxf-inner","dxf-height","dxf-slab","dxf-review","dxf-match-main","dxf-expected"],busy||Boolean(draftShell));
  toggles(["shell-create","shell-cancel"],busy||!draftShell);
  toggles(["partition-review","axis",...sizeFields],busy||!partitionEnabled||Boolean(draftPartition));
  toggles(["move-review","move-center","move-instruction","move-options-instruction","move-options-submit"],busy||!moveEnabled||Boolean(draftPartition));
  toggles(["preview-option-a","preview-option-b"],busy||!moveEnabled||Boolean(draftPartition)||!moveOptions);
  toggles(["partition-save","partition-cancel"],busy||!draftPartition);
  toggles(["show-r1","show-r2","show-r3","show-latest"],busy||Boolean(draftPartition));
  el("show-r2").hidden=latest<2;
  el("show-r3").hidden=latest<3;
  el("compare-r2-r3").hidden=latest!==3;
  el("compare-r2-r3").disabled=latest!==3||busy||Boolean(draftPartition);
  el("show-r3").setAttribute("aria-pressed",String(sealed?.revision===3));
  el("show-r1").setAttribute("aria-pressed",String(sealed?.revision===1));
  el("show-r2").setAttribute("aria-pressed",String(sealed?.revision===2));
}
let hostedSource=null,hostedReview=null,hostedEpoch=0;
const hostedIds=["hosted-first","hosted-second","hosted-height","hosted-door-height"];
const hostedFile=()=>el("hosted-file").files[0];
const hostedActive=()=>Boolean(sealed?.revision===1&&latest===1&&sealed.dxf_source&&!draftPartition);
function resetHosted(source=false){
  hostedEpoch++;
  hostedReview=null;
  el("hosted-result").hidden=true;
  el("hosted-approve").checked=false;
  el("hosted-summary").textContent=el("hosted-unresolved").textContent=el("hosted-status").textContent="";
  el("hosted-pieces").replaceChildren();
  for(const id of ["hosted-shell","hosted-gap"])el(id).removeAttribute(id==="hosted-shell"?"d":"width");
  if(source){
    hostedSource=null;
    el("hosted-picks").hidden=true;
    for(const id of hostedIds.slice(0,2))el(id).replaceChildren();
    for(const id of hostedIds.slice(2))el(id).value="";
  }
}
function hostedCurrent(epoch,base,file){
  return hostedActive()&&hostedEpoch===epoch&&sealed===base&&hostedFile()===file;
}
function hostedRoute(action){return project+"/hosted-partial/"+action;}
function hostedSay(message){el("hosted-status").textContent=message;}
function hostedRun(message,action){
  hostedSay(message);
  return run("",async()=>{try{await action();}catch(error){hostedSay(error.message);}});
}
function hostedPayload(source){
  const piece_indices=hostedIds.slice(0,2).map(id=>Number(el(id).value)).sort((a,b)=>a-b);
  const [height_mm,door_height_mm]=hostedIds.slice(2).map(id=>Number(el(id).value));
  if(piece_indices[0]===piece_indices[1]||piece_indices.some(i=>!source.rows.some(r=>r.index===i)))
    throw Error("Choose two different inspected source pieces.");
  if(![height_mm,door_height_mm].every(Number.isSafeInteger)||height_mm<1800||height_mm>6500||door_height_mm<1200||door_height_mm>=height_mm)
    throw Error("Enter whole-mm heights with the doorway lower than the wall.");
  return {revision:1,dxf_base64:source.bytes,piece_indices,height_mm,door_height_mm};
}
function hostedBounds(row){
  return Number.isSafeInteger(row?.index)&&row.index>0&&typeof row.layer==="string"&&Array.isArray(row.bounds_mm)&&
    row.bounds_mm.length===4&&row.bounds_mm.every(Number.isSafeInteger)&&row.bounds_mm[2]>row.bounds_mm[0]&&row.bounds_mm[3]>row.bounds_mm[1];
}
function hostedPlan(base,rows,part){
  const [ox,oy]=base.source_origin_mm;
  const polygon=points=>points.map(([x,y],i)=>(i?"L":"M")+(x-ox)+" "+(oy-y)).join(" ")+" Z";
  const {outer,inner}=base.measurements;
  const x=outer.map(p=>p[0]-ox),y=outer.map(p=>oy-p[1]);
  const w=Math.max(...x)-Math.min(...x),h=Math.max(...y)-Math.min(...y);
  const pad=Math.max(w,h)*.04;
  el("hosted-plan").setAttribute("viewBox",[Math.min(...x)-pad,Math.min(...y)-pad,w+2*pad,h+2*pad].join(" "));
  el("hosted-shell").setAttribute("d",polygon(outer)+" "+polygon(inner));
  const attrs=(node,a,b,A,B)=>{
    for(const [key,val] of Object.entries({x:a-ox,y:oy-B,width:A-a,height:B-b}))node.setAttribute(key,String(val));
  };
  rows.forEach(row=>{
    const node=document.createElementNS("http://www.w3.org/2000/svg","rect");
    attrs(node,...row.bounds_mm);
    node.setAttribute("vector-effect","non-scaling-stroke");
    el("hosted-pieces").append(node);
  });
  const [a,b]=rows.map(r=>r.bounds_mm).sort((l,r)=>l[part.axis==="x"?0:1]-r[part.axis==="x"?0:1]);
  if(part.axis==="x")attrs(el("hosted-gap"),a[2],a[1],b[0],a[3]);
  else attrs(el("hosted-gap"),a[0],a[3],a[2],b[1]);
}
el("hosted-file").onchange=()=>{resetHosted(true);controls();};
for(const id of hostedIds)el(id).oninput=()=>{resetHosted();controls();};
el("hosted-approve").onchange=controls;
el("hosted-inspect").onclick=()=>{
  if(!hostedActive()||busy)return;
  resetHosted(true);
  const base=sealed,file=hostedFile(),epoch=hostedEpoch;
  hostedRun("Reading exact source rectangles…",async()=>{
    const bytes=await localDxf(file);
    if(!hostedCurrent(epoch,base,file))return;
    const r=await call(hostedRoute("inspect"),{revision:1,dxf_base64:bytes});
    if(!hostedCurrent(epoch,base,file))return;
    if(r.kind!=="measured-l-hosted-evidence"||r.revision!==1||r.committed!==false||
       r.source_sha256!==base.dxf_source.source_sha256||!Array.isArray(r.rectangles)||!r.rectangles.every(hostedBounds)||
       new Set(r.rectangles.map(x=>x.index)).size!==r.rectangles.length)throw Error("The inspected rectangles do not match this sealed source.");
    if(r.rectangles.length<2)throw Error("The exact source does not contain two eligible wall rectangles.");
    hostedSource={file,base,bytes,rows:r.rectangles};
    for(const id of hostedIds.slice(0,2)){
      const menu=el(id);menu.append(new Option("Choose a source rectangle",""));
      for(const row of r.rectangles)menu.append(new Option("#"+row.index+" · "+row.layer+" · ["+row.bounds_mm.join(", ")+"] mm",String(row.index)));
    }
    el("hosted-picks").hidden=false;
    hostedSay(r.rectangles.length+" source rectangles listed. None has been classified as a wall.");
  });
};
el("hosted-review").onclick=()=>{
  if(!hostedActive()||!hostedSource||busy)return;
  resetHosted();
  const source=hostedSource,{base,file}=source,epoch=hostedEpoch;
  hostedRun("Verifying only the selected wall and gap…",async()=>{
    const payload=hostedPayload(source);
    const r=await call(hostedRoute("review"),payload);
    if(!hostedCurrent(epoch,base,file))return;
    const e=r.evidence,p=e?.native_partition,d=p?.doorway,t=r.ticket;
    const selected=payload.piece_indices.map(i=>source.rows.find(row=>row.index===i));
    const unresolved=source.rows.filter(row=>!payload.piece_indices.includes(row.index)).map(r=>r.index).sort((a,b)=>a-b);
    if(r.kind!=="measured-l-hosted-review"||r.revision!==1||r.committed!==false||
       e?.profile!=="measured-l-hosted-doorway-preview-v1"||e.partial!==true||e.reviewed_source_sha256!==base.dxf_source.source_sha256||
       JSON.stringify(e.source_origin_mm)!==JSON.stringify(base.source_origin_mm)||
       !Array.isArray(e.selected_pieces)||e.selected_pieces.length!==2||e.selected_pieces.some((row,i)=>!hostedBounds(row)||
         row.index!==selected[i].index||row.layer!==selected[i].layer||JSON.stringify(row.bounds_mm)!==JSON.stringify(selected[i].bounds_mm))||
       JSON.stringify(e.unresolved_rectangle_indices)!==JSON.stringify(unresolved)||!["x","y"].includes(p?.axis)||
       p.height!==payload.height_mm||d?.height!==payload.door_height_mm||!Number.isSafeInteger(d.width)||d.width<1||
       !/^[0-9a-f]{32}$/.test(t?.nonce)||!/^[0-9a-f]{64}$/.test(t?.signature))throw Error("The review receipt does not match the selected source evidence.");
    hostedPlan(base,selected,p);
    el("hosted-summary").textContent=`Source pieces #${selected[0].index} and #${selected[1].index} · ${p.axis.toUpperCase()} wall · ${p.height} mm high · opening ${d.width} × ${d.height} mm (width × height).`;
    el("hosted-unresolved").textContent=unresolved.length?"Unresolved and not exported: source rectangles "+unresolved.map(i=>"#"+i).join(", ")+".":"No other source rectangles were listed.";
    hostedReview={source,payload,ticket:t};
    el("hosted-result").hidden=false;
    hostedSay("Review only. The saved shell is unchanged.");
  });
};
el("hosted-download").onclick=()=>{
  if(!hostedActive()||!hostedReview||!el("hosted-approve").checked||busy)return;
  const {source,payload,ticket}=hostedReview,{base,file}=source;
  const accepted=el("hosted-approve").checked;
  resetHosted();
  const epoch=hostedEpoch;
  hostedRun("Rechecking and opening the native STEP…",async()=>{
    if(!accepted||JSON.stringify(hostedPayload(source))!==JSON.stringify(payload)||!hostedCurrent(epoch,base,file))
      throw Error("The source or selection changed. Review again.");
    const response=await fetch(api+hostedRoute("step"),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({...payload,ticket})});
    if(!response.ok){const r=await response.json();throw Error(r.error||"The partial STEP request failed.");}
    if(response.headers.get("Content-Type")!=="application/step")throw Error("The download is not a native STEP.");
    const blob=await response.blob();
    if(!hostedCurrent(epoch,base,file))return;
    if(!(await blob.slice(0,16).text()).startsWith("ISO-10303-21;"))throw Error("The returned file is not a native STEP.");
    if(!hostedCurrent(epoch,base,file))return;
    const download=URL.createObjectURL(blob),a=document.createElement("a");
    a.href=download;a.download="measured-l-partial-hosted-preview.step";
    document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(download),30000);
    hostedSay("Partial native STEP downloaded. No revision was saved.");
  });
};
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
  const p=record?.dxf_source;
  el("dxf-provenance").hidden=!p;
  el("dxf-provenance").textContent=p
    ?`Source units: ${p.source_length_unit} · Outer #${p.outer.index} (${p.outer.layer}) · Inner #${p.inner.index} (${p.inner.layer}).`:"";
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
function clearDxfInspection(){
  inspectedFile=inspectedDigest=inspectedMatch=null;
  el("dxf-form").hidden=true;
  el("dxf-status").textContent="";
  for(const id of ["dxf-outer","dxf-inner"])el(id).replaceChildren();
}
function selectedDxf(){return el("dxf-file").files[0];}
async function localDxf(file){
  if(!file||!file.size||file.size>1048576)throw Error("Choose one ASCII DXF up to 1 MiB.");
  const bytes=new Uint8Array(await file.arrayBuffer());
  let plain="";
  for(let i=0;i<bytes.length;i+=8192)plain+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(plain);
}
function expectedHandoff(){
  if(!el("dxf-match-main").checked)return null;
  const raw=el("dxf-expected").value.trim();
  if(!/^(?:[a-f0-9]{64}|[a-f0-9]{8}(?: [a-f0-9]{8}){7})$/i.test(raw))
    throw Error("Paste the complete SHA-256 from Archi before inspecting.");
  return raw.replace(/ /g,"").toLowerCase();
}
function syncHandoff(){
  const enabled=el("dxf-match-main").checked;
  el("dxf-expected-row").hidden=!enabled;
  el("dxf-match-guidance").hidden=!enabled;
  if(!enabled)el("dxf-expected").value="";
  clearDxfInspection();clearDxfAnnotation();
}
el("dxf-match-main").onchange=syncHandoff;
el("dxf-expected").oninput=()=>{clearDxfInspection();clearDxfAnnotation();};
const clearDxfAnnotation=()=>{el("dxf-annotation-status").textContent="";};
el("dxf-file").onchange=()=>{clearDxfInspection();clearDxfAnnotation();};
el("dxf-annotation-layer").oninput=clearDxfAnnotation;
el("dxf-annotation-check").onclick=()=>{
  if(project||draftShell||busy)return;
  run("Checking one annotation layer without geometry changes…",async()=>{
    clearDxfInspection();clearDxfAnnotation();
    const expected=expectedHandoff(),file=selectedDxf(),layer=el("dxf-annotation-layer").value;
    const r=await call("/check-dxf-annotation-layer",{dxf_base64:await localDxf(file),annotation_layer:layer});
    if(file!==selectedDxf()||expected!==expectedHandoff()||layer!==el("dxf-annotation-layer").value)
      throw Error("Drawing, layer or fingerprint changed. Check again.");
    if(r.kind!=="measured-l-annotation-layer-evidence"||r.committed!==false||r.geometry_review_available!==false||
       !/^[a-f0-9]{64}$/.test(r.original_sha256)||!/^[a-f0-9]{64}$/.test(r.inventory_sha256)||
       !Number.isSafeInteger(r.annotation_count)||r.annotation_count<1||!Number.isSafeInteger(r.linework_count)||r.linework_count<1||
       r.inventory?.layer!==layer||(expected&&expected!==r.original_sha256))throw Error("Annotation evidence does not match the selected drawing.");
    el("dxf-annotation-status").textContent=`${r.annotation_count} plain TEXT record(s) on ${layer} · ${r.linework_count} linework entities · Source units: ${r.source_length_unit}. Original SHA-256: ${r.original_sha256}. Inventory SHA-256: ${r.inventory_sha256}. No model or derived file created.`;
    say("Annotation inventory only. A separately exported geometry-only DXF is required for modeling.");
  });
};
el("dxf-inspect").onclick=()=>{
  if(project||draftShell)return;
  run("Inspecting the selected local DXF…",async()=>{
    clearDxfInspection();
    const expected=expectedHandoff(),file=selectedDxf(),dxf_base64=await localDxf(file);
    const r=await call("/inspect-dxf",{dxf_base64});
    if(file!==selectedDxf()||expected!==expectedHandoff())throw Error("Drawing or fingerprint changed. Inspect the selected file again.");
    el("dxf-status").textContent=`${r.dxf_version} · Source units: ${r.source_length_unit} · ${r.contours.length} eligible contours`+
      (r.ambiguous_contours?` · ${r.ambiguous_contours} duplicate contours excluded`:"");
    if(!/^[a-f0-9]{64}$/.test(r.source_sha256))throw Error("File check unavailable. Inspect the drawing again.");
    if(expected&&expected!==r.source_sha256){
      el("dxf-status").textContent+=" · Original file fingerprint does not match.";
      throw Error("Select the same original DXF you inspected in Archi. No review was opened.");
    }
    if(r.contours.length<2){say("This drawing does not provide two individually selectable L contours.");return;}
    for(const id of ["dxf-outer","dxf-inner"]){
      const select=el(id);
      select.append(new Option("Choose explicitly",""));
      for(const row of r.contours){
        const xs=row.points_mm.map(p=>p[0]),ys=row.points_mm.map(p=>p[1]);
        select.append(new Option(`#${row.index} · ${row.layer} · ${Math.max(...xs)-Math.min(...xs)} × ${Math.max(...ys)-Math.min(...ys)} mm`,String(row.index)));
      }
    }
    if(expected)el("dxf-status").textContent+=" · Original file matched";
    el("dxf-status").textContent+=" · File SHA-256: "+r.source_sha256.match(/.{8}/g).join(" ");
    inspectedFile=file;inspectedDigest=r.source_sha256;inspectedMatch=expected;
    el("dxf-form").hidden=false;
    say("Choose the outer and inner contour, then review. Nothing was saved.");
  });
};
el("dxf-form").onsubmit=event=>{
  event.preventDefault();
  if(project||draftShell||!inspectedFile)return;
  run("Checking exact selected contours…",async()=>{
    const file=selectedDxf();
    if(file!==inspectedFile||expectedHandoff()!==inspectedMatch)throw Error("Drawing or fingerprint changed. Inspect the selected file again.");
    const dxf={dxf_base64:await localDxf(file),outer_index:Number(el("dxf-outer").value),
      inner_index:Number(el("dxf-inner").value),height:Number(el("dxf-height").value),slab:Number(el("dxf-slab").value)};
    const r=await call("/review-dxf",dxf);
    let currentMatch;
    try{currentMatch=expectedHandoff();}catch{currentMatch=undefined;}
    if(r.review?.dxf_source?.source_sha256!==inspectedDigest||file!==selectedDxf()||currentMatch!==inspectedMatch){
      if(r.ticket)await call("/cancel",{dxf,ticket:r.ticket});
      clearDxfInspection();
      throw Error("Drawing changed. Inspect the selected file again.");
    }
    if(r.review.revision!==1||r.review.exterior_locked!==true||!r.ticket)throw Error("This is not a verified shell preview.");
    draftShell={dxf,ticket:r.ticket};
    draw(r.review,true);say("Review only. Nothing was saved.");
  });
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
    let currentMatch;
    try{currentMatch=expectedHandoff();}catch{currentMatch=undefined;}
    if(draftShell.dxf&&(selectedDxf()!==inspectedFile||currentMatch!==inspectedMatch||
       await localDxf(selectedDxf())!==draftShell.dxf.dxf_base64)){
      await call("/cancel",draftShell);
      draftShell=null;clearDxfInspection();draw(null);
      throw Error("Drawing changed. Inspect the selected file again.");
    }
    const saved=await call("/create",draftShell);
    if(saved.revision!==1||saved.exterior_locked!==true||!/^[0-9a-f]{32}$/.test(saved.id))throw Error("This is not a sealed project.");
    location.assign(workspace+"/p/"+saved.id);
  });
};
async function view(revision){
  resetHosted(true);
  clearMoveComparison();
  clearMoveOptions();
  const log=await call(project+"/history");
  if(log.id!==projectId||![1,2,3].includes(log.current_revision))throw Error("Unexpected saved history.");
  latest=log.current_revision;
  const n=revision??latest;
  const record=await call(project+"/r/"+n+"/model");
  if(record.revision!==n||record.id!==projectId||record.exterior_locked!==true)throw Error("The saved version no longer matches this project.");
  sealed=record;
  if(n===2){el("move-center").value="";el("move-instruction").value="";el("move-options-instruction").value="";}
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
function clearMoveComparison(){
  el("l-move-comparison").hidden=true;
  for(const id of ["l-compare-whole","l-compare-detail"])el(id).replaceChildren();
}
function presentMoveComparison(r){
  const {before,added,removed,plane}=r;
  const parts={before,removed,added};
  const good=n=>Number.isFinite(n)&&n>0;
  if(r.kind!=="measured_l_r2_r3_cut"||r.id!==projectId||r.exterior_locked_both!==true||
    r.from_revision!==2||r.to_revision!==3||r.committed!==false||r.units!=="mm2"||
    r.method!=="occt_xy_section_occupancy_difference"||r.layer!=="interior_partition_p01"||
    plane?.axis!=="z"||plane.coordinate_mm!==500||plane.u_world_axis!=="x"||plane.v_world_axis!=="y"||
    !["x","y"].includes(r.normal_axis)||r.volume_units!=="mm3"||
    ![r.from_centerline_mm,r.to_centerline_mm,r.added_volume_mm3,r.removed_volume_mm3].every(good)||
    r.from_centerline_mm===r.to_centerline_mm||
    !Object.values(parts).every(row=>good(row?.area_mm2)&&Array.isArray(row.regions)&&row.regions.length>0&&row.regions.length<=128))
    throw Error("The measured comparison does not match the sealed revisions.");
  const all=[Infinity,Infinity,-Infinity,-Infinity], changed=[...all];
  const ns="http://www.w3.org/2000/svg";
  const paths=[];
  function track(box,x,y){box[0]=Math.min(box[0],x);box[1]=Math.min(box[1],y);box[2]=Math.max(box[2],x);box[3]=Math.max(box[3],y);}
  for(const [name,row] of Object.entries(parts)){
    let count=0;
    for(const region of row.regions){
      if(!Array.isArray(region.loops_mm)||!region.loops_mm.length||!good(region.area_mm2))
        throw Error("The saved cut has an invalid region.");
      const d=region.loops_mm.map(loop=>{
        count+=Array.isArray(loop)?loop.length:0;
        if(!Array.isArray(loop)||loop.length<4||count>8192||!loop.every(p=>Array.isArray(p)&&p.length===2&&
          p.every(n=>Number.isFinite(n)&&Math.abs(n)<1e6))||loop[0][0]!==loop.at(-1)[0]||loop[0][1]!==loop.at(-1)[1])
          throw Error("The saved cut paths were not closed, verified linework.");
        for(const [x,y] of loop){track(all,x,-y);if(name!=="before")track(changed,x,-y);}
        return "M "+loop.map(([x,y])=>x+" "+(-y)).join(" L ")+" Z";
      }).join(" ");
      const path=document.createElementNS(ns,"path");
      path.setAttribute("d",d);path.setAttribute("fill-rule","evenodd");path.dataset.part=name;
      path.setAttribute("vector-effect","non-scaling-stroke");paths.push(path);
    }
  }
  function drawCut(id,bounds){
    const [x,y,X,Y]=bounds,w=X-x,h=Y-y,pad=Math.max(w,h)*.08;
    const svg=el(id);
    svg.setAttribute("viewBox",[x-pad,y-pad,w+2*pad,h+2*pad].join(" "));
    svg.replaceChildren(...paths.map(p=>p.cloneNode(true)));
  }
  drawCut("l-compare-whole",all);
  drawCut("l-compare-detail",changed);
  const fmt=new Intl.NumberFormat(undefined,{maximumFractionDigits:9});
  el("l-move-centers").textContent=`P01 ${r.normal_axis.toUpperCase()} centerline: r2 ${fmt.format(r.from_centerline_mm)} mm → r3 ${fmt.format(r.to_centerline_mm)} mm. Exterior locked in both.`;
  el("l-move-cut-area").textContent=`Horizontal cut at Z = 500 mm: added ${fmt.format(added.area_mm2/1e6)} m²; removed ${fmt.format(removed.area_mm2/1e6)} m².`;
  el("l-move-native-volume").textContent=`Native solid volume: added ${fmt.format(r.added_volume_mm3/1e9)} m³; removed ${fmt.format(r.removed_volume_mm3/1e9)} m³.`;
  el("l-move-comparison").hidden=false;
}
el("compare-r2-r3").onclick=()=>{
  if(!sealed||latest!==3||draftPartition)return;
  clearMoveComparison();
  run("Reading both sealed STEP revisions…",async()=>{
    presentMoveComparison(await call(project+"/r2-r3-cut"));
    say("Read-only comparison of the saved revisions. Nothing changed.");
  });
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
async function previewMeasuredMove(centerline_mm,fromAlternative=false){
  const payload={revision:2,centerline_mm},r=await call(project+"/interior/propose",payload);
  if(r.kind!=="measured_l_partition_move_review"||r.id!==projectId||r.revision!==2||r.committed!==false||
     !r.ticket||r.review?.revision!==3||r.review.exterior_locked!==true||r.review.partition?.centerline_mm!==centerline_mm)
    throw Error("The move preview does not match this saved partition.");
  draftPartition={...payload,ticket:r.ticket};
  alternativeDraft=fromAlternative;
  draw(r.review,true);
  say("Move preview. Nothing was saved.");
}
el("move-form").onsubmit=event=>{
  event.preventDefault();
  if(sealed?.revision!==2||latest!==2||draftPartition)return;
  clearMoveOptions();
  run("Checking the normal-axis move…",async()=>{
    const numeric=el("move-center").value,instruction=el("move-instruction").value;
    if(Boolean(numeric)===Boolean(instruction.trim()))
      throw Error("Enter either one new centerline or one move sentence, not both.");
    await previewMeasuredMove(numeric?Number(numeric):measuredMoveTarget(instruction,sealed));
  });
};
el("move-options-instruction").oninput=clearMoveOptions;
el("move-options-form").onsubmit=event=>{
  event.preventDefault();
  if(sealed?.revision!==2||latest!==2||draftPartition||busy)return;
  clearMoveOptions();
  const base=sealed,epoch=optionsEpoch;
  run("Checking both exact positions against saved revision 2…",async()=>{
    const payload=measuredOptionTargets(el("move-options-instruction").value,base);
    const result=await call(project+"/interior/compare-options",payload);
    if(sealed!==base||latest!==2||optionsEpoch!==epoch||draftPartition)return;
    showMoveOptions(result,payload,base);
    say("Both positions checked against the saved partition. Choose one to preview. Nothing was saved.");
  });
};
for(const [i,key] of ["a","b"].entries())el("preview-option-"+key).onclick=()=>{
  if(!moveOptions||moveOptions.base!==sealed||latest!==2||draftPartition||busy)return;
  const target=moveOptions.centers[i];
  clearMoveOptions();
  run("Preparing a fresh preview for the selected option…",()=>previewMeasuredMove(target,true));
};
async function handleAlternativeInterruption(error){
  if(!alternativeDraft)throw error;
  alternativeDraft=false;draftPartition=null;clearMoveOptions();draw(sealed);
  try{await view();}catch{/* Keep Save unavailable even if reload also fails. */}
  throw Error("The selected review is no longer active. Check the latest revision before trying again.");
}
el("partition-cancel").onclick=()=>{
  if(!draftPartition)return;
  run("",async()=>{
    try{await call(project+"/interior/cancel",draftPartition);}
    catch(error){return handleAlternativeInterruption(error);}
    alternativeDraft=false;draftPartition=null; draw(sealed);
    say("Partition preview canceled. Nothing was saved.");
  });
};
el("partition-save").onclick=()=>{
  if(!draftPartition)return;
  run("Saving one partition revision…",async()=>{
    const next=draftPartition.revision+1;
    try{
      const result=await call(project+"/interior/apply",draftPartition);
      if(result.id!==projectId||result.revision!==next||!result.exterior_locked)throw Error("The new revision does not match the review.");
    }catch(error){return handleAlternativeInterruption(error);}
    alternativeDraft=false;draftPartition=null;
    await view(next);
    say(`Revision ${next} saved. The exterior and earlier sealed revisions are unchanged.`);
  });
};
controls();
if(project)run("Opening the sealed project…",async()=>{await view();say("Opened the saved project.");});
