"use strict";
const $ = id => document.getElementById(id);
const canvas = $("geometry");
const ctx=(()=>{
  try{return canvas.getContext("2d");}catch{return null;}
})();
if(!ctx){
  canvas.hidden=true;
  for(const id of ["view-iso","view-plan","view-front","empty-view"])$(id).hidden=true;
  $("solid-view").querySelector(".viewport-footer").hidden=true;
  $("measure-guide").textContent="Choose two points by their exact coordinates below.";
  $("model-unavailable").hidden=false;
}
const INITIAL_AZIMUTH=-0.64, INITIAL_ELEVATION=0.61;
const WALLS=["north","east","south","west"], FORMAT_FALLBACK=["step","glb","pdf"];
let project=null, meshes=[], azimuth=INITIAL_AZIMUTH, elevation=INITIAL_ELEVATION, fitFrameElevation=false, frameFocus=null, busy=false;
let sourceTitle="", layerData=[], visibility=new Map(), layerElements=new Map();
let chatCompareAnswer=null, chatCompareOpening=false;
let pdfWidthReview=null, pdfWidthEpoch=0;
let selectedLayer=null, isolatedLayer=null, preIsolate=null;
let chatRecovery=null,busyEpoch=0;
let reviewedBrief=null, reviewedChat=null, chatSerial=0, savedChangeSummaries=new Map(), showProposedGeometry=false;
let courtyardReview=null;
let snapshotReview=null,snapshotEpoch=0,separateSourceMode="snapshot";
let underlayReview=null,underlayEpoch=0;
let restoreReview=null,restoreEpoch=0;
let chatProposalSerial=0,entryClarification=null,courtOptions=null,roomLinkChoice=null,interiorPositionOptions=null;
let focusedContentsSheet=null;
let viewerMode="model", sheetCatalog=[], activeSheet="A101", sheetSeq=0, sheetZoom=100, orthogonalProject=null, returnInspector="layers";
const exportScope=$("export-scope");
const defaultExportDetails=$("export-details-text").textContent;
function layerId(mesh){return mesh.layer||mesh.name;}
function isPartitionLayer(id){return id.startsWith("partition_");}
function isFrameLayer(id){return id.startsWith("assembly_");}
function isGlazingLayer(id){return /^glazing_w[0-9]{1,4}_p[12][123]$/.test(id);}
const ROOF_WINGS=["south","east","north","west"];
function isRoomRoofLayer(id){return ROOF_WINGS.some(side=>id==="roof_"+side);}
function hasFrames(view=project){return Boolean(view?.model?.window_assemblies?.length);}
function courtyardGraph(view=project){return view?.model?.schema==="courtyard-ring-v1"?view.model:null;}
function courtyardCanEdit(view=project){return Boolean(courtyardGraph(view)&&view.project_features?.courtyard_entry_edit);}
function courtyardHasSheets(view=project){return Boolean(courtyardGraph(view)&&view.project_features?.drawings&&view.export_formats?.includes("drawing-set"));}
function courtyardEntryReview(){return reviewedChat?.operation?.type==="courtyard_entry_relocate"?reviewedChat.preview:null;}
function courtyardWindowReview(){return reviewedChat?.operation?.type==="courtyard_window_add"?reviewedChat.preview:null;}
function courtyardBatchReview(){return reviewedChat?.operation?.type==="courtyard_entry_window_batch"?reviewedChat.preview:null;}
function courtyardFrameReview(){return reviewedChat?.operation?.type==="courtyard_window_frame_apply"?reviewedChat.preview:null;}
function courtyardGroupReview(){return reviewedChat?.operation?.type==="courtyard_window_group_move"?reviewedChat.preview:null;}
function courtyardGlazingReview(){return reviewedChat?.operation?.type==="courtyard_window_glaze"?reviewedChat.preview:null;}
function courtyardRoofReview(){return reviewedChat?.operation?.type==="courtyard_room_roof_apply"?reviewedChat.preview:null;}
function courtyardWidthReview(){return reviewedChat?.operation?.type==="courtyard_window_width"?reviewedChat.preview:null;}
function courtyardResizeReview(){return reviewedChat?.operation?.type==="courtyard_court_resize"?reviewedChat.preview:null;}
function courtyardRoomLinkReview(){return reviewedChat?.operation?.type==="courtyard_room_link_add"?reviewedChat.preview:null;}
function roomLinkNames(model,link){return link.nodes.map(id=>model.rooms.find(room=>room.id===id)?.name||id).join(" and ");}
function courtyardScreenReview(){return ["courtyard_interior_screen_add","courtyard_interior_passage_move"].includes(reviewedChat?.operation?.type)?reviewedChat.preview:null;}
function courtyardPlanReview(){return courtyardEntryReview()||courtyardWindowReview()||courtyardBatchReview()||courtyardFrameReview()||courtyardGroupReview()||courtyardGlazingReview()||courtyardRoofReview()||courtyardWidthReview()||courtyardScreenReview()||courtyardResizeReview()||courtyardRoomLinkReview();}
function courtyardWindowCapacity(view=project){const cap=view?.project_features?.courtyard_window_capacity;return [2,4].includes(cap)?cap:1;}
function multiFacadeWindows(view=project){return courtyardWindowCapacity(view)===4&&view?.project_features?.courtyard_window_per_host_capacity===2;}
function canAddCourtyardWindow(view=project){return Boolean(view?.project_features?.courtyard_window_add&&(view.model?.windows?.length||0)<courtyardWindowCapacity(view));}
function courtyardFrameTargets(view=project){return view?.project_features?.courtyard_frame_apply&&!hasFrames(view)?(view.model?.windows||[]):[];}
function courtyardWindowPairs(view=project){
  if(!courtyardGraph(view)||!view.project_features?.courtyard_window_group_move)return [];
  return ["north","east","south","west"].map(side=>({side,host:"outside_"+side,windows:(view.model.windows||[]).filter(w=>w.host==="outside_"+side)}))
    .filter(pair=>pair.windows.length===2);
}
function canMoveCourtyardGroup(view=project){return courtyardWindowPairs(view).length>0;}
function courtyardGlazingTarget(view=project){return view?.project_features?.courtyard_window_glaze&&!view.model?.glazing?.length?view.model?.window_assemblies?.[0]?.opening:null;}
function canApplyRoomRoof(view=project){return Boolean(courtyardGraph(view)&&view.project_features?.courtyard_room_roof_apply&&!view.model.room_roof);}
function hasCourtyardLayerLocks(view=project){return Boolean(courtyardGraph(view)&&view.project_features?.layer_locks&&Array.isArray(view.layer_lock_targets));}
function canTweakCourtWidth(view=project){return Boolean(courtyardGraph(view)&&view.project_features?.courtyard_window_width&&view.model.windows?.length);}
function canAddCourtScreen(view=project){return Boolean(courtyardGraph(view)&&view.project_features?.courtyard_interior_screen&&!view.model.interior_screen);}
function courtScreenRoom(graph,screen){return graph?.rooms?.find(room=>room.id===screen?.room)?.name||screen?.room?.replace(/^room_/,"")||"Room";}
function wallSide(id){return /^outside_(north|east|south|west)$/.exec(id)?.[1];}
const savedNorthSplit=(view=project)=>view?.profile==="saved-north-split";
const savedWestSplit=(view=project)=>view?.profile==="saved-west-split";
const savedSixRoom=(view=project)=>view?.profile==="saved-six-room-composite";
const savedSplitView=(view=project)=>savedNorthSplit(view)||savedWestSplit(view)||savedSixRoom(view);
function modelDimensions(m){const d=(m.input||m.source_input)?.dimensions_mm;return d?{length:d.length,depth:d.depth,height:d.wall_height,slab:d.slab}:m;}
function layerLabel(id){return layerData.find(l=>l.id===id)?.label||(isPartitionLayer(id)?"Partition "+id.slice(10).toUpperCase():
  isFrameLayer(id)?"Timber grid "+id.slice(9).toUpperCase():id);}
function proposalMeshes(preview=reviewedChat?.preview){
  const records=Array.isArray(preview?.meshes)&&preview.meshes.length?preview.meshes:preview?.mesh?[preview.mesh]:[];
  return new Map(records.filter(m=>m&&typeof layerId(m)==="string"&&Array.isArray(m.vertices)&&Array.isArray(m.triangles))
    .map(m=>[layerId(m),m]));
}
function spanningShiftReview(result,view){
  const o=result.operation,p=result.preview,parts=view.model.partitions||[];
  const host=parts.find(row=>row.id===o.partition_id),branch=parts.find(row=>row.id===o.branch_id);
  const layers=proposalMeshes(p),delta=o.delta_mm,edge=o.branch_endpoint;
  const layer=id=>"partition_"+id.toLowerCase();
  if(result.id!==view.id||result.revision!==view.revision||result.committed!==false||
      view.policy?.exterior_locked!==true||o.origin!=="chat"||!(/^[a-f0-9]{64}$/).test(result.proposal_token)||
      host?.topology!=="spanning"||branch?.topology!=="branch"||branch.host!==host.id||
      !host.doorway||!branch.doorway||host.doorway.id!==o.opening||branch.doorway.id!==o.branch_opening||
      !Number.isInteger(delta)||!delta||!["x","y"].includes(o.shift_axis)||o.shift_axis!==branch.axis||host.axis===branch.axis||
      !["start","end"].includes(edge)||host.centerline!==o.from_mm||o.to_mm!==host.centerline+delta||
      branch[edge]!==o.branch_from_mm||o.branch_to_mm!==branch[edge]+delta||
      p?.base_revision!==view.revision||p.units!=="mm"||p.meshes?.length!==2||layers.size!==2||
      ![host,branch].every(part=>{
        const mesh=layers.get(layer(part.id));return mesh?.vertices.length&&mesh.triangles.length;
      }))throw Error("This two-partition preview does not match the saved model. Preview again.");
  const direction=o.shift_axis==="y"?(delta>0?"north":"south"):(delta>0?"east":"west");
  const resized=(edge==="start"?-delta:delta)>0?"lengthens":"shortens";
  const mm=distance=>editMmFormat.format(distance)+" mm";
  return {
    title:`Move ${host.id} ${mm(Math.abs(delta))} ${direction} with doorway ${o.opening}.`,
    detail:`${branch.id} ${resized} by ${mm(Math.abs(delta))} to stay connected. Doorway ${o.branch_opening} stays in place. The exterior stays locked and unchanged.`
  };
}

function v4DoorPairReview(result,view){
  const o=result.operation,p=result.preview,parts=view.model.partitions||[];
  const repeat=["v4_door_offset","v4_door_recenter"].includes(o.type);
  const centered=["v4_door_center","v4_door_recenter"].includes(o.type), count=centered||repeat?1:2;
  const hash=v=>typeof v==="string"&&/^[0-9a-f]{64}$/.test(v);
  const reject=()=>{throw Error(centered?"The midpoint does not match the saved partition. Preview again.":repeat?"This doorway move does not match the active revision. Preview again.":"This doorway pair does not match the saved model. Preview again.");};
  if(repeat&&(!Number.isSafeInteger(view.revision)||view.revision<7||view.revision>=15||
     !(view.revision===7?["v4_door_center"]:["v4_door_recenter","v4_door_offset","design_context_update"]).includes(view.operation?.type)))reject();
  if(!repeat&&centered&&(view.revision!==6||view.operation?.type!=="v4_door_pair"))reject();
  if(result.id!==view.id||view.policy?.exterior_locked!==true||result.committed!==false||
     result.revision!==view.revision||o.base_revision!==view.revision||o.origin!=="chat"||o.schema!==1||
     ![result.proposal_token,o.base_sha256,o.request_sha256].every(hash)||
     p?.units!=="mm"||p.base_revision!==view.revision||
     ![o.steps,p.meshes,p.changes].every(a=>Array.isArray(a)&&a.length===count)||
     new Set(o.steps.map(s=>s?.opening)).size!==count||new Set(o.steps.map(s=>s?.partition_id)).size!==count)reject();
  const layers=proposalMeshes(p);
  return o.steps.map((s,i)=>{
    const part=parts.find(row=>row.id===s?.partition_id),mesh=p.meshes[i];
    if(!part?.doorway||part.doorway.id!==s.opening||part.axis!==s.axis||!["x","y"].includes(s.axis)||
       !Number.isFinite(part.centerline)||!Number.isFinite(part.doorway.width)||part.doorway.width<=0||
       part.doorway.center!==s.from_mm||![s.from_mm,s.to_mm,s.delta_mm].every(Number.isSafeInteger)||
       !s.delta_mm||s.from_mm+s.delta_mm!==s.to_mm||!p.changes[i]||
       !mesh?.vertices?.length||!mesh.triangles?.length||layers.get("partition_"+part.id.toLowerCase())!==mesh)reject();
    if(count===1&&((centered&&s.to_mm!==(part.start+part.end)/2)||Math.abs(s.delta_mm)>5000||
        p.changes[i].layer!==mesh.layer||p.changes[i].status!=="modified"))reject();
    const dir=s.axis==="x"?(s.delta_mm>0?"east":"west"):(s.delta_mm>0?"north":"south");
    return `${i+1}. ${s.opening} on ${part.id}: ${Math.abs(s.delta_mm)} mm ${dir} · ${s.axis.toUpperCase()} ${s.from_mm} → ${s.to_mm} mm`;
  });
}
// Top-only annotations: the intact lintel otherwise obscures the opening below.
function v4DoorPairMarks(review,view,proposed){
  if(!["v4_door_pair","v4_door_center","v4_door_offset","v4_door_recenter"].includes(review?.operation?.type)||review.id!==view?.id||review.revision!==view.revision)return [];
  return review.operation.steps.map(step=>{
    const wall=view.model.partitions.find(p=>p.id===step.partition_id);
    const center=proposed?step.to_mm:wall.doorway.center,half=wall.doorway.width/2;
    const point=n=>wall.axis==="x"?[n,wall.centerline,0]:[wall.centerline,n,0];
    return {layer:"partition_"+wall.id.toLowerCase(),a:point(center-half),b:point(center+half),mid:point(center)};
  });
}
function drawV4DoorPairMarks(projectPoint){
  if(azimuth!==0||elevation!==Math.PI/2||!["v4_door_pair","v4_door_center","v4_door_offset","v4_door_recenter"].includes(reviewedChat?.operation.type))return;
  ctx.save();
  for(const mark of v4DoorPairMarks(reviewedChat,project,showProposedGeometry)){
    if(!showProposedGeometry&&!visibility.get(mark.layer))continue;
    const [x,y]=projectPoint(mark.mid);
    ctx.beginPath();ctx.moveTo(...projectPoint(mark.a).slice(0,2));ctx.lineTo(...projectPoint(mark.b).slice(0,2));
    ctx.strokeStyle="#fff";ctx.lineWidth=11;ctx.stroke();
    ctx.strokeStyle="#174d58";ctx.lineWidth=7;ctx.stroke();
    ctx.beginPath();ctx.arc(x,y,8,0,Math.PI*2);
    ctx.fillStyle="#00786d";ctx.fill();
    ctx.strokeStyle="#fff";ctx.lineWidth=2;ctx.stroke();
  }
  ctx.restore();
}
function faceAssemblyWall(wall){
  const direction={south:0,east:-Math.PI/2,north:Math.PI,west:Math.PI/2}[wall];
  if(direction!==undefined){azimuth=direction;elevation=0;manualCamera();fitFrameElevation=true;}
}
function shownLayers(){return layerData.filter(l=>visibility.get(l.id)).map(l=>l.id);}
function cameraPreset(id,a,e){
  azimuth=a;elevation=e;fitFrameElevation=false;frameFocus=null;
  for(const preset of ["iso","plan","front"]) $("view-"+preset).setAttribute("aria-pressed",String(id===preset));
  draw();
}
// A fast orbit can suppress the next compatibility click on touch screens.
// Handle a stationary finger release once; retain native mouse and keyboard clicks.
function bindCameraPreset(id,a,e){
  const button=$("view-"+id);
  let tap=null,handled=null;
  button.addEventListener("pointerdown",event=>{
    handled=null;
    tap=event.pointerType==="touch"&&event.isPrimary&&event.button===0?
      {id:event.pointerId,x:event.clientX,y:event.clientY}:null;
  });
  const moved=event=>Math.hypot(event.clientX-tap.x,event.clientY-tap.y)>6;
  button.addEventListener("pointermove",event=>{
    if(tap?.id===event.pointerId&&moved(event))tap=null;
  });
  for(const name of ["pointercancel","lostpointercapture"])button.addEventListener(name,event=>{
    if(tap?.id===event.pointerId)tap=null;
  });
  button.addEventListener("pointerup",event=>{
    if(event.pointerType!=="touch")return;
    handled=event.pointerId;
    const activate=tap?.id===event.pointerId&&event.isPrimary&&!moved(event)&&
      button.contains(document.elementFromPoint(event.clientX,event.clientY));
    tap=null;
    if(activate&&!button.disabled)cameraPreset(id,a,e);
  });
  button.addEventListener("click",event=>{
    if(event.pointerType==="touch"&&event.pointerId===handled)return;
    cameraPreset(id,a,e);
  });
}
if(ctx){
  bindCameraPreset("iso",INITIAL_AZIMUTH,INITIAL_ELEVATION);
  bindCameraPreset("plan",0,Math.PI/2);
  bindCameraPreset("front",0,0);
}
function manualCamera(){fitFrameElevation=false;frameFocus=null;for(const preset of ["iso","plan","front"]) $("view-"+preset).setAttribute("aria-pressed","false");}
function focusCourtyardFrame(aperture){
  const side=wallSide(aperture.host), d=modelDimensions(project.model);
  faceAssemblyWall(side);
  const across=aperture.axis==="x";
  frameFocus={x:across?aperture.center_mm:side==="east"?d.length:0,
    y:across?(side==="north"?d.depth:0):aperture.center_mm,
    z:aperture.sill_mm+aperture.height_mm/2,width:aperture.width_mm,height:aperture.height_mm};
}
function setupLayers(metadata,reset){
  const supplied=new Map((metadata||[]).map(l=>[l.id,l]));
  const ids=[...new Set(meshes.map(layerId))];
  layerData=ids.map(id=>({id,label:supplied.get(id)?.label||({
    north:"North wall",east:"East wall",south:"South wall",west:"West wall",slab:"Floor slab"
  })[id]||layerLabel(id), protection:supplied.get(id)?.protection}));
  if(reset){
    visibility=new Map(); selectedLayer=null; isolatedLayer=null; preIsolate=null;
    exportScope.value="all";
  }
  if(isolatedLayer){
    preIsolate=new Map(layerData.map(l=>[l.id,preIsolate.get(l.id)??true]));
    if(ids.includes(isolatedLayer))visibility=new Map(ids.map(id=>[id,id===isolatedLayer]));
    else{visibility=preIsolate;isolatedLayer=null;preIsolate=null;}
  }else visibility=new Map(ids.map(id=>[id,visibility.get(id)??true]));
  if(!visibility.has(selectedLayer)) selectedLayer=null;
  const wrapper=$("layer-list");
  wrapper.replaceChildren();
  const lockable=hasCourtyardLayerLocks(), targets=lockable?project.layer_lock_targets:[];
  const groupControls=$("layer-lock-groups");
  groupControls.replaceChildren();
  $("layer-locks").hidden=!lockable;
  $("layer-lock-help").textContent=isHistorical(project)?
    "Saved locks for this revision. Return to latest to change them. Visibility is separate.":
    "Locks protect geometry, not visibility. Layers can inherit protection from a group or an owning layer.";
  if(lockable){
    for(const target of targets.filter(row=>row.kind==="group")){
      const row=document.createElement("div"), title=document.createElement("span");
      row.className="layer-lock-group";title.textContent=target.label;
      if(target.id==="enclosure")title.title="Exterior walls and their attached timber frames and glazing.";
      if(target.id==="walk")title.title="Walk walls and canopy; the floor and room roof are separate.";
      row.append(title,makeLayerLockButton(target));groupControls.append(row);
    }
  }
  layerElements=new Map();
  const groups=courtyardGraph()?[
    ["EXTERIOR WALLS",layerData.filter(l=>l.id.startsWith("outside_"))],
    ["INTERIOR WALLS",layerData.filter(l=>/^(walk_wall|room_divider)_/.test(l.id))],
    ["INTERIOR SCREENS",layerData.filter(l=>isPartitionLayer(l.id))],
    ["FLOOR SLAB",layerData.filter(l=>l.id.startsWith("floor_"))],
    ["CANOPY",layerData.filter(l=>l.id.startsWith("canopy_"))],
    ["WINDOW FRAMES",layerData.filter(l=>isFrameLayer(l.id))],
    ["GLAZING PANES",layerData.filter(l=>isGlazingLayer(l.id))],
    ["ROOM ROOF",layerData.filter(l=>isRoomRoofLayer(l.id))]
  ]:[
    ["EXTERIOR WALLS",layerData.filter(l=>WALLS.includes(l.id))],
    ["INTERIOR PARTITIONS",layerData.filter(l=>isPartitionLayer(l.id))],
    ["WINDOW FRAMES",layerData.filter(l=>isFrameLayer(l.id))],
    ["FOUNDATION",layerData.filter(l=>l.id==="slab")],
    ["OTHER GEOMETRY",layerData.filter(l=>!WALLS.includes(l.id)&&l.id!=="slab"&&!isPartitionLayer(l.id)&&!isFrameLayer(l.id))]
  ];
  for(const [name,layers] of groups){
    if(!layers.length)continue;
    const group=document.createElement("section");group.className="layer-group";
    const heading=document.createElement("h3");heading.textContent=name;group.append(heading);
    for(const item of layers){
      const row=document.createElement("div");row.className="layer-row";row.dataset.layer=item.id;
      const select=document.createElement("button");select.type="button";select.id="layer-select-"+item.id;select.className="layer-select";select.textContent=item.label;
      select.setAttribute("aria-label","Highlight "+item.label);select.title=item.label;
      select.addEventListener("click",()=>{selectedLayer=selectedLayer===item.id?null:item.id;updateLayers();});
      const solo=document.createElement("button");solo.type="button";solo.id="layer-solo-"+item.id;solo.className="layer-solo";
      solo.addEventListener("click",()=>{
        if(isolatedLayer===item.id){visibility=preIsolate;isolatedLayer=null;preIsolate=null;}
        else{
          if(!isolatedLayer)preIsolate=new Map(visibility);
          isolatedLayer=item.id;selectedLayer=item.id;
          visibility=new Map(layerData.map(l=>[l.id,l.id===item.id]));
        }
        updateLayers();
      });
      const checkbox=document.createElement("input");checkbox.type="checkbox";checkbox.id="layer-visible-"+item.id;
      checkbox.setAttribute("aria-label","Show "+item.label);
      checkbox.addEventListener("change",()=>{isolatedLayer=null;preIsolate=null;visibility.set(item.id,checkbox.checked);updateLayers();});
      row.append(select,solo,checkbox);
      const target=targets.find(t=>t.kind==="layer"&&t.id===item.id);
      if(target){
        const inherited=Array.isArray(item.protection?.inherited)?item.protection.inherited:[];
        row.dataset.lockControl="";
        row.dataset.lockDirect=String(target.locked);
        row.dataset.lockInherited=String(inherited.length>0);
        const lock=makeLayerLockButton(target);
        row.append(lock);
        if(inherited.length){
          const message=document.createElement("span");
          message.className="layer-lock-inherited";message.id="layer-lock-inherited-"+item.id;
          message.textContent=(target.locked?"Also locked by: ":"Locked by: ")+inherited.map(p=>p.label).join(", ");
          lock.setAttribute("aria-describedby",message.id);
          row.append(message);
        }
      }
      group.append(row);
      layerElements.set(item.id,{row,select,solo,checkbox});
    }
    wrapper.append(group);
  }
  updateLayers();
}
function makeLayerLockButton(target){
  const {kind,id,label,locked}=target, button=document.createElement("button");
  button.id=`layer-lock-${kind}-${id}`;
  button.type="button";button.className="layer-lock-button";button.dataset.direct=String(locked);
  button.textContent=locked?"Unlock":"Lock";
  button.setAttribute("aria-label",`${locked?"Unlock":"Lock"} ${label} ${kind}`);
  button.title=kind==="layer"?(locked?"Remove this direct lock; any inherited protection remains.":"Add a direct layer lock."):"Change this group lock for all member layers.";
  button.disabled=busy||isHistorical(project);
  button.addEventListener("click",()=>saveLayerLock(target));
  return button;
}
function layerLockSay(message,error=false){
  const box=$("layer-lock-status");box.textContent=message;box.dataset.error=String(error);
}
async function saveLayerLock(target){
  if(busy||isHistorical(project)||!hasCourtyardLayerLocks())return;
  const {kind,id,label,locked}=target, revision=project.revision, pid=project.id;
  clearChatProposal();
  setBusy(true);layerLockSay("Saving this lock change…");
  try{
    const next=await send(route("/layer-locks"),{revision,target:{kind,id},locked:!locked});
    if(next.id!==pid||next.revision!==revision+1||
      !next.layer_lock_targets?.some(t=>t.kind===kind&&t.id===id&&t.locked===!locked))
      throw Error("Could not verify this saved lock. Reopen the project.");
    await load(next);
    const inherited=kind==="layer"&&next.layers?.find(l=>l.id===id)?.protection?.inherited?.length;
    layerLockSay(locked&&inherited?`Direct lock removed from ${label}. Inherited protection remains. Saved revision ${next.revision}.`:
      `${locked?"Unlocked":"Locked"} ${label}. Saved revision ${next.revision}. Visibility unchanged.`);
  }catch(err){layerLockSay(err.message,true);}
  finally{
    setBusy(false);
    document.getElementById(`layer-lock-${kind}-${id}`)?.focus({preventScroll:true});
  }
}
function updateLayers(){
  const visible=shownLayers(), count=visible.length;
  for(const [id,{row,select,solo,checkbox}] of layerElements){
    const label=layerLabel(id), selected=selectedLayer===id, isolated=isolatedLayer===id, shown=visibility.get(id);
    row.dataset.selected=selected;row.dataset.visible=shown;select.setAttribute("aria-pressed",String(selected));
    solo.setAttribute("aria-pressed",String(isolated));solo.setAttribute("aria-label",isolated?"Stop isolating "+label:"Isolate "+label);
    solo.textContent=isolated?"Unsolo":"Solo";checkbox.checked=shown;
  }
  $("layers-show-all").disabled=!project||!layerData.length||(count===layerData.length&&!isolatedLayer);
  $("layer-count").textContent=layerData.length?`${count} of ${layerData.length} visible`:"No layers yet";
  $("view-layer-count").textContent=layerData.length?`${count} / ${layerData.length} VISIBLE`:"NO SOLIDS";
  const nextFocus=isolatedLayer?`Isolated: ${layerLabel(isolatedLayer)}.`:
    selectedLayer?`Selected: ${layerLabel(selectedLayer)}${visibility.get(selectedLayer)?"":" (hidden)"}.`:"Select a layer to highlight it.";
  if($("layer-focus").textContent!==nextFocus) $("layer-focus").textContent=nextFocus;
  canvas.dataset.visibleParts=count;
  if(selectedLayer)canvas.dataset.selectedLayer=selectedLayer;else delete canvas.dataset.selectedLayer;
  $("no-layers").hidden=!ctx||!project||count!==0||showProposedGeometry;
  updateExports();if(!measurePanel.hidden) refreshMeasureChoices();draw();
}
$("layers-show-all").addEventListener("click",()=>{
  for(const l of layerData)visibility.set(l.id,true);
  isolatedLayer=null;preIsolate=null;updateLayers();
});
function updateExports(){
  if(!project)return;
  const visible=shownLayers();
  const split=savedSplitView();
  const scoped=!split&&exportScope.value==="visible";
  refreshPresentation();
  const offered=project.export_formats||FORMAT_FALLBACK;
  const available=savedSixRoom()?offered.filter(name=>["step","glb","split-plan","split-plan-dxf","split-plan-a3","split-ifc"].includes(name)):offered;
  const framed=hasFrames();
  exportScope.disabled=split||!layerData.length;
  const planAvailable=split&&(!savedSixRoom()||available.includes("split-plan"));
  $("export-split-plan").hidden=!planAvailable;
  if(planAvailable){
    exportScope.value="all";
    const plan=$("export-split-plan");plan.href=route("/export/split-plan")+"?revision="+project.revision;
    plan.download=(savedSixRoom()?"archi-six-room-r":savedWestSplit()?"archi-west-split-r":"archi-five-room-r")+project.revision+".svg";
  }
  else $("export-split-plan").removeAttribute("href");
  const sixIFC=$("export-split-ifc");
  const hasSixIFC=savedSixRoom()&&available.includes("split-ifc");
  sixIFC.hidden=!hasSixIFC;
  if(hasSixIFC){
    sixIFC.href=route("/export/split-ifc")+"?revision="+project.revision;
    sixIFC.download="archi-six-room-r"+project.revision+"-concept.ifc";
  }else{
    sixIFC.removeAttribute("href");
    sixIFC.removeAttribute("download");
  }
  const splitDXF=$("export-split-plan-dxf");
  const hasDXF=split&&available.includes("split-plan-dxf");
  splitDXF.hidden=!hasDXF;
  if(hasDXF){
    splitDXF.href=route("/export/split-plan-dxf")+"?revision="+project.revision;
    splitDXF.download=(savedSixRoom()?"archi-six-room-r":"archi-five-room-r")+project.revision+"-derived-z1000-plan.dxf";
  }else splitDXF.removeAttribute("href");
  const splitA3=$("export-split-plan-a3");
  const hasA3=split&&available.includes("split-plan-a3");
  splitA3.hidden=!hasA3;
  if(hasA3){
    splitA3.href=route("/export/split-plan-a3")+"?revision="+project.revision;
    splitA3.download=(savedSixRoom()?"archi-six-room-r":"archi-five-room-r")+project.revision+"-a3-1-50-measured-plan.pdf";
  }else splitA3.removeAttribute("href");
  for(const format of ["step","3dm","glb","ifc","dxf","dxf-model","pdf","drawing-set","archi-snapshot","openings-csv"]){
    const fullOnly=["pdf","drawing-set","ifc","dxf","dxf-model","archi-snapshot","openings-csv"].includes(format);
    const link=$("export-"+format);
    const enabled=available.includes(format)&&(fullOnly||!scoped||visible.length>0);
    link.hidden=(format==="archi-snapshot"||format==="openings-csv"||framed||split||Boolean(courtyardGraph()))&&!available.includes(format);
    link.setAttribute("aria-disabled",String(!enabled));
    if(!enabled){link.removeAttribute("href");continue;}
    let href=route("/export/"+format)+"?revision="+project.revision;
    if(scoped&&!fullOnly)href+="&layers="+visible.map(encodeURIComponent).join(",");
    link.href=href;
  }
  if(savedSixRoom()){
    $("export-details-text").textContent="STEP contains the saved solids. GLB is a viewer mesh. SVG is the saved native +1,000 mm plan."+
      (hasSixIFC?" IFC4 includes six named spaces and unfilled wall openings. No door leaves or frames.":"")+
      (hasDXF?" DXF is a 1:1 cut in millimetres.":"")+
      (hasA3?" The A3 PDF is a single 1:50 concept plan. Print at actual size.":"");
    $("export-scope-note").textContent=hasA3?"Exports cover the saved revision. The A3 plan is not a construction drawing.":"Exports always include the entire six-room revision. No drawing sheets.";
    return;
  }
  if(split){
    $("export-details-text").textContent="STEP contains the exact saved solids. GLB is a triangulated viewer mesh. The SVG shows the saved +1,000 mm plan. Editable DXF is derived from this revision’s sealed STEP, 1:1 in millimetres, not a drawing sheet or DWG."+
      (hasA3?" The A3 PDF is a single printable concept plan at fixed 1:50, not a drawing set. Print at actual size.":" This plan is outside the verified fixed 1:50 A3 print profile.");
    $("export-scope-note").textContent="These exports always include the entire five-room revision.";
    return;
  }
  if(courtyardGraph()){
    const nativeRhino=available.includes("3dm"), geometry=nativeRhino?"STEP, Rhino 3DM and GLB":"STEP and GLB";
    const nativeIfc=available.includes("ifc"), nativeDxf=available.includes("dxf"), sheetSet=courtyardHasSheets();
    const whole=[...(nativeIfc?["IFC4"]:[]),...(nativeDxf?["DXF plan"]:[]),...(sheetSet?["PDF drawing set"]:[])];
    $("export-ifc-summary").textContent="Named walls, slabs and hosted openings";
    $("export-dxf-summary").textContent="Editable 2D plan · 1:1 in millimetres";
    const scope=scoped?(visible.length?`${geometry}: visible layers only.`:"No visible 3D layers. Show a layer or choose Entire model."):`${geometry}: all saved layers.`;
    $("export-details-text").textContent="STEP contains exact CAD solids. "+
      (nativeRhino?"Rhino 3DM contains selectable solids on named layers, not Archi’s parametric edit history. ":"")+
      "GLB is a triangulated viewer mesh."+
      (nativeIfc?" IFC4 includes named walls, slabs and hosted openings. Archi does not re-import courtyard IFC files.":"")+
      (nativeDxf?" DXF is editable 2D plan linework at 1:1 in millimetres in model space, cut 1,000 mm above finished floor. It is not DWG, 3D geometry, or a courtyard DXF re-import file.":"")+
      (sheetSet?" The PDF drawing set shows dimensioned plan, sections and elevations.":"")+
      (available.includes("archi-snapshot")?" The Archi copy includes geometry, room names, locks and design context, not source uploads or history. Share it only with intended recipients. Open it in Archi to start a separate project.":"");
    const wholeNote=whole.length?" Entire saved revision: "+new Intl.ListFormat("en").format(whole)+".":"";
    $("export-scope-note").textContent=scope+wholeNote+(available.includes("archi-snapshot")?` The Archi copy uses all of saved revision ${project.revision}.`:"")+
      (sheetSet?"":" Printable sheets are not available for this concept.");
    return;
  }
  $("export-details-text").textContent=defaultExportDetails;
  $("export-ifc-summary").textContent="Typed walls, slab and hosted openings";
  $("export-dxf-summary").textContent="Editable full plan and interior walls";
  if(framed){
    const scope=!scoped?"3D geometry: all saved layers.":visible.length?`3D geometry: ${visible.length} visible saved layer${visible.length===1?"":"s"}.`:
      "No visible layers. Show a layer or choose Entire model.";
    const drawing=available.includes("drawing-set")?" The drawing set covers the entire saved revision.":"";
    $("export-scope-note").textContent=scope+drawing;
    return;
  }
  const lockedFormats=Boolean(project.model.partitions?.length);
  if(lockedFormats){
    const bim=available.includes("ifc")?" IFC includes typed walls and openings. Archi can re-import an eligible shell and up to two separate freestanding partitions, each with one doorway.":" IFC export requires the optional IFC backend.";
    const geometry=!scoped?"3D geometry: all layers.":visible.length?`3D geometry: ${visible.length} visible layer${visible.length===1?"":"s"}.`:
      "No visible 3D layers. Show a layer or choose Entire model.";
    $("export-scope-note").textContent=geometry+" PDF and both DXF exports include all partitions."+bim;
    return;
  }
  $("export-scope-note").textContent=!scoped?"Geometry: all layers. PDF, IFC, and DXF: entire model.":
    visible.length?`Geometry: ${visible.length} visible layer${visible.length===1?"":"s"}. PDF, IFC, and DXF: entire model.`:
    "No visible layers. Show a layer or choose Entire model. PDF, IFC, and DXF still use the entire model.";
}
exportScope.addEventListener("change",updateExports);
const projectCommands=["new-model","open-context","open-contents","open-layers","open-history","open-export"];
const sourceSection=$("source-section"), historyPanel=$("history-panel");
const workspace=$("geometry").closest("main"), inspector=$("inspector-title").closest("aside");
function showStartMode(mode){
  if(mode!=="brief")resetBriefIntake();
  if(mode!=="upload"){clearPdfWidthReview();clearDxfInspection();$("higher-floor-review-hint").hidden=true;}
  const brief=mode==="brief";
  const authoring=mode==="authoring", snapshot=mode==="snapshot"||authoring;
  if(!snapshot||mode!==separateSourceMode){clearSnapshotReview();$("snapshot-file").value="";}
  if(snapshot)separateSourceMode=mode;
  if(snapshot&&courtyardReview)clearBrief();
  $("mode-upload").setAttribute("aria-pressed",String(!brief&&!snapshot));
  $("mode-brief").setAttribute("aria-pressed",String(brief));
  $("mode-snapshot").setAttribute("aria-pressed",String(snapshot&&!authoring));
  $("mode-authoring").setAttribute("aria-pressed",String(authoring));
  $("upload-form").hidden=brief||snapshot;
  $("brief-tools").hidden=!brief;
  $("snapshot-tools").hidden=!snapshot;
  if(snapshot){
    $("snapshot-file").accept=authoring?".dxf,application/dxf":".archi.json,.json,application/json";
    document.querySelector('label[for="snapshot-file"]').textContent=authoring?"Tagged courtyard plan (.dxf)":"Archi courtyard file (.archi.json)";
    $("snapshot-source-note").textContent=authoring?"Requires the tagged courtyard authoring profile: V1 for a centred court or V2 for an offset court. General DXF files and Plan references are separate.":"Choose a local file. Preview checks it in this workspace without creating a project.";
    $("snapshot-preview").textContent=authoring?"Preview measured plan":"Preview copy";
    $("snapshot-review-title").textContent=authoring?"Review measured courtyard":"Create a separate editable project";
    $("snapshot-review-note").textContent=authoring?"Creates a separate editable project at revision 1 with the exterior locked. Only supported measurements and explicit tags are used; Archi does not infer missing geometry or verify site conditions.":"The source project is not changed. This copy starts at revision 1 without the source history, chat or uploaded drawings. The transferred design context is not verified here.";
    $("snapshot-build").textContent=authoring?"Create new courtyard project":"Create separate project";
    setBusy(busy);
  }
}
$("mode-upload").addEventListener("click",()=>showStartMode("upload"));
$("mode-brief").addEventListener("click",()=>showStartMode("brief"));
$("mode-snapshot").addEventListener("click",()=>showStartMode("snapshot"));
$("mode-authoring").addEventListener("click",()=>showStartMode("authoring"));
request("/api/health").then(health=>{
  $("mode-authoring").hidden=!health.import_formats?.includes("courtyard-dxf");
  $("scan-ruler-entry").hidden=health.scan_ruler!==true;
}).catch(()=>{});
function showInspector(which,pinnedComparison=null){
  if(which!=="history"){
    historyToken++;
    clearCompare();
  }
  workspace.dataset.inspector=which;
  inspector.hidden=which==="closed";
  $("open-layers").setAttribute("aria-expanded",String(which==="layers"));
  $("open-export").setAttribute("aria-expanded",String(which==="export"));
  $("open-history").setAttribute("aria-expanded",String(which==="history"));
  $("open-context").setAttribute("aria-expanded",String(which==="context"));
  $("context-panel").hidden=which!=="context";
  $("sheets-panel").hidden=which!=="sheets";
  $("layer-panel").hidden=which!=="layers";
  const contents=which==="contents"||which==="sheets";
  $("open-contents").setAttribute("aria-expanded",String(contents));
  $("contents-panel").hidden=!contents;
  $("inspector-navigation").hidden=!contents&&which!=="layers";
  $("inspector-contents").setAttribute("aria-pressed",String(contents));
  $("inspector-layers").setAttribute("aria-pressed",String(which==="layers"));
  if(contents)refreshContents();

  $("export-panel").hidden=which!=="export";
  historyPanel.hidden=which!=="history";
  $("inspector-title").textContent={history:"Version history",export:"Export files",context:"Project brief",sheets:"Contents",contents:"Contents"}[which]||"Layers";
  if(which==="history")return refreshHistory(pinnedComparison);
}
function inspectFromHeader(which){
  if((courtOptions||roomLinkChoice||interiorPositionOptions)&&(which==="context"||which==="history"))clearEntryClarification();
  const next=workspace.dataset.inspector===which?"closed":which;
  showInspector(next);
  if(next!=="closed"&&window.matchMedia("(max-width: 1020px)").matches){
    inspector.scrollIntoView({block:"nearest"});
  }
}
$("open-layers").addEventListener("click",()=>inspectFromHeader("layers"));
const contentsSearch=$("contents-search");
const contentsDrawingCatalogs=new WeakMap();
const contentsPlanTitles=new Map([["A101","Ground floor plan"],["C101","Ground-floor plan"]]);
const contentsSectionTitles=new Map([["A301","North–south section"],["A302","East–west section"],
  ["C301","North–south section"],["C302","East–west section"]]);
const normalizeContentsSearch=text=>text.toLowerCase().replace(/[-–—]/g," ");
function contentsDrawingSource(view){
  const court=Boolean(courtyardGraph(view));
  const orthogonal=!court&&orthogonalProject===view.id;
  const prefix=orthogonal?"/drawings/orthogonal":"/drawings";
  return {url:"/api/projects/"+view.id+prefix,suffix:"?revision="+view.revision,
    ids:court?["C101","C301","C302","C401","C402","C403","C411","C412","C413","C414"]:
      ["A101","A301",...(orthogonal?["A302"]:[]),"A401","A402"]};
}
function knownContentsDrawings(view){
  const source=contentsDrawingSource(view);
  const cached=contentsDrawingCatalogs.get(view);
  if(cached?.url===source.url)return cached.items;
  const entry={url:source.url,items:[]};
  contentsDrawingCatalogs.set(view,entry);
  request(source.url+source.suffix).then(data=>{
    if(data?.id!==view.id||data?.revision!==view.revision||!Array.isArray(data.sheets))return;
    entry.items=source.ids.flatMap(id=>{
      const candidates=data.sheets.filter(item=>item?.id===id);
      const sheet=candidates[0];
      const exactTitle=contentsPlanTitles.get(id)??contentsSectionTitles.get(id);
      return candidates.length===1&&typeof sheet.title==="string"&&
        (exactTitle?sheet.title===exactTitle:
          /^(North|South|East|West)(?: [a-z-]+)* elevation$/.test(sheet.title))&&
        sheet.preview_url===source.url+"/"+id+source.suffix?[sheet]:[];
    });
    if(project===view&&contentsDrawingCatalogs.get(view)===entry&&viewerMode!=="sheets")refreshContents();
  }).catch(()=>{});
  return entry.items;
}
function openContents(){showInspector(viewerMode==="sheets"?"sheets":"contents");}
$("open-contents").addEventListener("click",()=>{
  if(workspace.dataset.inspector==="contents"||workspace.dataset.inspector==="sheets"){showInspector("closed");return;}
  openContents();
  if(window.matchMedia("(max-width: 1020px)").matches)inspector.scrollIntoView({block:"nearest"});
});
$("inspector-contents").addEventListener("click",openContents);
$("inspector-layers").addEventListener("click",()=>showInspector("layers"));
contentsSearch.addEventListener("input",refreshContents);
function refreshContents(){
  if($("contents-panel").hidden)return;
  const list=$("contents-views");
  const projectKey=project?.id||null;
  if(list._projectKey!==projectKey){list._projectKey=projectKey;contentsSearch.value="";}
  const query=normalizeContentsSearch(contentsSearch.value).split(/\s+/).filter(Boolean);
  const matches=text=>{const label=normalizeContentsSearch(text);return query.every(word=>label.includes(word));};
  const active=document.activeElement?.dataset?.contentKey;
  list.replaceChildren();
  function add(key,label,action,current=false){
    if(!matches(label))return;
    const row=document.createElement("li"),button=document.createElement("button");
    button.type="button";button.dataset.contentKey=key;button.textContent=label;
    if(current)button.setAttribute("aria-current","true");
    button.addEventListener("click",()=>{if(!busy)action();});
    row.append(button);list.append(row);
    if(active===key)button.focus({preventScroll:true});
  }
  const openView=mode=>{switchViewer(mode,false);openContents();};
  if(project&&!busy){
    add("model","3D model",()=>openView("model"),viewerMode==="model");
    if(!$("workspace-plan").hidden&&!$("workspace-plan").disabled)
      add("plan","Plan view",()=>openView("plan"),viewerMode==="plan");
    if(viewerMode!=="sheets"&&!$("workspace-sheets").hidden&&!$("workspace-sheets").disabled){
      add("sheets","Drawing sheets",()=>switchViewer("sheets"));
      const viewed=project;
      for(const item of knownContentsDrawings(viewed)){
        const kind=contentsPlanTitles.has(item.id)?"plan":contentsSectionTitles.has(item.id)?"section":"elevation";
        const key=kind+"-sheet:"+item.id;
        add(key,item.id+" · "+item.title,()=>{
          if(project===viewed)switchViewer("sheets",true,item);
        });
      }
    }
    if(!$("view-section").disabled&&project.model&&!project.model.schema){
      const viewed=project;
      for(const row of getOpeningChoices(viewed)){
        if(row.exterior||row.center<=0||row.center>=1e6)continue;
        const station=row.center.toFixed(9).replace(/0+$/, "").replace(/\.$/, "");
        if(Number(station)!==row.center)continue;
        const key="door-section:"+row.id;
        const label=`Doorway section · ${row.id} · ${row.partitionId}`;
        add(key,label,()=>openDoorSection(viewed,row,station,key,label),
          !sectionPanel.hidden&&namedSectionKey===key);
      }
    }
    if(modelViewCanUse()){
      for(const item of readModelViews(project.id)??[])
        add("saved:"+item.name,"Saved view · "+item.name,()=>{
          modelViewChoice.value=item.name;
          refreshModelViewPanel(item.name);
          $("model-view-open").click();
        });
    }
  }
  let visibleSheets=0;
  if(viewerMode==="sheets")for(const row of $("sheet-list").children){
    row.hidden=!matches(row.textContent);
    if(!row.hidden)visibleSheets++;
  }
  $("contents-empty").hidden=!query.length||Boolean(list.children.length||visibleSheets);
}

$("open-export").addEventListener("click",()=>inspectFromHeader("export"));
$("open-history").addEventListener("click",()=>inspectFromHeader("history"));
$("open-context").addEventListener("click",()=>inspectFromHeader("context"));
$("new-model").addEventListener("click",()=>{
  clearPdfWidthReview();
  clearEntryClarification();
  clearCourtyardRestore();
  clearSnapshotReview();
  clearUnderlayReview();
  sourceSection.hidden=!sourceSection.hidden;
  $("new-model").setAttribute("aria-expanded",String(!sourceSection.hidden));
  if(!sourceSection.hidden){
    showStartMode("upload");
    $("mode-upload").focus({preventScroll:true});
    if(window.matchMedia("(max-width: 1020px)").matches)sourceSection.scrollIntoView({block:"nearest"});
  }
});
function loadWorkspaceChrome(reset){
  document.body.dataset.stage="model";
  for(const name of projectCommands)$(name).hidden=false;
  if(reset){
    sourceSection.hidden=true;historyPanel.hidden=true;
    $("new-model").setAttribute("aria-expanded","false");
    $("open-history").setAttribute("aria-expanded","false");
    $("exact-edit-panel").open=false;
    showInspector("layers");
    switchViewer("model",false);
    activeSheet="A101";
  }
}
function status(message,error=false){$("status").textContent=message;$("status").dataset.error=error;$("status").dataset.idle="false";}
let corridorEpoch=0;
const corridorForm=$("corridor-form");
function clearCorridor(){
  corridorEpoch++;
  $("corridor-plan").replaceChildren();
  $("corridor-status").textContent="";
  $("corridor-run").disabled=false;
}
function bindCorridor(data){
  clearCorridor();
  const panel=$("corridor-preview"),cap=data.project_features?.locked_corridor_preview;
  panel.open=false;
  panel.hidden=!cap||isHistorical(data);
  corridorForm.reset();
  if(panel.hidden)return;
  $("corridor-help").textContent="From "+cap.entry+" north, enter rooms in order. West corridor: "+cap.corridor+
    " mm. Each room spans "+cap.span+" mm. The three clear depths must total "+cap.total+" mm.";
}
corridorForm.addEventListener("input",clearCorridor);
corridorForm.addEventListener("submit",async event=>{
  event.preventDefault();
  const saved=project,cap=saved?.project_features?.locked_corridor_preview;
  if(!cap||busy||isHistorical(saved))return;
  clearCorridor();
  const token=corridorEpoch,msg=$("corridor-status"),data=new FormData(corridorForm);
  const bays=[1,2,3].map(i=>({id:data.get("label"+i),run:Number(data.get("run"+i)),station:Number(data.get("station"+i))}));
  msg.textContent="Checking the saved shell and all three openings…";
  $("corridor-run").disabled=true;
  try{
    const result=await send(route("/locked-corridor-preview"),{revision:saved.revision,fingerprint:cap.fingerprint,entry:cap.entry,bays});
    if(token!==corridorEpoch||project!==saved)return;
    if(result.id!==saved.id||result.revision!==saved.revision||result.fingerprint!==cap.fingerprint||
       result.native_verified!==true||result.committed!==false)throw Error("Reopen the selected revision.");
    const {length:L,depth:D}=saved.model;
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("role","img");
    svg.setAttribute("aria-label","Measured floor cut, rooms from entry: "+result.entry_order.join(", "));
    svg.setAttribute("viewBox","0 0 "+L+" "+D);
    function draw(type,attrs){
      const node=document.createElementNS(svg.namespaceURI,type);
      for(const [k,v] of Object.entries(attrs))node.setAttribute(k,v);
      svg.append(node);return node;
    }
    for(const [x,y,,X,Y] of [result.trunk,...Object.values(result.branches)]){
      draw("rect",{x,y:D-Y,width:X-x,height:Y-y,fill:"#bce9dd"});
    }
    for(const points of result.outlines){
      draw("polygon",{points:points.map(([x,y])=>x+","+(D-y)).join(" "),fill:"#223b51"});
    }
    const labels=[];
    result.entry_order.forEach((id,i)=>{
      const [x,y,X,Y]=result.rooms[id];
      draw("text",{x:(x+X)/2,y:D-(y+Y)/2,"text-anchor":"middle","dominant-baseline":"central",
        "font-size":Math.min(.055*Math.max(L,D),.6*(X-x),.6*(Y-y)),fill:"#142e43"}).textContent=i+1;
      labels.push((i+1)+". "+id+" · "+result.openings[i].id);
    });
    const legend=document.createElement("p");
    legend.textContent=labels.join(" / ");
    $("corridor-plan").replaceChildren(svg,legend);
    msg.textContent="Revision "+saved.revision+" · 1,000 mm cut. Green: clear route. Preview only, nothing saved.";
    $("corridor-plan").scrollIntoView({block:"nearest"});
  }catch(error){
    if(token===corridorEpoch){$("corridor-plan").replaceChildren();msg.textContent=error.message;}
  }finally{if(token===corridorEpoch)$("corridor-run").disabled=false;}
});

let lockedLayoutEpoch=0;
const layoutForm=$("locked-layout-form");
function discardLayout(){
  lockedLayoutEpoch++;
  $("layout-status").textContent="";
  $("layout-options").replaceChildren();
  $("layout-run").disabled=false;
}
function describeLayout(){
  const m=project?.model,entry=m?.openings?.find(o=>o.id===layoutForm.elements.entry.value);
  if(!entry)return;
  const h=["north","south"].includes(entry.wall);
  const span=(h?m.length:m.depth)-2*m.thickness,run=(h?m.depth:m.length)-2*m.thickness;
  $("layout-length").textContent="Both rooms span "+span+" mm. Depth A + divider + depth B must total "+run+" mm.";
}
function setupLockedLayout(data){
  discardLayout();
  const panel=$("locked-layout"),cap=data.project_features?.locked_layout_preview;
  panel.open=false;
  layoutForm.reset();
  layoutForm.elements.entry.replaceChildren();
  panel.hidden=!cap||isHistorical(data);
  if(panel.hidden)return;
  for(const id of cap.entries){
    const o=data.model.openings.find(row=>row.id===id);
    layoutForm.elements.entry.add(new Option(id+" · "+o.wall+" · "+o.width+" × "+o.height+" mm",id));
  }
  describeLayout();
}
function layoutCard(row,number,model){
  const card=document.createElement("figure"),label=document.createElement("figcaption");
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  const L=model.length,D=model.depth;
  svg.setAttribute("viewBox","0 0 "+L+" "+D);
  function add(tag,attrs){
    const node=document.createElementNS(svg.namespaceURI,tag);
    for(const [key,value] of Object.entries(attrs))node.setAttribute(key,value);
    svg.append(node);
    return node;
  }
  const [x,y,,X,Y]=row.clear_prism_xyzXYZ_mm;
  add("rect",{x,y:D-Y,width:X-x,height:Y-y,fill:"#bce9dd"});
  for(const points of row.outlines){
    add("polygon",{points:points.map(([u,v])=>u+","+(D-v)).join(" "),fill:"#223b51"});
  }
  const notes=[];
  row.entry_order.forEach((id,i)=>{
    const [a,b,w,h]=row.room_rects_xywh_mm[id];
    const mark=i+1;
    add("text",{x:a+w/2,y:D-b-h/2,"text-anchor":"middle","dominant-baseline":"central",
      "font-size":Math.min(.07*Math.max(L,D),w*.65,h*.65),fill:"#102d44"}).textContent=mark;
    notes.push(mark+". "+id+" ("+w+" × "+h+")");
  });
  label.textContent="Option "+number+" · "+notes.join(" → ");
  svg.setAttribute("role","img");svg.setAttribute("aria-label",label.textContent);
  card.append(label,svg);
  return card;
}
function layoutData(saved){
  const data={revision:saved.revision,fingerprint:saved.project_features.locked_layout_preview.fingerprint};
  for(const [k,v] of new FormData(layoutForm))data[k]=["first","second","entry"].includes(k)?v:Number(v);
  return data;
}
function layoutOrders(result,data){
  const rows=[...result.options,...result.refused],pairs=new Set();
  for(const {entry_order:pair} of rows){
    if(!Array.isArray(pair)||pair.length!==2||data.first===data.second||
      !(pair[0]===data.first&&pair[1]===data.second||pair[0]===data.second&&pair[1]===data.first))return false;
    pairs.add(pair[0]);
  }
  return rows.length===2&&pairs.size===2;
}
function layoutStepButtons(area,saved,token,data,options){
  const projectId=saved.id,captured=JSON.stringify(data),buttons=[];
  const current=()=>token===lockedLayoutEpoch&&project===saved&&project.id===projectId&&!busy&&!isHistorical(saved)&&
    saved.project_features?.locked_layout_preview&&captured===JSON.stringify(layoutData(saved));
  let pending=false;
  options.forEach((row,i)=>{
    const card=area.children[i],button=document.createElement("button");
    const payload=JSON.stringify({...data,entry_order:row.entry_order});
    button.type="button";
    button.textContent="Download preview STEP";
    button.setAttribute("aria-label",button.textContent+" · Option "+(i+1)+" · "+row.entry_order.join(" then "));
    buttons.push(button);
    card.append(button);
    button.addEventListener("click",async()=>{
      if(pending||!button.isConnected||!current())return;
      pending=true;
      for(const b of buttons)b.disabled=true;
      const msg=$("layout-status"),label="Option "+(i+1)+" · Base revision "+data.revision+" · ";
      msg.textContent=label+"Checking preview STEP… No changes saved.";
      try{
        const response=await fetch(route("/locked-layout-preview/step"),{
          method:"POST",headers:{"Content-Type":"application/json"},body:payload,redirect:"error"
        });
        if(!current()||!button.isConnected)return;
        const filename="archi-locked-layout-r"+data.revision+"-preview";
        if(response.status!==200||response.headers.get("Content-Type")?.split(";")[0].trim()!=="application/step"||
           response.headers.get("Content-Disposition")!=='attachment; filename="'+filename+'.step"')throw Error();
        const file=await response.blob();
        if(!current()||!button.isConnected)return;
        if(!file.size)throw Error();
        const link=document.createElement("a"),url=URL.createObjectURL(file);
        try{
          link.href=url;link.download=filename+"-option-"+(i+1)+".step";document.body.append(link);link.click();
        }finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);}
        msg.textContent=label+"Preview STEP download requested. No changes saved.";
      }catch{
        if(!current()||!button.isConnected)return;
        discardLayout();
        msg.textContent="Preview STEP unavailable. Load the latest revision and compare again. No changes saved.";
      }finally{
        pending=false;
        if(current())for(const b of buttons)b.disabled=false;
      }
    });
  });
}
layoutForm.addEventListener("input",()=>{discardLayout();describeLayout();});
layoutForm.addEventListener("submit",async event=>{
  event.preventDefault();
  const saved=project,cap=saved?.project_features?.locked_layout_preview;
  if(!cap||busy||isHistorical(saved))return;
  discardLayout();
  const token=lockedLayoutEpoch,data=layoutData(saved);
  const msg=$("layout-status"),area=$("layout-options");
  msg.textContent="Checking both orders against the saved shell…";
  $("layout-run").disabled=true;
  try{
    const result=await send(route("/locked-layout-preview"),data);
    if(token!==lockedLayoutEpoch||saved!==project)return;
    if(result.id!==saved.id||result.revision!==saved.revision||result.fingerprint!==data.fingerprint||
       result.kind!=="locked-two-room-preview"||result.cut_z_mm!==1000||!layoutOrders(result,data)||
       JSON.stringify(layoutData(saved))!==JSON.stringify(data)||
       result.committed!==false||result.native_verified!==true||result.entry!==data.entry)throw Error("Reopen the current revision.");
    msg.textContent="Preview only · revision "+saved.revision+" · cut at 1,000 mm. Green: "+data.path_width+" × "+data.path_height+" mm clear route from "+data.entry+" through D9001. No changes saved.";
    result.options.forEach((row,i)=>area.append(layoutCard(row,i+1,saved.model)));
    layoutStepButtons(area,saved,token,data,result.options);
    for(const blocked of result.refused){
      const note=document.createElement("p");
      note.textContent=blocked.entry_order.join(" → ")+": "+blocked.reason+".";
      area.append(note);
    }
    area.firstElementChild?.scrollIntoView({block:"nearest"});
  }catch(error){
    if(token===lockedLayoutEpoch){area.replaceChildren();msg.textContent=error.message;}
  }finally{if(token===lockedLayoutEpoch)$("layout-run").disabled=false;}
});

function setBusy(v){
  if(v&&!busy)busyEpoch++;
  busy=v;$("upload-button").disabled=v;
  if(v)clearCorridor();
  if(v)discardLayout();
  $("protect-import").disabled=v||Boolean(pdfWidthReview);
  for(const button of document.querySelectorAll("[data-open-revision]"))button.disabled=v;
  $("return-latest").disabled=v;
  syncNorthSplit();
  syncWestSplit();
  syncSix();
  syncOrientedWing();
  syncDividerEdit();
  syncNorthDoor();
  syncNorthChat();
  syncWestDivider();
  $("inspect-dxf-button").disabled=v;
  syncDxfShellControls();
  syncPdfWidthControls();
  syncBriefIntake();
  $("brief-preview").disabled=v;
  $("brief-build").disabled=v||reviewedBrief===null;
  $("snapshot-file").disabled=v;
  $("snapshot-preview").disabled=v||!$("snapshot-file").files.length;
  $("snapshot-build").disabled=v||!snapshotReview;
  $("snapshot-cancel").disabled=v;
  const historical=isHistorical(project);
  const courtyard=Boolean(courtyardGraph());
  const separatePreview=Boolean(snapshotReview);
  $("partition-controls").disabled=v||!project||historical||separatePreview;
  $("chat-cancel").disabled=v;
  $("chat-save").disabled=v||chatNeedsReload()||!reviewedChat||historical||separatePreview;
  $("chat-open-comparison").disabled=v||!chatCompareAnswer||chatCompareOpening||historical;
  for(const button of $("layer-panel").querySelectorAll(".layer-lock-button"))button.disabled=v||historical||separatePreview;
  updateWidthTweak();
  updateScreenPassage();
  for(const button of $("entry-clarification-options").querySelectorAll("button"))button.disabled=v||historical;
  for(const button of $("court-alternative-options").querySelectorAll("button"))button.disabled=v||historical||separatePreview;
  for(const button of $("interior-position-cards").querySelectorAll("button"))button.disabled=v||historical||separatePreview;
  for(const field of $("room-link-choice-form").querySelectorAll("input,button"))field.disabled=v||historical||separatePreview;
  $("rule-lock-action").disabled=v||!project||historical||separatePreview;
  $("context-controls").disabled=v||!project||historical||separatePreview;
  $("ask-assumptions").disabled=v||!project||historical||separatePreview;
  $("workspace-sheets").disabled=v||!project||savedSplitView()||(courtyard&&!courtyardHasSheets());
  $("workspace-plan").disabled=v;
  $("workspace-plan").hidden=!savedSplitView()&&!courtyardReview&&!snapshotReview&&!courtyard;
  $("workspace-sheets").hidden=savedSplitView()||(courtyard&&!courtyardHasSheets())||Boolean(courtyardReview||snapshotReview);
  for(const id of ["instruction","plan-edit"])$(id).disabled=v||chatNeedsReload()||!project||historical||separatePreview||(courtyard&&!courtyardCanEdit());
  syncOpeningPicker();
  for(const id of ["opening","delta","apply-edit"])$(id).disabled=v||chatNeedsReload()||!project||historical||separatePreview||Boolean(project?.policy?.exterior_locked);
  for(const id of ["restore-revision","restore"]) $(id).disabled=v||!project||separatePreview;
  $("return-latest").disabled=v||!project;
  syncCourtyardRestore();
  syncUnderlayControls();
  syncPickedInterior();
  refreshContents();
}
async function request(url,options={}){
  const res=await fetch(url,options);
  const data=await res.json();
  if(!res.ok) throw Error(data.error||"Request failed.");
  return data;
}
const send=(url,d)=>request(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(d)});
function route(suffix=""){return `/api/projects/${project.id}${suffix}`;}
const tweakMark=$("width-tweak-mark"), tweakWidth=$("width-tweak-mm");
const passageInput=$("screen-passage-mm");
let screenPassageSource=null;
function updateScreenPassage(){
  const screen=project?.model?.interior_screen, passage=screen?.passage, past=isHistorical(project);
  const layer=project?.layers?.find(l=>l.id==="partition_p01");
  const lock=layer?.protection?.direct?layer.label:layer?.protection?.inherited?.map(p=>p.label).join(", ");
  passageInput.disabled=busy||past||!passage||Boolean(lock)||Boolean(snapshotReview);
  const value=/^[0-9]+(?:\.[0-9]{1,4})?$/.test(passageInput.value)&&passageInput.validity.valid;
  $("screen-passage-preview").disabled=passageInput.disabled||!value||passageInput.valueAsNumber===passage?.station_mm;
  $("screen-passage-note").textContent=!passage?"":past?"This revision is read-only. Return to latest to edit the passage.":
    lock?`Protected by ${lock}. Unlock the controlling layer first.`:
      `Station is measured ${screen.axis==="x"?"east":"north"} from the southwest corner. The passage size stays fixed.`;
}
function populateScreenInspector(){
  const graph=courtyardGraph(), s=graph?.interior_screen, open=Boolean(s&&project.project_features?.courtyard_interior_screen);
  $("screen-inspector").hidden=!open;
  $("screen-passage-form").hidden=!open||!s?.passage;
  screenPassageSource=open?{id:project.id,revision:project.revision}:null;
  passageInput.value=s?.passage?.station_mm??"";
  if(open){
    const mm=n=>briefFormat.format(n)+" mm";
    $("screen-inspector-record").textContent=`${s.id} in ${courtScreenRoom(graph,s)} · ${mm(s.end_mm-s.start_mm)} long × ${mm(s.thickness_mm)} thick × ${mm(s.height_mm)} high. `+
      (s.passage?`${s.passage.id}: ${briefFormat.format(s.passage.width_mm)} × ${mm(s.passage.height_mm)} opening.`:"No passage.");
  }
  updateScreenPassage();
}
passageInput.addEventListener("input",()=>{
  if(courtyardScreenReview())clearChatProposal();
  updateScreenPassage();
});
$("screen-passage-form").addEventListener("submit",e=>{
  e.preventDefault();
  const passage=project?.model?.interior_screen?.passage;
  if(!passage||$("screen-passage-preview").disabled||screenPassageSource?.id!==project.id||screenPassageSource.revision!==project.revision)return;
  $("instruction").value=`Move passage ${passage.id} to station ${passageInput.value} mm`;
  $("plan-form").requestSubmit();
});
let widthTweakSource=null;
function windowWidthLayers(model,w){
  const layers=[w.host], mark=w.id.toLowerCase();
  if(model.window_assemblies?.some(f=>f.opening===w.id))layers.push(`assembly_${mark}`);
  if(model.glazing?.some(g=>g.opening===w.id))for(const p of ["11","12","13","21","22","23"])layers.push(`glazing_${mark}_p${p}`);
  return layers;
}
function chosenTweak(){return canTweakCourtWidth()?project.model.windows.find(w=>w.id===tweakMark.value):null;}
function widthTweakLock(w){
  if(!w)return "";
  if(project.policy?.exterior_locked)return "The exterior is locked. Unlock it in Project rules first.";
  const affected=windowWidthLayers(project.model,w);
  const protections=(project.layers||[]).filter(l=>affected.includes(l.id))
    .flatMap(l=>[...(l.protection?.direct?[l.label]:[]),...(l.protection?.inherited||[]).map(k=>k.label)]);
  return protections.length?`Protected by ${[...new Set(protections)].join(", ")}. Unlock the controlling layer or group first.`:"";
}
function updateWidthTweak(){
  const w=chosenTweak(), old=isHistorical(project), lock=widthTweakLock(w);
  tweakMark.disabled=busy||!w;
  tweakWidth.disabled=busy||!w||old||Boolean(lock)||Boolean(snapshotReview);
  const numeric=/^[0-9]+(?:\.[0-9]{1,4})?$/.test(tweakWidth.value)&&tweakWidth.validity.valid;
  $("width-tweak-preview").disabled=tweakWidth.disabled||!numeric||tweakWidth.valueAsNumber===w?.width_mm;
  $("width-tweak-note").textContent=!w?"":old?"This revision is read-only. Return to latest to preview a change.":
    lock||`${wallSide(w.host)[0].toUpperCase()+wallSide(w.host).slice(1)} wall · ${briefFormat.format(w.width_mm)} mm. The centre, sill and height stay fixed.`;
}
function populateWidthTweak(){
  const available=canTweakCourtWidth(), mark=widthTweakSource?.id===project?.id?tweakMark.value:null;
  $("width-tweak").hidden=!available;
  tweakMark.replaceChildren();
  if(available){
    for(const w of project.model.windows)tweakMark.append(new Option(`${w.id} · ${wallSide(w.host)} · ${briefFormat.format(w.width_mm)} mm`,w.id));
    if(project.model.windows.some(w=>w.id===mark))tweakMark.value=mark;
  }
  widthTweakSource=available?{id:project.id,revision:project.revision}:null;
  tweakWidth.value=chosenTweak()?.width_mm??"";
  updateWidthTweak();
}
tweakMark.addEventListener("change",()=>{
  if(courtyardWidthReview())clearChatProposal();
  tweakWidth.value=chosenTweak()?.width_mm??"";
  updateWidthTweak();
});
tweakWidth.addEventListener("input",()=>{
  if(courtyardWidthReview())clearChatProposal();
  updateWidthTweak();
});
$("width-tweak-form").addEventListener("submit",e=>{
  e.preventDefault();
  const w=chosenTweak();
  if(!w||$("width-tweak-preview").disabled||widthTweakSource?.id!==project.id||widthTweakSource.revision!==project.revision)return;
  $("instruction").value=`Make ${w.id} ${tweakWidth.value} mm wide`;
  $("plan-form").requestSubmit();
});
let sectionRequest=0,namedSectionKey=null;
const sectionPanel=$("section-tools"), sectionSvg=$("section-diagram");
const sectionAxis=$("section-axis"), sectionPosition=$("section-position"), sectionRevision=$("section-revision");
const sectionStatus=$("section-status"), sectionLayers=$("section-layers");
const sectionSpaces=$("section-spaces"), sectionSpaceContent=$("section-space-content");
function clearSpaceReport(){
  sectionSpaces.hidden=true;
  sectionSpaceContent.replaceChildren();
}
function presentSpaceReport(data){
  clearSpaceReport();
  const r=data.space_report;
  if(!r||r.method!=="authored_spanning_divider_xy_native_cut"||r.revision!==data.source_revision||
    r.elevation_mm!==data.plane.coordinate_mm||data.plane.axis!=="z")return;
  function make(tag,text){
    const n=document.createElement(tag);n.textContent=text;return n;
  }
  const append=(tag,text)=>sectionSpaceContent.append(make(tag,text));
  if(r.status==="unavailable"&&typeof r.reason==="string"){
    append("p",r.reason);sectionSpaces.hidden=false;return;
  }
  const p=r.passage, sides=Array.isArray(r.zones)?r.zones.map(zone=>zone?.side):[];
  const nonnegative=n=>Number.isFinite(n)&&n>=0;
  if(r.status!=="verified"||r.area_units!=="mm2"||!Array.isArray(r.zones)||r.zones.length!==2||
    !["south,north","west,east"].includes(sides.join(","))||!Array.isArray(p?.between)||p.between.join(",")!==sides.join(",")||
    !/^P[0-9]{1,4}$/.test(r.divider_id)||!/^D[0-9]{1,4}$/.test(p.id)||p.host!==r.divider_id||p.sill_mm!==0||
    p.station_axis!==(sides[0]==="south"?"x":"y")||typeof r.recorded_exterior_locked!=="boolean"||
    ![p.clear_width_mm,p.clear_height_mm,r.net_zones_area_mm2,p.threshold_clear_mm2_at_cut].every(nonnegative)||
    typeof p.open_at_cut!=="boolean"||p.open_at_cut!==(r.elevation_mm<p.clear_height_mm)||
    !Array.isArray(p.station_mm)||p.station_mm.length!==2||!p.station_mm.every(Number.isFinite)||
    !r.zones.every(z=>nonnegative(z.area_mm2)&&Array.isArray(z.bounds_mm)&&
      z.bounds_mm.length===4&&z.bounds_mm.every(Number.isFinite)))return;
  const fmt=new Intl.NumberFormat(undefined,{maximumFractionDigits:6});
  const mm=n=>fmt.format(n)+" mm", sq=n=>fmt.format(n/1e6)+" m²";
  append("p",`Saved r${r.revision} · Z = ${mm(r.elevation_mm)} · Exterior ${r.recorded_exterior_locked?"locked":"unlocked"} in this revision.`);
  const list=make("ul","");
  for(const z of r.zones){
    const [x,y,a,b]=z.bounds_mm;
    list.append(make("li",`${z.side[0].toUpperCase()+z.side.slice(1)} clear side: ${sq(z.area_mm2)} · ${mm(a-x)} × ${mm(b-y)} (X × Y)`));
  }
  sectionSpaceContent.append(list);
  append("p",`Net clear-side area: ${sq(r.net_zones_area_mm2)}. The divider band and doorway threshold are excluded.`);
  const direction=p.station_axis==="x"?"east":"north";
  append("p",`Passage ${p.id} in ${r.divider_id}: ${mm(p.clear_width_mm)} wide × ${mm(p.clear_height_mm)} high, station ${fmt.format(p.station_mm[0])}–${mm(p.station_mm[1])} ${direction}. `+
    (p.open_at_cut?`Open between the two sides at this cut. Separate threshold: ${sq(p.threshold_clear_mm2_at_cut)}.`:
      "This cut is above the doorway head. No through-opening or threshold area at this cut."));
  append("p","Stations are measured from the local southwest corner. Inside-face geometry only; no room assignment, structure, ventilation, egress or compliance is verified.");
  sectionSpaces.hidden=false;
}
function sectionSuggestion(){
  if(!project)return;
  const model=modelDimensions(project.model);
  const size={x:model.length,y:model.depth,z:model.height}[sectionAxis.value];
  sectionPosition.value=String(Math.round(size*0.53*1000)/1000);
}
function clearSection(message="Choose a plane and coordinate."){
  sectionRequest++;
  const wasNamed=namedSectionKey!==null;
  namedSectionKey=null;
  $("section-title").textContent="Exact section cut";
  sectionSvg.setAttribute("aria-label","Exact section contours");
  for(const key of ["revision","areaMm2","axis"])delete sectionSvg.dataset[key];
  sectionSvg.replaceChildren();sectionSvg.setAttribute("hidden","");
  sectionLayers.replaceChildren();sectionLayers.hidden=true;
  clearSpaceReport();
  sectionStatus.textContent=message;
  sectionStatus.dataset.error="false";
  $("section-run").disabled=!project;
  if(wasNamed)refreshContents();
}
function openDoorSection(viewed,row,station,key,label){
  if(!project||project!==viewed||busy||$("view-section").disabled)return;
  switchViewer("model",false);
  openContents();
  closeMeasure();
  clearSection();
  sectionAxis.value=row.axis;
  sectionPosition.value=station;
  sectionRevision.value=String(viewed.revision);
  namedSectionKey=key;
  $("section-title").textContent=label;
  sectionSvg.setAttribute("aria-label",label+" · exact contours");
  setSectionOpen(true);
  refreshContents();
  $("section-title").scrollIntoView({block:"start"});
  $("section-form").requestSubmit();
}
function setSectionOpen(open){
  sectionPanel.hidden=!open;
  $("view-section").setAttribute("aria-expanded",String(open));
  if(open)sectionAxis.focus({preventScroll:true});
  else if(namedSectionKey!==null)clearSection();
}
$("view-section").addEventListener("click",()=>{
  const open=sectionPanel.hidden;
  if(open){closeMeasure();draw();}
  setSectionOpen(open);
});
sectionAxis.addEventListener("change",()=>{sectionSuggestion();clearSection();});
for(const control of [sectionPosition,sectionRevision])control.addEventListener("input",()=>clearSection());
function presentSection(data){
  const grouped=new Map(), coords=[];
  for(const loop of data.paths||[]){
    if(!Array.isArray(loop.points_mm)||loop.points_mm.length<3||
       !loop.points_mm.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)))continue;
    coords.push(...loop.points_mm);
    const key=JSON.stringify([loop.layer,loop.region]);
    const existing=grouped.get(key)||{layer:loop.layer,loops:[]};
    existing.loops.push(loop.points_mm);grouped.set(key,existing);
  }
  if(!coords.length)throw Error("No closed section contour was returned.");
  const xs=coords.map(p=>p[0]), ys=coords.map(p=>-p[1]);
  const left=Math.min(...xs), top=Math.min(...ys), width=Math.max(...xs)-left, height=Math.max(...ys)-top;
  const pad=Math.max(width,height,1)*.08;
  sectionSvg.setAttribute("viewBox", [left-pad,top-pad,width+2*pad,height+2*pad].join(" "));
  sectionSvg.dataset.revision=data.source_revision;
  sectionSvg.dataset.areaMm2=data.section_area_mm2;
  sectionSvg.dataset.axis=data.plane.axis;
  const colors={north:"#a7c1b8",east:"#bed2c8",south:"#9db8ad",west:"#c1d6cc",slab:"#7eaa9c"};
  const paths=[];
  for(const {layer,loops} of grouped.values()){
    const node=document.createElementNS("http://www.w3.org/2000/svg","path");
    node.dataset.layer=String(layer);
    node.setAttribute("d",loops.map(loop=>"M "+loop.map(([u,v])=>u+" "+(-v)).join(" L ")+" Z").join(" "));
    node.setAttribute("fill-rule","evenodd");
    node.setAttribute("fill",colors[layer]||(isPartitionLayer(layer)?"#cfa477":"#a7c1b8"));
    paths.push(node);
  }
  sectionSvg.replaceChildren(...paths);
  sectionSvg.removeAttribute("hidden");
  const format=new Intl.NumberFormat(undefined,{maximumFractionDigits:4});
  const area=n=>format.format(Number(n)/1e6)+" m²";
  sectionLayers.replaceChildren(...Object.entries(data.layer_area_mm2||{}).map(([layer,n])=>{
    const li=document.createElement("li");li.textContent=layerLabel(layer)+": "+area(n);return li;
  }));
  sectionLayers.hidden=false;
  presentSpaceReport(data);
  const plane=data.plane;
  sectionStatus.textContent=`Revision ${data.source_revision} · ${String(plane.axis).toUpperCase()} = ${format.format(plane.coordinate_mm)} mm · ${String(plane.u_world_axis).toUpperCase()}–${String(plane.v_world_axis).toUpperCase()} view · Cut area ${area(data.section_area_mm2)}`;
}
$("section-form").addEventListener("submit",async e=>{
  e.preventDefault();
  if(!project||busy)return;
  const token=++sectionRequest,pid=project.id;
  $("section-run").disabled=true;sectionStatus.dataset.error="false";
  sectionStatus.textContent="Slicing exact solid geometry…";
  sectionSvg.setAttribute("hidden","");sectionLayers.hidden=true;
  clearSpaceReport();
  try{
    const query=new URLSearchParams({axis:sectionAxis.value,coordinate_mm:sectionPosition.value,revision:sectionRevision.value});
    const data=await request(route("/section")+"?"+query);
    if(token!==sectionRequest||project?.id!==pid)return;
    if(data?.source_revision!==Number(query.get("revision"))||data?.plane?.axis!==query.get("axis")||
       data?.plane?.coordinate_mm!==Number(query.get("coordinate_mm"))||data?.units!=="mm")
      throw Error("The section did not match the requested plane and revision. Try again.");
    presentSection(data);
    if(namedSectionKey&&!sectionPanel.hidden)$("section-title").scrollIntoView({block:"start"});
  }catch(err){if(token===sectionRequest){sectionStatus.textContent=err.message;sectionStatus.dataset.error="true";}}
  finally{if(token===sectionRequest)$("section-run").disabled=false;}
});
const gallery=$("project-library"),projectList=$("project-list"), galleryStatus=$("project-library-status");
const historyList=$("history-list"),historyStatus=$("history-status");
let galleryToken=0,historyToken=0;
function latestRevision(p){return p?.latest_revision??p?.current_revision??p?.revision;}
function canReviewCourtyardRestore(){
  return Boolean(!snapshotReview&&courtyardGraph()&&project.project_features?.restore&&project.project_features?.courtyard_restore&&isHistorical(project));
}
function restoreSay(message,error=false){
  const out=$("courtyard-restore-status");
  out.textContent=message;out.dataset.error=String(error);
}
function syncCourtyardRestore(){
  const relevant=canReviewCourtyardRestore(), current=latestRevision(project);
  const ready=relevant&&restoreReview?.id===project.id&&restoreReview.revision===current&&restoreReview.restore_from===project.revision;
  $("courtyard-restore").hidden=!relevant;
  $("courtyard-restore-note").textContent=relevant?`Viewing revision ${project.revision}. Review what would change from latest revision ${current}.`:"";
  $("courtyard-restore-review").disabled=busy||!relevant||ready;
  $("courtyard-restore-card").hidden=!ready;
  $("courtyard-restore-apply").disabled=busy||!ready;
  $("courtyard-restore-cancel").disabled=busy||!ready;
}
function clearCourtyardRestore(){
  restoreReview=null;restoreEpoch++;
  $("courtyard-restore-changes").replaceChildren();
  $("courtyard-restore-warnings").replaceChildren();
  restoreSay("");syncCourtyardRestore();
}
$("courtyard-restore-cancel").addEventListener("click",()=>{
  clearCourtyardRestore();$("courtyard-restore-review").focus();
});
$("courtyard-restore-review").addEventListener("click",async()=>{
  if(busy||!canReviewCourtyardRestore())return;
  clearCourtyardRestore();
  const epoch=restoreEpoch, id=project.id, revision=latestRevision(project), restore_from=project.revision;
  setBusy(true);restoreSay("Checking changes against the latest revision…");
  try{
    const review=await send(route("/restore/propose"),{revision,restore_from});
    if(epoch!==restoreEpoch||project?.id!==id||project.revision!==restore_from||latestRevision(project)!==revision)return;
    if(review?.kind!=="courtyard_restore"||review.id!==id||review.revision!==revision||review.restore_from!==restore_from||
      review.committed!==false||typeof review.proposal_token!=="string"||!(/^[0-9a-f]{64}$/.test(review.proposal_token))||
      !Array.isArray(review.changed_layers)||!review.changed_layers.length||review.operation?.restored_from!==restore_from)
      throw Error("This restore review doesn’t match the selected revision.");
    const effects={added:"restore layer",removed:"remove layer",modified:"restore earlier geometry"};
    if(!review.changed_layers.every(row=>typeof row.layer==="string"&&Object.hasOwn(effects,row.status)))
      throw Error("Could not verify the layer changes for this restore.");
    const summary=$("courtyard-restore-summary");
    summary.textContent=`Restore geometry from revision ${restore_from} into a new revision`;
    summary.tabIndex=-1;
    const list=$("courtyard-restore-changes");
    for(const row of review.changed_layers){
      const li=document.createElement("li");
      li.textContent=`${layerLabel(row.layer)}: ${effects[row.status]}.`;
      list.append(li);
    }
    const warnings=$("courtyard-restore-warnings");
    for(const warning of (Array.isArray(review.warnings)?review.warnings:[])){
      if(typeof warning!=="string"||!warning)continue;
      const li=document.createElement("li");li.textContent=warning;warnings.append(li);
    }
    warnings.hidden=!warnings.children.length;
    restoreReview={id,revision,restore_from,proposal_token:review.proposal_token};
    restoreSay("Review ready. Nothing has changed.");
  }catch(err){if(epoch===restoreEpoch)restoreSay(err.message,true);}
  finally{
    setBusy(false);
    if(restoreReview&&epoch===restoreEpoch)$("courtyard-restore-summary").focus({preventScroll:true});
  }
});
$("courtyard-restore-apply").addEventListener("click",async()=>{
  if(busy||!canReviewCourtyardRestore()||$("courtyard-restore-apply").disabled)return;
  const {id,revision,restore_from,proposal_token}=restoreReview;
  setBusy(true);restoreSay("Saving the restored geometry as a new revision…");
  try{
    const next=await send(route("/restore/apply"),{revision,restore_from,proposal_token});
    if(next.id!==id||next.revision!==revision+1)throw Error("Could not verify the saved restore. Reopen the project.");
    await load(next);
    setGalleryOpen(false);
    status(`Restored geometry from revision ${restore_from} as revision ${next.revision}. Current locks and project brief kept.`);
  }catch(err){clearCourtyardRestore();restoreSay(err.message,true);}
  finally{setBusy(false);}
});
function isHistorical(p){return !!p&&p.revision<latestRevision(p);}
function setGalleryOpen(open){
  gallery.hidden=!open;
  $("open-projects").setAttribute("aria-expanded",String(open));
  if(!open)galleryToken++;
}
async function openSavedProject(id,revision,title){
  if(busy)return;
  resetSixSuggestion(true);
  clearSix();
  clearPdfWidthReview();
  clearUnderlayReview();
  clearSnapshotReview();
  clearCourtyardRestore();
  clearEntryClarification();
  setBusy(true);
  const fromGallery=!gallery.hidden;
  try{
    const query=revision===undefined?"":"?revision="+encodeURIComponent(revision);
    const data=await request("/api/projects/"+encodeURIComponent(id)+query);
    const display=data.display_name||data.title||title||"Saved project";
    await load(data);
    if(project===data){sourceTitle=display;$("project-title").textContent=display;}
    setGalleryOpen(false);
  }catch(error){
    if(fromGallery)galleryStatus.textContent=error.message;
    else status(error.message,true);
  }finally{setBusy(false);}
}
function nameProject(row,li,label,open,token){
  const rename=document.createElement("button");
  rename.type="button";rename.className="rename-project";
  function update(){
    label.textContent=row.display_name||row.title||"Saved project";
    label.dir="auto";
    rename.textContent=row.name_unavailable?"Name unavailable":"Rename";
    rename.disabled=Boolean(row.name_unavailable);
    rename.setAttribute("aria-label",rename.textContent+" · "+label.textContent);
  }
  update();li.append(rename);
  rename.addEventListener("click",()=>{
    if(busy||token!==galleryToken||li.querySelector("form"))return;
    const form=document.createElement("form"),input=document.createElement("input");
    form.className="project-name-form";
    input.type="text";input.required=true;input.maxLength=72;input.placeholder="Project name";
    input.value=row.display_name||"";input.autocomplete="off";input.dir="auto";
    input.setAttribute("aria-label","New name for "+label.textContent);
    const help=document.createElement("small");
    help.textContent="Local name only. Files and saved revisions won’t change.";
    const feedback=document.createElement("small");feedback.setAttribute("role","status");
    function button(text){
      const el=document.createElement("button");el.type="button";el.textContent=text;return el;
    }
    const save=button("Save name"),cancel=button("Cancel"),reset=button("Reset name");
    reset.hidden=!row.display_name;save.type="submit";
    form.append(input,help,save,cancel,reset,feedback);
    rename.hidden=true;open.disabled=true;li.append(form);input.focus();input.select();
    const current=()=>token===galleryToken&&form.isConnected;
    let pending=false;
    function close(){
      if(!current()||pending)return;
      form.remove();rename.hidden=false;open.disabled=false;rename.focus();
    }
    cancel.addEventListener("click",close);
    form.addEventListener("keydown",event=>{if(event.key==="Escape"){event.preventDefault();close();}});
    async function submit(name){
      if(!current()||pending||busy)return;
      pending=true;feedback.textContent="Saving name…";
      for(const e of form.elements)e.disabled=true;
      try{
        const response=await fetch("/api/projects/"+row.id+"/display-name",{
          method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({revision:row.current_revision,version:row.name_version??null,name})
        });
        const next=await response.json();
        if(!current())return;
        if(response.status===422){feedback.textContent=next.error;return;}
        if(response.status===409){feedback.textContent="Project or name changed. Reopen Projects to refresh.";return;}
        if(response.status!==200||next.id!==row.id||next.current_revision!==row.current_revision||
           (name===null?next.display_name!==null:typeof next.display_name!=="string"||!next.display_name))
          throw Error();
        Object.assign(row,next);update();
        if(project?.id===row.id){sourceTitle=label.textContent;$("project-title").textContent=sourceTitle;}
        galleryStatus.textContent=name===null?"Project name reset.":"Project name saved.";
        pending=false;close();
      }catch{
        if(current())feedback.textContent="Name not confirmed. Reopen Projects to check.";
      }finally{
        pending=false;
        if(current())for(const e of form.elements)e.disabled=false;
      }
    }
    form.addEventListener("submit",event=>{event.preventDefault();submit(input.value);});
    reset.addEventListener("click",()=>submit(null));
  });
}

async function showGallery(){
  if(!gallery.hidden){setGalleryOpen(false);return;}
  if(busy)return;
  resetSixSuggestion(true);
  clearSix();
  clearUnderlayReview();
  clearSnapshotReview();
  clearCourtyardRestore();
  clearEntryClarification();
  setGalleryOpen(true);
  const token=++galleryToken;
  galleryStatus.textContent="Loading projects…";projectList.replaceChildren();
  try{
    const data=await request("/api/projects");
    if(token!==galleryToken)return;
    galleryStatus.textContent=data.projects.length?"Choose a project to reopen.":"No saved projects yet.";
    projectList.replaceChildren(...data.projects.map(row=>{
      const li=document.createElement("li");
      const b=document.createElement("button");b.type="button";
      const label=document.createElement("strong");label.textContent=row.title||"Saved project";
      const note=document.createElement("small");
      const kind={pdf:"PDF",dxf:"DXF",ifc:"IFC",raster:"Calibrated PNG",brief:"Written brief"}[row.source_kind];
      const saved=new Date(row.updated_at);
      const when=Number.isFinite(saved.valueOf())?new Intl.DateTimeFormat(undefined,{dateStyle:"medium",timeStyle:"short"}).format(saved):"";
      note.textContent=[kind,"Revision "+row.current_revision,when].filter(Boolean).join(" · ");
      b.append(label,note);b.dataset.projectId=row.id;
      b.addEventListener("click",()=>openSavedProject(row.id,undefined,row.title));
      li.append(b);nameProject(row,li,label,b,token);return li;
    }));
  }catch(error){if(token===galleryToken)galleryStatus.textContent=error.message;}
}
const northMilestonePanel=$("north-milestones"),northMilestoneForm=$("north-milestone-form");
const northMilestoneRevision=$("north-milestone-revision"),northMilestoneTitle=$("north-milestone-title");
const northMilestoneRationale=$("north-milestone-rationale"),northMilestoneRemove=$("north-milestone-remove");
const northMilestoneStatus=$("north-milestone-status"),northMilestoneList=$("north-milestone-list");
let northMilestoneEpoch=0,northMilestonePending=false,northMilestoneData=null;
// Match the server's Unicode code-point limits, not JavaScript UTF-16 units.
const milestoneLength=value=>[...value].length;
function northMilestoneValid(row,id){
  return row&&Number.isSafeInteger(row.revision)&&row.revision>=3&&/^[a-f0-9]{64}$/.test(row.pin||"")&&
    typeof row.available==="boolean"&&row.open_url==="/?project="+id+"&revision="+row.revision&&
    (row.version===null||typeof row.version==="string"&&/^[a-f0-9]{32}$/.test(row.version))&&
    (row.milestone===null||row.available&&row.version!==null&&typeof row.milestone?.title==="string"&&
      milestoneLength(row.milestone.title)>=1&&milestoneLength(row.milestone.title)<=72&&
      typeof row.milestone.rationale==="string"&&milestoneLength(row.milestone.rationale)<=240);
}
function showMilestoneEditor(){
  const row=northMilestoneData?.revisions.find(row=>row.revision===Number(northMilestoneRevision.value));
  northMilestoneTitle.value=row?.milestone?.title||"";
  northMilestoneRationale.value=row?.milestone?.rationale||"";
  for(const field of [northMilestoneTitle,northMilestoneRationale,northMilestoneForm.querySelector('[type=submit]')])
    field.disabled=!row?.available||northMilestonePending;
  northMilestoneRemove.disabled=!row?.milestone||!row.available||northMilestonePending;
  if(row&&!row.available)northMilestoneStatus.textContent="Milestone unavailable for this revision. Native history is unchanged.";
}
function paintNorthMilestones(data,wanted){
  northMilestoneData=data;
  northMilestoneList.replaceChildren(...data.revisions.filter(row=>row.milestone).map(row=>{
    const item=document.createElement("li"),a=document.createElement("a");
    a.href=row.open_url;
    a.textContent=row.milestone.title+" · R"+row.revision;
    item.append(a);
    if(row.milestone.rationale){
      const detail=document.createElement("p");detail.textContent=row.milestone.rationale;item.append(detail);
    }
    return item;
  }));
  northMilestoneRevision.replaceChildren(...data.revisions.map(row=>
    new Option("R"+row.revision+(row.available?"":" · metadata unavailable"),String(row.revision))));
  if(data.revisions.some(r=>r.revision===wanted))northMilestoneRevision.value=String(wanted);
  northMilestoneForm.hidden=!data.revisions.length;
  showMilestoneEditor();
}
async function loadNorthMilestones(){
  const t=project,epoch=++northMilestoneEpoch;
  northMilestoneData=null;northMilestonePending=false;northMilestoneRevision.disabled=false;
  northMilestoneList.replaceChildren();northMilestoneForm.hidden=true;northMilestoneStatus.textContent="";
  if(!savedNorthSplit(t)||northMilestonePanel.hidden||!northMilestonePanel.open||historyPanel.hidden)return;
  northMilestoneStatus.textContent="Loading local milestones…";
  try{
    const data=await request("/api/projects/"+t.id+"/north-milestones");
    if(project!==t||northMilestoneEpoch!==epoch||historyPanel.hidden||!northMilestonePanel.open)return;
    if(data.project_id!==t.id||!Number.isSafeInteger(data.current_revision)||data.current_revision<t.revision||
      !Array.isArray(data.revisions)||!data.revisions.length||data.revisions.length>10||
      data.revisions[0]?.revision!==data.current_revision||
      data.revisions.some((row,i)=>!northMilestoneValid(row,t.id)||row.revision!==data.current_revision-i))
      throw Error("The milestone list does not match this saved project.");
    northMilestoneStatus.textContent=data.revisions.some(r=>!r.available)?"Some milestone metadata is unavailable.":
      data.revisions.some(r=>r.milestone)?"":"No milestones yet.";
    paintNorthMilestones(data,t.revision);
  }catch(error){
    if(project===t&&epoch===northMilestoneEpoch)northMilestoneStatus.textContent=error.message;
  }
}
async function writeNorthMilestone(remove){
  if(busy||northMilestonePending||northMilestoneForm.hidden||historyPanel.hidden||!northMilestonePanel.open)return;
  const data=northMilestoneData,t=project,epoch=northMilestoneEpoch;
  const row=data?.revisions.find(r=>r.revision===Number(northMilestoneRevision.value));
  if(data?.project_id!==t?.id||!row?.available||remove&&!row.milestone)return;
  const milestone=remove?null:{title:northMilestoneTitle.value.trim(),rationale:northMilestoneRationale.value.trim()};
  if(!remove&&(!milestone.title||milestoneLength(milestone.title)>72||milestoneLength(milestone.rationale)>240)){
    northMilestoneStatus.textContent="Use a title of 1 to 72 characters and a rationale of up to 240.";
    return;
  }
  northMilestonePending=true;
  for(const field of northMilestoneForm.querySelectorAll("input,select,button"))field.disabled=true;
  try{
    const next=await send("/api/projects/"+t.id+"/north-milestones",{revision:row.revision,pin:row.pin,version:row.version,milestone});
    if(project!==t||epoch!==northMilestoneEpoch||historyPanel.hidden||!northMilestonePanel.open)return;
    if(next.project_id!==t.id||!northMilestoneValid(next.row,t.id)||!next.row.available||next.row.revision!==row.revision||
      next.row.pin!==row.pin||!Number.isSafeInteger(next.current_revision)||next.current_revision<data.current_revision||
      (milestone===null?next.row.milestone!==null:next.row.milestone?.title!==milestone.title||
       next.row.milestone?.rationale!==milestone.rationale))throw Error("The milestone result could not be verified.");
    northMilestonePending=false;
    paintNorthMilestones({...data,revisions:data.revisions.map(r=>r.revision===row.revision?next.row:r)},row.revision);
    northMilestoneStatus.textContent=(remove?"Removed milestone from R":"Saved milestone for R")+row.revision+
      ". The model is unchanged.";
  }catch(error){
    if(project===t&&epoch===northMilestoneEpoch)northMilestoneStatus.textContent=error.message;
  }finally{
    if(project===t&&epoch===northMilestoneEpoch){
      northMilestonePending=false;northMilestoneRevision.disabled=false;
      const active=northMilestoneData?.revisions.find(r=>r.revision===Number(northMilestoneRevision.value));
      for(const field of [northMilestoneTitle,northMilestoneRationale,northMilestoneForm.querySelector('[type=submit]')])
        field.disabled=!active?.available;
      northMilestoneRemove.disabled=!active?.milestone||!active.available;
    }
  }
}
northMilestonePanel.addEventListener("toggle",loadNorthMilestones);
northMilestoneRevision.addEventListener("change",()=>{
  northMilestoneStatus.textContent="";showMilestoneEditor();
});
northMilestoneForm.addEventListener("submit",event=>{event.preventDefault();writeNorthMilestone(false);});
northMilestoneRemove.addEventListener("click",()=>writeNorthMilestone(true));
async function refreshHistory(pinnedComparison=null){
  if(!project||historyPanel.hidden)return false;
  const token=++historyToken, id=project.id;
  northMilestonePanel.hidden=!savedNorthSplit(project);
  globalThis.archiNorthChecklist?.show(project);
  loadNorthMilestones();
  historyList.replaceChildren();historyStatus.textContent="Loading history…";
  syncCompareRevisions([]);
  try{
    const data=await request(route("/history"));
    if(token!==historyToken||project?.id!==id||historyPanel.hidden)return false;
    const pin=pinnedComparison&&chatCompareCurrent(pinnedComparison)?pinnedComparison:null;
    if(pinnedComparison&&!pin)return false;
    historyStatus.textContent=data.complete?"Open an earlier version without changing the latest.":"Some history is unavailable.";
    syncCompareRevisions(data.revisions,pin);
    historyList.replaceChildren(...data.revisions.map(row=>{
      const li=document.createElement("li");
      const button=document.createElement("button");button.type="button";
      const change={import:"Created",opening_center_shift:"Opening moved",door_aperture_add:"Door opening added",window_aperture_add:"Window opening added",courtyard_entry_relocate:"Courtyard entrance moved",courtyard_entry_window_batch:"Entrance moved and window added together",courtyard_court_resize:"Open court resized",courtyard_north_split:"North room split",courtyard_north_divider_move:"North divider moved",courtyard_north_walk_door_move:"North walk doorway moved",courtyard_north_compound_width_center:"North width and centered doorway saved together",courtyard_west_split:"West room split",courtyard_west_divider_move:"West divider moved",courtyard_room_link_add:"Room-to-room passage added",courtyard_window_add:"Courtyard window aperture added",courtyard_window_frame_apply:"Courtyard timber grid added",courtyard_window_group_move:"Courtyard windows moved together",courtyard_window_glaze:"Courtyard glazing added",courtyard_room_roof_apply:"Concept room roof added",partition_add:"Partition added",
        v4_door_center:"Interior doorway centered",v4_door_recenter:"Interior doorway centered",v4_door_offset:"Interior doorway moved",v4_door_pair:"Two interior doorways moved",v4_spanning_shift:"Partition moved with attached divider",partition_doorway_move:"Interior doorway moved",window_group_shift:"Window group moved",partition_remove:"Partition removed",rules_update:"Project rule changed",layer_lock_update:"Geometry protection changed",courtyard_window_width:"Courtyard aperture width changed",courtyard_interior_screen_add:"Interior screen added",courtyard_interior_passage_move:"Screen passage moved",design_context_update:"Project brief updated",courtyard_restore:"Courtyard geometry restored",courtyard_underlay_add:"Plan reference added",restore:"Restored"}[row.operation];
      const label=document.createElement("strong"), sub=document.createElement("small");
      label.textContent=["Revision "+row.revision,row.current?"Latest":null].filter(Boolean).join(" · ");
      sub.textContent=savedChangeSummaries.get(row.revision)||change||"Saved revision";
      sub.dataset.historySummary=row.revision;
      button.append(label,sub);
      button.dataset.openRevision=row.revision;
      button.disabled=busy;
      if(row.revision===project.revision)button.setAttribute("aria-current","true");
      button.addEventListener("click",()=>openSavedProject(id,row.revision));
      li.append(button);return li;
    }));
    return true;
  }catch(error){
    if(token===historyToken)historyStatus.textContent=error.message;
    return false;
  }
}
$("open-projects").addEventListener("click",showGallery);
$("close-projects").addEventListener("click",()=>{setGalleryOpen(false);$("open-projects").focus();});
$("return-latest").addEventListener("click",()=>{if(project)openSavedProject(project.id);});
const compareFrom=$("compare-from"), compareTo=$("compare-to"), compareRun=$("compare-run");
const compareStatus=$("compare-status"), compareLayers=$("compare-layers");
const compareSchedule=$("compare-schedule");
const compareDownload=$("compare-download");
const compareSheet=$("compare-sheet"), compareSheetId=$("compare-sheet-id");
const compareSheetDownload=$("compare-sheet-download"), compareSheetNote=$("compare-sheet-note");
let compareSheetSerial=0;
function compareSheetSelection(){
  const from=Number(compareFrom.value), to=Number(compareTo.value), sheet=compareSheetId.value;
  if(compareSheet.hidden||!Number.isSafeInteger(from)||!Number.isSafeInteger(to)||from<1||to<1||
    from===to||!["A101","A301","A302","A401"].includes(sheet))return null;
  return {from,to,sheet};
}
function syncCompareSheet(){
  compareSheetSerial++;
  compareSheet.hidden=!project||Boolean(courtyardGraph());
  const pair=compareSheetSelection();
  compareSheetDownload.hidden=!pair;
  compareSheetDownload.disabled=!pair;
  compareSheetNote.dataset.error="false";
  compareSheetNote.textContent=pair?
    `R${pair.from} then R${pair.to}. Two separate vector A3 pages. Elevations must show the same side.`:
    "Choose two different saved revisions to download their drawing sheets.";
}
compareSheetId.addEventListener("change",syncCompareSheet);
compareSheetDownload.addEventListener("click",async()=>{
  const pair=compareSheetSelection();
  if(!pair||compareSheetDownload.disabled)return;
  const {from,to,sheet}=pair, pid=project.id, token=++compareSheetSerial;
  const current=()=>token===compareSheetSerial&&pid===project?.id;
  compareSheetDownload.disabled=true;
  compareSheetNote.dataset.error="false";
  compareSheetNote.textContent=`Preparing ${sheet}: R${from} then R${to}…`;
  const query=new URLSearchParams({from_revision:from,to_revision:to});
  try{
    const response=await fetch(route(`/compare-sheet/${sheet}.pdf`)+"?"+query,{cache:"no-store"});
    if(!current())return;
    if(!response.ok){
      const result=await response.json();
      throw Error(typeof result.error==="string"?result.error:"The revision sheets are unavailable.");
    }
    if(!/^application\/pdf(?:;|$)/i.test(response.headers.get("Content-Type")||""))
      throw Error("The download was not a PDF.");
    const blob=await response.blob();
    if(!current())return;
    if(!blob.size)throw Error("The PDF was empty.");
    const uri=URL.createObjectURL(blob), link=document.createElement("a");
    link.href=uri;link.download=`archi-${sheet}-r${from}-to-r${to}.pdf`;
    document.body.append(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(uri),30000);
    compareSheetNote.textContent=`Downloaded ${sheet}: R${from} then R${to}.`;
  }catch(error){
    if(current()){compareSheetNote.textContent=error.message;compareSheetNote.dataset.error="true";}
  }finally{
    if(current())compareSheetDownload.disabled=false;
  }
});
let compareLatest=null;
let compareToken=0;
let comparisonReport=null;
let cutCompareSerial=0;
let cutCompareViewport=null;
const cutForm=$("compare-cut-form"), cutNote=$("compare-cut-status"), cutRun=$("compare-cut-run");
const cutHeight=$("compare-cut-z"), cutSvg=$("compare-cut-svg"), cutZoom=$("compare-cut-zoom");
const cutPaths=$("compare-cut-paths");
function cutPairReady(){
  return !!project&&!courtyardGraph()&&!!compareFrom.value&&!!compareTo.value&&compareFrom.value!==compareTo.value;
}
function clearCompareCut(){
  cutCompareSerial++;
  cutCompareViewport=null;
  $("compare-cut-diagram").hidden=true;
  cutSvg.removeAttribute("viewBox");
  for(const name of ["fromRevision","toRevision","zMm","addedMm2","removedMm2"])delete cutSvg.dataset[name];
  cutPaths.replaceChildren();
  cutRun.disabled=!cutPairReady();
  cutNote.textContent="";
  cutNote.dataset.error="false";
}
function XYview(bounds){
  const pad=Math.max(bounds[2]-bounds[0],bounds[3]-bounds[1],1)*.085;
  return [bounds[0]-pad,bounds[1]-pad,bounds[2]-bounds[0]+2*pad,bounds[3]-bounds[1]+2*pad].join(" ");
}
function toggleCutZoom(focus){
  if(!cutCompareViewport)return;
  cutSvg.setAttribute("viewBox",XYview(focus&&cutCompareViewport.changed?cutCompareViewport.changed:cutCompareViewport.all));
  cutZoom.setAttribute("aria-pressed",String(focus));
  cutZoom.textContent=focus?"Show whole plan":"Focus changes";
}
cutZoom.addEventListener("click",()=>toggleCutZoom(cutZoom.getAttribute("aria-pressed")!=="true"));
cutHeight.addEventListener("input",clearCompareCut);
function presentCompareCut(data,pid,earlier,later,z){
  const {before,added,removed,plane}=data;
  const nonnegative=n=>Number.isFinite(n)&&n>=0;
  if(data.id!==pid||data.from_revision!==earlier||data.to_revision!==later||
    data.method!=="occt_xy_section_occupancy_difference"||data.units!=="mm2"||data.committed!==false||
    plane?.axis!=="z"||plane.coordinate_mm!==z||plane.u_world_axis!=="x"||plane.v_world_axis!=="y"||
    !nonnegative(data.after_area_mm2)||![before,added,removed].every(row=>nonnegative(row?.area_mm2)&&Array.isArray(row.regions)&&row.regions.length<=128)||
    !before.regions.length)
    throw Error("This overlay does not match the selected revisions or cut height.");
  const paths=[], all=[Infinity,Infinity,-Infinity,-Infinity], changed=[...all];
  const track=(extent,x,y)=>{
    extent[0]=Math.min(extent[0],x);extent[1]=Math.min(extent[1],y);
    extent[2]=Math.max(extent[2],x);extent[3]=Math.max(extent[3],y);
  };
  function drawGroup(kind,group){
    let points=0;
    for(const region of group.regions){
      if(!Array.isArray(region.loops_mm)||!region.loops_mm.length||!Number.isFinite(region.area_mm2)||region.area_mm2<=0)
        throw Error("The plan overlay contains an invalid region.");
      const pathBits=[];
      for(const loop of region.loops_mm){
        points+=Array.isArray(loop)?loop.length:0;
        if(!Array.isArray(loop)||loop.length<4||points>8192||!loop.every(p=>Array.isArray(p)&&p.length===2&&p.every(n=>Number.isFinite(n)&&Math.abs(n)<=1e6))||
          loop[0][0]!==loop.at(-1)[0]||loop[0][1]!==loop.at(-1)[1])
          throw Error("The plan overlay contains invalid closed linework.");
        for(const [x,y] of loop){track(all,x,-y);if(kind!=="before")track(changed,x,-y);}
        pathBits.push("M "+loop.map(([x,y])=>x+" "+(-y)).join(" L ")+" Z");
      }
      const path=document.createElementNS("http://www.w3.org/2000/svg","path");
      path.setAttribute("d",pathBits.join(" "));
      path.setAttribute("fill-rule","evenodd");
      path.setAttribute("vector-effect","non-scaling-stroke");
      path.dataset.kind=kind;
      paths.push(path);
    }
  }
  drawGroup("before",before);drawGroup("removed",removed);drawGroup("added",added);
  const different=added.area_mm2>0||removed.area_mm2>0;
  if(different!==changed.every(Number.isFinite))throw Error("The plan cut has no matching changed contours.");
  cutPaths.replaceChildren(...paths);
  cutCompareViewport={all,changed:different?changed:null};
  const {dataset}=cutSvg;
  dataset.fromRevision=earlier;dataset.toRevision=later;dataset.zMm=z;
  dataset.addedMm2=added.area_mm2;dataset.removedMm2=removed.area_mm2;
  const f=new Intl.NumberFormat(undefined,{maximumFractionDigits:8});
  cutNote.textContent=`r${earlier} → r${later} · Z ${f.format(z)} mm · `+(different?
    `Added ${f.format(added.area_mm2/1e6)} m² · Removed ${f.format(removed.area_mm2/1e6)} m²`:
    "No occupied area changes at this height.");
  $("compare-cut-svg-title").textContent=cutNote.textContent;
  cutZoom.hidden=!different;
  toggleCutZoom(false);
  $("compare-cut-diagram").hidden=false;
}
cutForm.addEventListener("submit",async event=>{
  event.preventDefault();if(busy||!cutPairReady()||cutRun.disabled||!cutHeight.checkValidity())return;
  const earlier=Number(compareFrom.value), later=Number(compareTo.value), pid=project.id, z=cutHeight.valueAsNumber;
  clearCompareCut();const token=++cutCompareSerial;
  cutRun.disabled=true;cutNote.textContent="Cutting both saved CAD revisions…";
  const q=new URLSearchParams({from_revision:earlier,to_revision:later,coordinate_mm:z});
  try{
    const result=await request(route("/compare-section")+"?"+q);
    if(token!==cutCompareSerial||project?.id!==pid||earlier!==Number(compareFrom.value)||
      later!==Number(compareTo.value)||z!==cutHeight.valueAsNumber)return;
    presentCompareCut(result,pid,earlier,later,z);
  }catch(error){
    if(token===cutCompareSerial){cutNote.textContent=error.message;cutNote.dataset.error="true";}
  }finally{if(token===cutCompareSerial)cutRun.disabled=!cutPairReady();}
});
function compareNote(message,error=false){
  compareStatus.textContent=message;compareStatus.dataset.error=String(error);
}
function clearCompare(){
  compareToken++;
  clearCompareCut();
  comparisonReport=null;compareDownload.hidden=true;
  syncCompareSheet();
  compareLayers.replaceChildren();compareLayers.hidden=true;
  compareSchedule.replaceChildren();compareSchedule.hidden=true;
  delete compareStatus.dataset.addedMm3;delete compareStatus.dataset.removedMm3;
  compareRun.disabled=!compareFrom.value||!compareTo.value||compareFrom.value===compareTo.value;
  compareNote(compareRun.disabled?"Save and choose two different revisions.":"Ready to compare the full model in both revisions.");
}
function syncCompareRevisions(rows,pinnedComparison=null){
  const ids=rows.map(row=>Number(row.revision)).sort((a,b)=>a-b);
  const latest=ids.at(-1),previous=ids.at(-2);
  const earlier=pinnedComparison?.from??previous,later=pinnedComparison?.to??latest;
  compareLatest=latest??null;
  for(const [field,value] of [[compareFrom,earlier],[compareTo,later]]){
    field.replaceChildren(new Option("Select revision",""),...ids.map(n=>new Option("Revision "+n,String(n))));
    field.value=ids.includes(value)?String(value):"";
  }
  clearCompare();
}
for(const sel of [compareFrom,compareTo])sel.addEventListener("change",clearCompare);
compareDownload.addEventListener("click",()=>{
  const report=comparisonReport;
  if(compareDownload.hidden||!report||report.id!==project?.id||
    report.doc.from_revision!==Number(compareFrom.value)||report.doc.to_revision!==Number(compareTo.value))return;
  const content=new Blob([JSON.stringify(report.doc,null,2)+"\n"],{type:"application/json"});
  const url=URL.createObjectURL(content), link=document.createElement("a");
  link.href=url;link.download=`archi-geometry-r${report.doc.from_revision}-to-r${report.doc.to_revision}.json`;
  document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
});
function renderCompareSchedule(schedule, earlier, later){
  const make=(tag,value)=>{const node=document.createElement(tag);if(value!==undefined)node.textContent=value;return node;};
  const number=new Intl.NumberFormat("en",{maximumFractionDigits:8});
  const area=n=>Number.isFinite(n)?number.format(n/1000000):"—";
  const delta=(n,fmt)=>Number.isFinite(n)?(n>0?"+":n<0?"−":"")+fmt(Math.abs(n)):"—";
  const revision=n=>`r${n} (${n===compareLatest?"latest":"archived"})`;
  function append(tag,copy){compareSchedule.append(make(tag,copy));}
  compareSchedule.hidden=false;
  append("h4","Courtyard revision schedule");
  if(schedule?.method!=="canonical_courtyard_plan"||!Array.isArray(schedule.rooms)||!Array.isArray(schedule.openings)||!schedule.court||!schedule.walk){
    append("p","A room and opening schedule is unavailable for these revisions.");return;
  }
  append("p",`${revision(earlier)} → ${revision(later)}. Saved plans only; not a compliance check or a recommendation.`);
  const names=new Map(schedule.rooms.map(r=>[r.id,r.name]));
  const table=make("table");table.setAttribute("aria-label","Clear plan areas in square metres");
  const head=make("thead"), header=make("tr");
  for(const label of ["Clear area (m²)",`r${earlier}`,`r${later}`,"Δ"]){
    const th=make("th",label);th.scope="col";header.append(th);
  }
  head.append(header);table.append(head);
  const body=make("tbody");
  for(const [name,row] of [...schedule.rooms.map(row=>[row.name,row]),["Open court",schedule.court],["Covered walk",schedule.walk]]){
    const line=make("tr"), th=make("th",name);th.scope="row";line.append(th);
    for(const val of [area(row.before?.area_mm2),area(row.after?.area_mm2),delta(row.delta_mm2,area)])line.append(make("td",val));
    body.append(line);
  }
  table.append(body);compareSchedule.append(table);
  append("p","Room areas use the inside faces of the saved walls; freestanding screens are not deducted.");
  if(Number.isFinite(schedule.walk.delta_clear_width_mm)&&schedule.walk.delta_clear_width_mm!==0)
    append("p",`Walk clear width: ${delta(schedule.walk.delta_clear_width_mm,n=>number.format(n))} mm.`);
  function openingName(row){
    if(row.id==="portal_entry")return "Exterior entrance";
    if(row.id==="portal_room_link"){
      const rooms=(row.after||row.before)?.nodes?.map(n=>names.get(n)).filter(Boolean);
      return rooms?.length?`${rooms.join(" ↔ ")} passage`:"Room-to-room passage";
    }
    if(/^portal_/.test(row.id)){
      const rooms=(row.after||row.before)?.nodes?.map(n=>names.get(n)).filter(Boolean);
      if(rooms?.length)return `${rooms.join(" and ")} to covered walk`;
    }
    return row.id;
  }
  function describe(value,showHostSpan=false){
    if(!value)return "Not present";
    const quantities=[];
    if(Number.isFinite(value.width_mm)&&Number.isFinite(value.height_mm))quantities.push(`${number.format(value.width_mm)} × ${number.format(value.height_mm)} mm`);
    if(Array.isArray(value.station_mm)&&value.station_mm.length===2&&value.station_mm.every(Number.isFinite))
      quantities.push(`station ${number.format((value.station_mm[0]+value.station_mm[1])/2)} mm ${value.axis==="x"?"east":"north"}`);
    if(showHostSpan&&Array.isArray(value.host_span_mm)&&value.host_span_mm.length===2&&value.host_span_mm.every(Number.isFinite))
      quantities.push(`host span ${value.host_span_mm.map(n=>number.format(n)).join("–")} mm`);
    if(Number.isFinite(value.sill_mm)&&value.sill_mm!==0)quantities.push(`sill ${number.format(value.sill_mm)} mm`);
    if(value.framed)quantities.push("framed");
    if(value.glazed)quantities.push("glazed");
    return [layerLabel(value.host),...quantities].join(" · ");
  }
  append("h4","Openings");
  const changes=schedule.openings.filter(row=>row.status!=="unchanged");
  if(!changes.length)append("p","No scheduled opening changes.");
  else{
    const list=make("ul");
    for(const row of changes){
      const spanChanged=Boolean(row.before&&row.after&&JSON.stringify(row.before.host_span_mm)!==JSON.stringify(row.after.host_span_mm));
      const li=make("li");li.append(make("strong",`${openingName(row)} · ${row.status}`),
        make("p",`${describe(row.before,spanChanged)} → ${describe(row.after,spanChanged)}`));list.append(li);
    }
    compareSchedule.append(list);
  }
  const details=make("details");
  details.append(make("summary","Sources and recorded protection"));
  const sources={courtyard_dxf:"Tagged courtyard DXF",archi_snapshot:"Transferred Archi copy",brief:"Written brief"};
  for(const [n,slot] of [[earlier,"before"],[later,"after"]]){
    const source=schedule.provenance?.[slot], lock=schedule.locks?.[slot];
    const kind=sources[source?.source_kind]||"Source not recorded here";
    const profile=source?.source_profile? ` (${source.source_profile})`:"";
    const count=Array.isArray(lock?.layer_locks)?lock.layer_locks.length:null;
    const protection=typeof lock?.exterior_locked==="boolean"?`Exterior ${lock.exterior_locked?"locked":"unlocked"}`+
      (count===null?"":`, ${count} layer or group ${count===1?"lock":"locks"}`):"Protection unavailable";
    details.append(make("p",`${revision(n)}: ${kind}${profile}. Recorded protection: ${protection}.`));
  }
  details.append(make("p","Areas and opening positions come from each saved plan. Archived protection is a record, not a change to current permissions."));
  compareSchedule.append(details);
}
$("compare-form").addEventListener("submit",async event=>{
  event.preventDefault();if(!project||busy||compareRun.disabled)return;
  clearCompare();
  const token=++compareToken;compareRun.disabled=true;
  compareNote("Comparing the exact solid geometry…");
  try{
    const earlier=Number(compareFrom.value), later=Number(compareTo.value), pid=project.id;
    const query=new URLSearchParams({from_revision:earlier,to_revision:later});
    const data=await request(route("/compare")+"?"+query);
    if(token!==compareToken||project?.id!==pid)return;
    const rows=data.layers||data.layer_results, totals=data.totals;
    if(!Array.isArray(rows)||!totals||!Number.isFinite(totals.added_mm3)||!Number.isFinite(totals.removed_mm3))
      throw Error("The comparison returned no verified volume results.");
    const number=new Intl.NumberFormat(undefined,{maximumFractionDigits:6});
    const volume=n=>number.format(n/1e9)+" m³";
    const changed=rows.filter(row=>row.added_mm3>0||row.removed_mm3>0);
    const label=`Revision ${compareFrom.value} → ${compareTo.value}`;
    compareNote(changed.length?`${label} · Added ${volume(totals.added_mm3)} · Removed ${volume(totals.removed_mm3)}`:`${label} · No geometry changed.`);
    compareStatus.dataset.addedMm3=totals.added_mm3;compareStatus.dataset.removedMm3=totals.removed_mm3;
    compareLayers.replaceChildren(...changed.map(row=>{
      const li=document.createElement("li");li.textContent=`${layerLabel(row.layer)}: +${volume(row.added_mm3)}, −${volume(row.removed_mm3)}`;return li;
    }));
    compareLayers.hidden=!changed.length;
    if(courtyardGraph())renderCompareSchedule(data.schedule,earlier,later);
    if(data.from_revision===earlier&&data.to_revision===later&&data.units==="mm3"&&
      data.method==="occt_symmetric_boolean_difference"){
      comparisonReport={id:pid,doc:{schema:"archi.revision-geometry-report.v1",from_revision:earlier,to_revision:later,
        units:data.units,method:data.method,totals,layers:rows}};
      compareDownload.hidden=false;
    }
  }catch(error){if(token===compareToken)compareNote(error.message,true);}
  finally{if(token===compareToken)compareRun.disabled=!compareFrom.value||!compareTo.value||compareFrom.value===compareTo.value;}
});
async function load(data,current=()=>true){
  clearChatCompareAnswer();
  clearCompare();
  const reset=project?.id!==data.id;
  const nextMeshes=await request(`/api/projects/${data.id}/export/mesh?revision=${data.revision}`);
  if(!current())return;
  chatRecovery=null;
  if(reset)orthogonalProject=null;
  project=data;
  bindCorridor(data);
  setupLockedLayout(data);
  resetNorthMove();
  resetPickedInterior();
  clearUnderlayReview(false);
  $("underlay-file").value="";
  clearSnapshotReview(false);
  clearCourtyardRestore();
  layerLockSay("");
  courtyardReview=null;
  const courtyard=Boolean(courtyardGraph(data)), split=savedSplitView(data), lineage=data.lineage_read_only===true||savedSixRoom(data);
  document.body.toggleAttribute("data-split-lineage",lineage);
  $("compare-cut").hidden=courtyard||lineage;
  $("compare-tools").hidden=lineage;
  $("workspace-sheets").hidden=split;
  if(reset)cutHeight.value="1000";
  for(const id of ["exact-edit-panel","partition-tools","restore-tools"])$(id).hidden=courtyard||lineage;
  $("plan-form").hidden=lineage||(courtyard&&!courtyardCanEdit(data));
  $("project-rules").hidden=lineage||(courtyard&&!data.project_features?.exterior_rules);
  const existingWindows=data.model.windows||[];
  const apertureTip=canAddCourtyardWindow(data)?(multiFacadeWindows(data)?
    "Add up to four apertures, with no more than two on any exterior wall. ":existingWindows.length?
    `Add a second aperture on the ${wallSide(existingWindows[0].host)} wall. `:
    courtyardWindowCapacity(data)===2?"Add up to two apertures on the same exterior wall. ":"Add one exterior window aperture. "):"";
  const frameTip=courtyardFrameTargets(data).length?"Add one timber grid by naming its aperture. ":"";
  const glazingTip=courtyardGlazingTarget(data)?"Add glazing to the named timber grid. ":"";
  const groupTip=canMoveCourtyardGroup(data)?"Move both windows on one wall together. ":"";
  const roofTip=canApplyRoomRoof(data)?"Add a concept roof over the rooms. ":"";
  const screenTip=canAddCourtScreen(data)?"Add one interior screen inside a named room. ":data.model.interior_screen?.passage?"Move the named screen passage. ":"";
  $("edit-capability").textContent=canMoveSixNorth(data)?"You opted into one North divider move. Preview it below.":savedSixRoom(data)?"Saved six-room revision. View or export the plan and 3D model. No further editing or restore.":split?"Five-room revision. Open Plan or 3D, or choose an earlier revision in History.":lineage?"Archived four-room revision. Plan, 3D and drawing sheets belong to this revision.":courtyard?(courtyardCanEdit(data)?(data.policy?.exterior_locked?
    screenTip+"Exterior stays locked. Review interior changes before saving. ":
    apertureTip+frameTip+glazingTip+groupTip+roofTip+screenTip+"You can also move the entrance. Review before saving. "):"")+
    (courtyardHasSheets(data)?"Ask for the drawing set to download sheets for the saved revision.":"Printable sheets aren’t available for this concept."):
    (data.project_features?.door_aperture_add&&!data.policy?.exterior_locked?
      "Move an opening or add one precisely dimensioned exterior door or window opening. Review before saving.":
      "Move an opening or add a timber grid. Review before saving.");
  syncCompareRevisions([]);
  loadWorkspaceChrome(reset);
  $("open-context").hidden=lineage;
  $("return-latest").hidden=!isHistorical(data);
  $("partition-readonly").hidden=!isHistorical(data);
  if(reset){
    $("project-rules").open=false;
    savedChangeSummaries=new Map();
    $("restore-tools").open=false;
    $("compare-tools").open=false;
    $("partition-tools").open=false;
    $("partition-add").reset();
    $("partition-mode").value="add";
    refreshPartitionAxis();
    refreshPartitionDoor();
  }
  refreshPartitionMode();
  partitionSay("");
  updateRules();
  rulesSay("");
  updateContext();
  contextSay("");
  clearChatProposal();
  chatSay("");
  const savedUrl=new URL(window.location.href);
  const sameProjectLink=savedUrl.searchParams.get("project")===data.id;
  const pinnedUrlRevision=savedUrl.searchParams.get("revision");
  if(!sameProjectLink||pinnedUrlRevision!==null&&pinnedUrlRevision!==String(data.revision)){
    savedUrl.searchParams.set("project",data.id);
    savedUrl.searchParams.delete("revision");
    window.history.replaceState(null,"",savedUrl);
  }
  refreshChat(data);
  $("instruction").value="";$("delta").value="";$("exact-edit-panel").open=false;
  loadOpeningPicker(data);
  loadNorthSplit(data);
  loadWestSplit(data);
  resetSixSuggestion(true);
  clearSix();
  loadOrientedWing(data);
  loadDividerEdit(data);
  loadNorthDoor(data);
  loadNorthChat(data);
  loadWestDivider();
  if(reset){
    $("project-title").textContent=sourceTitle||"Drawing project";
    azimuth=INITIAL_AZIMUTH;elevation=INITIAL_ELEVATION;manualCamera();$("view-iso").setAttribute("aria-pressed","true");
    if(hasFrames(data)&&!courtyard){
      const first=data.model.window_assemblies[0].opening;
      faceAssemblyWall(data.model.openings.find(item=>item.id===first)?.wall);
    }
  }
  $("revision").textContent="REVISION "+data.revision;
  $("revision").dataset.revision=data.revision;
  $("view-section").disabled=lineage;
  $("view-measure").disabled=lineage;
  if(lineage)setSectionOpen(false);
  closeMeasure();
  sectionRevision.max=latestRevision(data);sectionRevision.value=data.revision;
  if(reset||!sectionPosition.value)sectionSuggestion();
  clearSection("Choose a plane and coordinate for this revision.");
  $("result").hidden=false;
  $("opening").replaceChildren(...(data.model.openings||[]).map(o=>new Option(`${o.id} · ${o.wall}`,o.id)));
  $("restore-revision").max=latestRevision(data);
  $("restore-revision").value=isHistorical(data)?data.revision:Math.max(1,data.revision-1);
  $("warnings").replaceChildren(...data.warnings.map(w=>{const li=document.createElement("li");li.textContent=w;return li;}));
  const d=modelDimensions(data.model);
  $("dimensions").textContent=`${d.length} × ${d.depth} mm exterior · ${data.checks.solids} valid solids · ${(data.checks.volume_mm3/1e9).toFixed(4)} m³`;
  meshes=nextMeshes;
  presentationSource={id:data.id,revision:data.revision,parts:meshes};
  canvas.dataset.ready=String(Boolean(ctx));
  canvas.dataset.parts=meshes.length;
  $("empty-view").hidden=true;
  setupLayers(data.layers,reset);
  refreshModelViewPanel();
  populateWidthTweak();
  populateScreenInspector();
  const op=data.operation;
  if(!historyPanel.hidden)refreshHistory();
  if(split){switchViewer("plan");}
  else if(courtyard){
    if(viewerMode==="sheets"&&courtyardHasSheets(data))loadSheets(data);
    else if(reset||viewerMode!=="model")switchViewer("plan");
  }else if(viewerMode==="plan")switchViewer("model");
  else if(viewerMode==="sheets")loadSheets(data);
  status(canMoveSixNorth(data)?"Six rooms saved · one North divider move available.":savedSixRoom(data)?"Saved six-room revision · exterior and open court unchanged. View or export only.":split?(isHistorical(data)?`Viewing five-room revision ${data.revision} (read-only). Return to the latest revision to check supported edits.`:"Saved five-room revision · exterior and open court unchanged."):isHistorical(data)?`Viewing revision ${data.revision} (read-only). Go back to latest to edit.`:op.type==="opening_center_shift"?`${op.opening}: ${editMmFormat.format(op.from_mm)} → ${editMmFormat.format(op.to_mm)} mm. Revision validated.`:
    op.type==="door_aperture_add"?`Saved concept door opening ${op.aperture.id}. Only the ${op.aperture.wall} wall changed.`:
    op.type==="window_aperture_add"?`Saved unfilled window opening ${op.aperture.id}. Only the ${op.aperture.wall} wall changed.`:
    op.type==="courtyard_entry_relocate"?`Entrance moved from ${op.from_side} to ${op.to_side}. Rooms and canopy unchanged.`:
    op.type==="courtyard_window_add"?`Aperture ${op.opening} saved on the ${wallSide(op.host)} wall. No frame or glazing.`:
    op.type==="courtyard_window_frame_apply"?`Timber grid saved for ${op.opening}. Aperture unchanged; no glazing.`:
    op.type==="courtyard_window_group_move"?`Both windows moved on the ${wallSide(op.host)} wall in one revision.`:
    op.type==="courtyard_window_glaze"?`Saved six concept glazing panes for ${op.opening}. The timber grid and aperture stayed unchanged.`:
    op.type==="courtyard_room_roof_apply"?"Saved four room roof wings. The courtyard stays open, and the existing walk canopy is unchanged.":
    op.type==="courtyard_court_resize"?"Saved the new open court dimensions. The exterior enclosure and exterior openings are unchanged.":
    op.type==="courtyard_room_link_add"?`Saved the open passage between ${roomLinkNames(data.model,data.model.room_link)}. Exterior and covered-walk openings unchanged.`:
    op.type==="courtyard_entry_window_batch"?`Saved both changes in one revision: moved the entrance ${op.steps[0].to_side} and added ${op.steps[1].opening}.`:
    op.type==="courtyard_window_width"?`Saved ${op.opening} aperture width: ${briefFormat.format(op.from_width_mm)} → ${briefFormat.format(op.to_width_mm)} mm. Centre, height and sill unchanged.`:
    op.type==="courtyard_interior_screen_add"?`Interior screen saved in ${courtScreenRoom(data.model,data.model.interior_screen)}. Exterior unchanged.`:
    op.type==="courtyard_interior_passage_move"?"Interior passage move saved. Exterior unchanged.":
    op.type==="courtyard_restore"?`Restored geometry from revision ${op.restored_from} as revision ${data.revision}. Current locks and project brief kept.`:
    op.type==="courtyard_underlay_add"?"Saved a Plan reference. Model geometry is unchanged.":
    op.type==="window_group_shift"?`Moved ${op.members.length} windows on the ${op.wall} wall in one revision.`:
    op.type==="window_assembly_apply"?`Timber grid saved for ${op.openings.join(", ")}. Opening dimensions unchanged.`:
    op.type==="restore"?`Restored revision ${op.restored_from} as revision ${data.revision}.`:
    op.type==="rules_update"?(op.exterior_locked?"Exterior locked. Geometry unchanged.":"Exterior unlocked. Geometry unchanged.") :
    op.type==="layer_lock_update"?"Layer protection updated. Geometry unchanged.":
    op.type==="design_context_update"?"Project brief saved. Geometry unchanged.":
    op.type==="v4_door_offset"?"Doorway moved. Exterior unchanged.":
    ["v4_door_center","v4_door_recenter"].includes(op.type)?"Doorway centered on its partition. Exterior unchanged.":
    op.type==="v4_door_pair"?"Both doorways moved in one revision. Exterior unchanged.":
    ["partition_add","partition_doorway_move","partition_remove","v4_spanning_shift"].includes(op.type)?
      "Interior change validated. Exterior unchanged.":
    op.type==="import"&&data.policy?.exterior_locked&&["pdf","dxf","ifc"].includes(data.source?.kind)&&Number.isFinite(data.model.length)&&Number.isFinite(data.model.depth)&&Array.isArray(data.model.openings)?
      `Exterior locked · ${briefFormat.format(data.model.length)} × ${briefFormat.format(data.model.depth)} mm · ${data.model.openings.length} exterior openings. Check the shell before editing interiors.`:
    `Model built and validated. ${data.planner}.`);
}
function action(form,message,fn){
  $(form).addEventListener("submit",async e=>{
    e.preventDefault();if(busy)return;
    if(form==="edit-form"){
      if(chatNeedsReload())return;
      if(reviewedChat?.operation.type==="opening_center_shift")return commitReviewedChat();
    }
    // Read FormData before disabling controls.
    const payload=new FormData(e.currentTarget);
    const source=form==="upload-form"?$("pdf-file").files[0]:null;
    if(form==="upload-form"){
      if(pdfWidthReview)return;
      $("higher-floor-review-hint").hidden=true;
      clearPdfWidthReview();
      clearDxfInspection();
    }
    setBusy(true);status(message);
    try{await load(await fn(payload)); if(form==="upload-form") resetResolution();}
    catch(e){
      status(e.message,true);
      if(form==="upload-form"&&source?.name?.toLowerCase().endsWith(".pdf")&&source===$("pdf-file").files[0]&&
        !$("upload-form").hidden&&!sourceSection.hidden&&e.message.startsWith("Unsupported drawing scope: this PDF has a higher-floor drawing caption.")){
        $("higher-floor-review-hint").hidden=false;
      }else if(form==="upload-form"&&e.message.includes("Choose A101 or A201")) $("conflict-resolution").hidden=false;
      else if(source?.name?.toLowerCase().endsWith(".pdf")&&source===$("pdf-file").files[0]&&
        !$("upload-form").hidden&&!sourceSection.hidden&&/^Dimension conflict: [DW][0-9]{1,4} clear width:/.test(e.message)){
        $("conflict-resolution").hidden=true;
        pdfWidthReview={file:source,choices:null,page:null,preview:null};
        $("pdf-width-panel").hidden=false;
      }
    }finally{setBusy(false);}
  });
}
function resetResolution(){
  $("higher-floor-review-hint").hidden=true;
  $("conflict-resolution").hidden=true;
  $("door-width-source").value="";
  clearPdfWidthReview();
  clearDxfInspection();
}
function clearPdfWidthReview(){
  pdfWidthEpoch++;
  pdfWidthReview=null;
  $("pdf-width-panel").hidden=true;
  $("pdf-width-options").replaceChildren();
  $("pdf-width-result").textContent="";
  pdfWidthSay("");
  syncPdfWidthControls();
}
function pdfWidthSay(message,error=false){
  const el=$("pdf-width-status");
  el.textContent=message;
  el.dataset.error=String(error);
}
function syncPdfWidthControls(){
  const r=pdfWidthReview;
  $("upload-button").disabled=busy||Boolean(r);
  $("protect-import").disabled=busy||Boolean(r);
  $("pdf-width-discover").hidden=Boolean(r?.choices);
  $("pdf-width-discover").disabled=busy||!r;
  $("pdf-width-choices").hidden=!r?.choices;
  $("pdf-width-choices").disabled=busy||!r?.choices;
  $("pdf-width-preview").hidden=!r?.choices||Boolean(r.preview);
  $("pdf-width-preview").disabled=busy||!r?.page;
  $("pdf-width-create").hidden=!r?.preview;
  $("pdf-width-create").disabled=busy||!r?.preview;
  $("pdf-width-facts").hidden=!r?.preview;
  $("pdf-width-cancel").disabled=busy;
}
function validPdfWidthChoices(doc){
  return doc?.committed===false&&typeof doc.opening==="string"&&/^[DW][0-9]{1,4}$/.test(doc.opening)&&
    Array.isArray(doc.choices)&&doc.choices.length===2&&
    doc.choices.every(c=>Number.isInteger(c?.page)&&c.page>=1&&
      typeof c.sheet==="string"&&c.sheet.length>0&&c.sheet.length<=100&&Number.isFinite(c.width_mm)&&c.width_mm>0)&&
    doc.choices[0].page!==doc.choices[1].page&&doc.choices[0].width_mm!==doc.choices[1].width_mm;
}
function pdfWidthState(r,epoch){
  return r===pdfWidthReview&&epoch===pdfWidthEpoch&&r.file===$("pdf-file").files[0]&&
    !$("upload-form").hidden&&!sourceSection.hidden;
}
function pdfWidthForm(r,{page=false,apply=false}={}){
  const body=new FormData();
  body.set("pdf",r.file);
  if($("protect-import").checked)body.set("lock_exterior","true");
  if(page)body.set("pdf_width_page",String(r.page));
  if(apply)body.set("review_token",r.preview.review_token);
  return body;
}
function showPdfWidthChoices(r){
  $("pdf-width-legend").textContent=`Which width should Archi use for ${r.opening}?`;
  const options=r.choices.map(choice=>{
    const row=document.createElement("label"),input=document.createElement("input"),caption=document.createElement("span");
    row.className="pdf-width-option";
    input.type="radio";input.name="pdf-width-choice";input.value=String(choice.page);
    caption.textContent=`${choice.sheet} · Page ${choice.page} · ${briefFormat.format(choice.width_mm)} mm`;
    row.append(input,caption);
    input.addEventListener("change",()=>{
      if(busy||r!==pdfWidthReview||!input.checked)return;
      r.page=choice.page;
      r.preview=null;
      $("pdf-width-result").textContent="";
      pdfWidthSay("Selected. Preview this width before creating a project.");
      syncPdfWidthControls();
    });
    return row;
  });
  $("pdf-width-options").replaceChildren(...options);
}
$("pdf-width-discover").addEventListener("click",async()=>{
  const r=pdfWidthReview,epoch=pdfWidthEpoch;
  if(busy||!r||r.choices||!pdfWidthState(r,epoch))return;
  setBusy(true);pdfWidthSay("Checking the source pages…");
  try{
    const doc=await request("/api/pdf-width-review",{method:"POST",body:pdfWidthForm(r)});
    if(!pdfWidthState(r,epoch))return;
    if(doc.kind!=="pdf_width_choices"||!validPdfWidthChoices(doc))throw Error("The PDF did not return two reviewable width choices.");
    r.choices=doc.choices;
    r.opening=doc.opening;
    showPdfWidthChoices(r);
    pdfWidthSay("Choose one written width. The other dimensions must already agree.");
    status("PDF width conflict ready for review. No project created.");
  }catch(e){if(pdfWidthState(r,epoch))pdfWidthSay(e.message,true);}
  finally{setBusy(false);}
});
$("pdf-width-preview").addEventListener("click",async()=>{
  const r=pdfWidthReview,epoch=pdfWidthEpoch;
  if(busy||!r?.page||!pdfWidthState(r,epoch))return;
  const choice=r.choices.find(c=>c.page===r.page);
  if(!choice)return;
  setBusy(true);pdfWidthSay("Checking the model against the chosen width…");
  try{
    const doc=await request("/api/pdf-width-review",{method:"POST",body:pdfWidthForm(r,{page:true})});
    if(!pdfWidthState(r,epoch))return;
    const graph=doc.model, aperture=graph?.openings?.find(o=>o.id===r.opening);
    if(doc.kind!=="pdf_width_preview"||!validPdfWidthChoices(doc)||doc.opening!==r.opening||
      doc.selected_page!==choice.page||!r.choices.every(c=>doc.choices.some(d=>c.page===d.page&&c.sheet===d.sheet&&c.width_mm===d.width_mm))||
      !/^[a-f0-9]{32}\.[a-f0-9]{64}$/.test(doc.review_token)||aperture?.width!==choice.width_mm||
      ![graph.length,graph.depth].every(n=>Number.isFinite(n)&&n>0))throw Error("Could not verify this width preview.");
    r.preview=doc;
    $("pdf-width-result").textContent=`${r.opening}: ${briefFormat.format(aperture.width)} mm clear width from ${choice.sheet}, page ${choice.page}. Exterior footprint ${briefFormat.format(graph.length)} × ${briefFormat.format(graph.depth)} mm.`;
    pdfWidthSay("Preview only. Create a project to save this choice.");
    status("PDF width preview checked. No project created.");
  }catch(e){if(pdfWidthState(r,epoch))pdfWidthSay(e.message,true);}
  finally{setBusy(false);}
});
$("pdf-width-create").addEventListener("click",async()=>{
  const r=pdfWidthReview,epoch=pdfWidthEpoch;
  if(busy||!r?.preview||r.page!==r.preview.selected_page||!pdfWidthState(r,epoch))return;
  const body=pdfWidthForm(r,{page:true,apply:true});
  r.preview=null;
  setBusy(true);pdfWidthSay("Creating the reviewed project…");
  try{
    const doc=await request("/api/projects/from-pdf-width-review",{method:"POST",body});
    sourceTitle=r.file.name.replace(/\.pdf$/i,"").replaceAll("_"," ")||"Drawing project";
    resetResolution();
    await load(doc);
  }catch(e){if(pdfWidthState(r,epoch))pdfWidthSay(e.message,true);else status(e.message,true);}
  finally{setBusy(false);}
});
$("pdf-width-cancel").addEventListener("click",()=>{
  if(busy)return;
  clearPdfWidthReview();
  status("Review canceled. No project was created.");
  $("pdf-file").focus();
});
let inspectionSerial=0,dxfShellEpoch=0,dxfShellOptions=[],dxfShellReviewed=null;
const dxfShellFields=["dxf-shell-outer","dxf-shell-inner","dxf-shell-height","dxf-shell-slab"];
function shellDraft(){
  const [o,i,h,s]=dxfShellFields.map(id=>$(id).value);
  if(![o,i,h,s].every(v=>/^[0-9]{1,4}$/.test(v)))return null;
  const [outer,inner,height,slab]=[o,i,h,s].map(Number);
  if(outer===inner||!dxfShellOptions.some(c=>c.index===outer)||!dxfShellOptions.some(c=>c.index===inner)||
     height<1800||height>6500||slab<40||slab>600)return null;
  return {outer_index:outer,inner_index:inner,wall_height_mm:height,slab_thickness_mm:slab};
}
function shellReadout(value="",error=false){
  const s=$("dxf-shell-status");
  s.textContent=value;s.dataset.error=String(error);
}
function syncDxfShellControls(){
  for(const id of dxfShellFields)$(id).disabled=busy;
  $("dxf-shell-review").disabled=busy||!shellDraft();
  $("dxf-shell-create").disabled=busy||!dxfShellReviewed;
}
function invalidateDxfShell(){
  dxfShellEpoch++;
  dxfShellReviewed=null;
  $("dxf-shell-dimensions").textContent="";
  $("dxf-shell-result").hidden=true;
  shellReadout();
}
function clearDxfShell(){
  invalidateDxfShell();
  dxfShellOptions=[];
  for(const id of dxfShellFields){
    if($(id).tagName==="SELECT")$(id).replaceChildren();
    $(id).value="";
  }
  const panel=$("dxf-shell-controls");
  panel.hidden=true;panel.open=false;
  syncDxfShellControls();
}
function markDxfShellChoices(){
  const [outer,inner]=dxfShellFields.map(id=>Number($(id).value));
  for(const p of $("inspect-dxf-preview").querySelectorAll("[data-dxf-entity]")){
    const n=Number(p.dataset.dxfEntity);
    if(n===outer&&outer!==inner)p.dataset.shellRole="outer";
    else if(n===inner&&outer!==inner)p.dataset.shellRole="inner";
    else delete p.dataset.shellRole;
  }
}
function loadDxfShellOptions(data,box,size){
  const options=data.whole_mm_rectangles;
  if(!Array.isArray(options)||options.length>data.entity_count)return;
  const ids=new Set();
  for(const c of options){
    if(!Number.isSafeInteger(c?.index)||c.index<1||c.index>data.entity_count||ids.has(c.index)||
       !box(c.bounds_mm)||!c.bounds_mm.every(Number.isSafeInteger)||
       data.primitives[c.index-1]?.kind!=="LWPOLYLINE"||c.layer!==data.primitives[c.index-1].layer)return;
    ids.add(c.index);
  }
  if(options.length<2)return;
  dxfShellOptions=options;
  for(const id of dxfShellFields.slice(0,2)){
    const el=$(id);
    el.replaceChildren(new Option("Select a contour",""),...options.map(c=>new Option(
      `#${c.index} · ${c.layer} · ${size(c.bounds_mm)}`,String(c.index))));
  }
  $("dxf-shell-controls").hidden=false;
  syncDxfShellControls();
}
for(const id of dxfShellFields)$(id).addEventListener("input",()=>{
  invalidateDxfShell();markDxfShellChoices();syncDxfShellControls();
});
$("dxf-shell-review").addEventListener("click",async()=>{
  const file=dxfInspectionSource(),d=shellDraft();
  if(busy||!file||!d||$("dxf-shell-controls").hidden)return;
  invalidateDxfShell();
  const serial=dxfShellEpoch,source=inspectionSerial;
  const current=()=>serial===dxfShellEpoch&&source===inspectionSerial&&dxfInspectionSource()===file&&
    !sourceSection.hidden&&!$("upload-form").hidden;
  setBusy(true);shellReadout("Checking selected contours…");
  try{
    const dxf_base64=await localFileBase64(file);
    if(!current())return;
    const reply=await send("/api/dxf-shell/preview",{...d,dxf_base64});
    if(!current())return;
    const m=reply.model,s=reply.selection;
    if(reply.kind!=="dxf_shell_review"||reply.committed!==false||reply.policy?.exterior_locked!==true||
       typeof reply.review_token!=="string"||!/^[0-9a-f]{32}\.[0-9a-f]{64}$/.test(reply.review_token)||
       !m||![m.length,m.depth,m.thickness,m.height,m.slab].every(n=>Number.isSafeInteger(n)&&n>0)||
       !Array.isArray(m.openings)||m.openings.length||m.partitions||m.window_assemblies||
       m.height!==d.wall_height_mm||m.slab!==d.slab_thickness_mm||
       s?.outer?.index!==d.outer_index||s?.inner?.index!==d.inner_index)
      throw Error("The reviewed shell no longer matches your choices.");
    dxfShellReviewed={draft:d,dxf_base64,file,review_token:reply.review_token};
    const fmt=n=>new Intl.NumberFormat().format(n);
    $("dxf-shell-dimensions").textContent=`Shell ${fmt(m.length)} × ${fmt(m.depth)} mm · ${fmt(m.thickness)} mm walls · ${fmt(m.height)} mm high · ${fmt(m.slab)} mm slab`;
    $("dxf-shell-result").hidden=false;
    shellReadout("Reviewed. No project has been created.");
  }catch(error){if(current())shellReadout(error.message,true);}
  finally{setBusy(false);}
});
$("dxf-shell-create").addEventListener("click",async()=>{
  const r=dxfShellReviewed,d=shellDraft();
  if(busy||!r||r.file!==dxfInspectionSource()||JSON.stringify(d)!==JSON.stringify(r.draft))return;
  const serial=dxfShellEpoch;
  $("pdf-file").disabled=true;
  setBusy(true);shellReadout("Creating the reviewed shell…");
  try{
    const result=await send("/api/projects/from-dxf-shell-review",{
      ...r.draft,dxf_base64:r.dxf_base64,review_token:r.review_token
    });
    sourceTitle=r.file.name.replace(/\.dxf$/i,"").replaceAll("_"," ")||"Reviewed DXF shell";
    resetResolution();
    await load(result);
  }catch(error){
    if(serial===dxfShellEpoch)shellReadout(error.message,true);else status(error.message,true);
  }finally{$("pdf-file").disabled=false;setBusy(false);}
});
const rasterBimFields={
  width_mm:"raster-bim-width",depth_mm:"raster-bim-depth",wall_height_mm:"raster-bim-height",
  slab_thickness_mm:"raster-bim-slab",doorway_height_mm:"raster-bim-door-height"
};
let rasterBimEpoch=0,rasterBimPending=false,rasterBimInput=null,rasterBimReviewed=null;
const rasterBimCropFields=["left","top","right","bottom"].map(x=>"raster-bim-crop-"+x);
// The file stays local until Inspect; the server remains authoritative.
let cropSource=null,cropCorner=null,cropPreviewEpoch=0;
const cropHelp=text=>{$("raster-bim-crop-help").textContent=text;};
function clearCropPreview(){
  cropPreviewEpoch++;
  if(cropSource)cropSource.bitmap.close();
  cropSource=cropCorner=null;
  const c=$("raster-bim-crop-source");
  c.hidden=true;c.width=c.height=1;
  cropHelp("");
}
function cropPngSize(buffer){
  const view=new DataView(buffer);
  const bad=()=>{throw Error("Choose a simple supported PNG up to 1 MiB for this preview.");};
  if(view.byteLength<45||view.byteLength>1048576||view.getUint32(0)!==0x89504e47||
     view.getUint32(4)!==0x0d0a1a0a||view.getUint32(8)!==13||view.getUint32(12)!==0x49484452)bad();
  const w=view.getUint32(16),h=view.getUint32(20),mode=view.getUint16(24);
  if(w<30||h<30||w>1200||h>1200||w*h>900000||![0x0100,0x0800,0x0802].includes(mode)||
     view.getUint16(26)!==0||view.getUint8(28)!==0)bad();
  let offset=33,foundData=false;
  for(let count=1;count<256&&offset+12<=view.byteLength;count++){
    const n=view.getUint32(offset),tag=view.getUint32(offset+4);
    offset+=n+12;
    if(offset>view.byteLength)break;
    if(tag===0x49454e44&&n===0&&foundData&&offset===view.byteLength)return [w,h];
    if(tag!==0x49444154)break;
    foundData=true;
  }
  bad();
}
function drawCropSource(){
  if(!cropSource)return;
  const {bitmap}=cropSource,c=$("raster-bim-crop-source"),ctx=c.getContext("2d");
  ctx.drawImage(bitmap,0,0);
  ctx.strokeStyle="#4533ac";ctx.lineWidth=Math.max(2,bitmap.width/250);
  if(cropCorner){
    const [x,y]=cropCorner,r=ctx.lineWidth*2;
    ctx.beginPath();ctx.moveTo(x-r,y);ctx.lineTo(x+r,y);ctx.moveTo(x,y-r);ctx.lineTo(x,y+r);ctx.stroke();
    return;
  }
  try{
    const bounds=rasterBimCropDraft().crop_px;
    if(!bounds)return;
    const [x,y,X,Y]=bounds;
    if(X<=bitmap.width&&Y<=bitmap.height)ctx.strokeRect(x,y,X-x,Y-y);
  }catch(_){/* Numeric entry can be incomplete. */}
}
function cropChanged(){
  resetRasterBimFile();
  rasterBimReadout("Selected region changed. Inspect again.");
  drawCropSource();
}
$("raster-bim-crop-preview-button").addEventListener("click",async()=>{
  if(rasterBimPending||(cropSource&&cropSource.file===rasterBimFile()))return;
  clearCropPreview();
  const file=rasterBimFile(),id=cropPreviewEpoch,live=()=>id===cropPreviewEpoch&&file===rasterBimFile()&&
    $("raster-bim-panel").open&&$("raster-bim-crop-controls").open&&
    !$("upload-form").hidden&&!$("source-section").hidden;
  if(!file||file.size<45||file.size>1048576){cropHelp("Choose one top-down PNG up to 1 MiB.");return;}
  cropHelp("Reading a local preview…");
  try{
    const bytes=await file.arrayBuffer();
    if(!live())return;
    const [w,h]=cropPngSize(bytes);
    const bitmap=await createImageBitmap(new Blob([bytes],{type:"image/png"}),{imageOrientation:"none"});
    if(!live()){bitmap.close();return;}
    if(bitmap.width!==w||bitmap.height!==h){bitmap.close();throw Error("The preview does not match the source image dimensions.");}
    cropSource={file,bitmap};
    const c=$("raster-bim-crop-source");c.width=w;c.height=h;c.hidden=false;
    drawCropSource();
    cropHelp("Select two opposite corners, or enter precise bounds below. Original: "+w+" × "+h+" pixels.");
  }catch(error){if(live())cropHelp(error.message);}
});
$("raster-bim-crop-clear").addEventListener("click",()=>{
  if(rasterBimPending)return;
  cropCorner=null;
  for(const id of rasterBimCropFields)$(id).value="";
  cropChanged();cropHelp("Selection cleared. Inspect the whole image or choose two new corners.");
});
$("raster-bim-crop-source").addEventListener("click",event=>{
  if(rasterBimPending||!cropSource||cropSource.file!==rasterBimFile())return;
  const c=event.currentTarget,rect=c.getBoundingClientRect();
  const u=(event.clientX-rect.left)/rect.width,v=(event.clientY-rect.top)/rect.height;
  if(!Number.isFinite(u)||!Number.isFinite(v)||u<0||u>1||v<0||v>1)return;
  const point=[Math.round(u*c.width),Math.round(v*c.height)];
  if(!cropCorner){
    cropCorner=point;
    for(const id of rasterBimCropFields)$(id).value="";
    cropChanged();cropHelp("First corner: "+point.join(", ")+". Select the opposite corner.");
    return;
  }
  const [x,y]=cropCorner,[X,Y]=point,bounds=[Math.min(x,X),Math.min(y,Y),Math.max(x,X),Math.max(y,Y)];
  if(bounds[2]-bounds[0]<30||bounds[3]-bounds[1]<30||(bounds[0]===0&&bounds[1]===0&&bounds[2]===c.width&&bounds[3]===c.height)){
    cropHelp("Choose a region at least 30 × 30 pixels and smaller than the original. Select another opposite corner.");return;
  }
  cropCorner=null;
  rasterBimCropFields.forEach((id,i)=>{$(id).value=String(bounds[i]);});
  cropChanged();cropHelp("Selected region: "+bounds.join(", ")+". Check the bounds, then inspect.");
});
function rasterBimCropDraft(){
  if(cropCorner)throw Error("Select the opposite corner or clear the selection before inspecting.");
  const fields=rasterBimCropFields.map(id=>$(id).value);
  if(fields.every(v=>v===""))return {};
  if(!fields.every(v=>/^[0-9]{1,4}$/.test(v)))throw Error("Enter all four region bounds in whole source-image pixels.");
  const [x,y,X,Y]=fields.map(Number);
  if(X-x<30||Y-y<30||X>1200||Y>1200)throw Error("Choose a region at least 30 by 30 pixels within the image.");
  return {crop_px:[x,y,X,Y]};
}
function rasterBimCropEvidence(region,requested,layout){
  if(!requested)return region===undefined;
  if(!region ||JSON.stringify(region.crop_px)!==JSON.stringify(requested)||!rasterBimHash(region.crop_pixels_sha256))return false;
  const [x,y,X,Y]=requested,[w,h]=[region.source_width_px,region.source_height_px];
  return Number.isSafeInteger(w)&&Number.isSafeInteger(h)&&w>=X&&h>=Y&&w<=1200&&h<=1200&&w*h<=900000
    &&(x!==0||y!==0||X!==w||Y!==h)&&X-x===layout?.width_px&&Y-y===layout?.height_px;
}
const rasterBimFile=()=> $("raster-bim-file").files[0];
function resetRasterBimReview(){
  rasterBimEpoch++;
  rasterBimReviewed=null;
  $("raster-bim-reviewed").hidden=true;
  $("raster-bim-create").disabled=true;
  $("raster-bim-dimensions").textContent="";
  $("raster-bim-verified-heights").textContent="";
}
function resetRasterBimFile(){
  resetRasterBimReview();
  rasterBimInput=null;
  $("raster-bim-evidence").hidden=true;
  $("raster-bim-confirm").checked=$("raster-bim-second").checked=false;
  delete $("raster-bim-overlay").dataset.secondGap;
  delete $("raster-bim-overlay").dataset.crop;
  $("raster-bim-overlay").width=1;$("raster-bim-overlay").height=1;
}
function rasterBimReadout(text){$("raster-bim-status").textContent=text;}
function rasterBimDraft(){
  const measurements={};
  for(const [k,field] of Object.entries(rasterBimFields)){
    const raw=$(field).value;
    if(!/^[0-9]{1,6}$/.test(raw)||Number(raw)<1||Number(raw)>100000)
      throw Error("Enter the independently known width and depth and the three vertical dimensions in whole mm.");
    measurements[k]=Number(raw);
  }
  if(rasterBimInput?.pair){
    if(!$("raster-bim-confirm").checked||!$("raster-bim-second").checked)
      throw Error("Confirm each highlighted doorway separately before review.");
    return {measurements,confirmed_gaps_px:rasterBimInput.gaps};
  }
  if(!$("raster-bim-confirm").checked)throw Error("Confirm the highlighted interior gap is one doorway first.");
  return {measurements,confirmed_hosted_doorway:true};
}
function rasterBimHash(x){return typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);}
function rasterBimLayout(d,pairGaps=null){
  if(!d||!Number.isSafeInteger(d.width_px)||!Number.isSafeInteger(d.height_px)||
     d.width_px<30||d.height_px<30||d.width_px>1200||d.height_px>1200||d.width_px*d.height_px>900000)
    throw Error("This evidence does not match the supported image dimensions.");
  const rect=x=>Array.isArray(x)&&x.length===4&&x.every(Number.isSafeInteger)&&
    x[0]>=0&&x[1]>=0&&x[0]<x[2]&&x[1]<x[3]&&x[2]<=d.width_px&&x[3]<=d.height_px;
  if(!rect(d.outer_px)||!rect(d.inner_px)||!Array.isArray(d.traces_px)||d.traces_px.length!==(pairGaps?4:2)||!d.traces_px.every(rect))
    throw Error("The pixel overlay has an invalid contour.");
  if(pairGaps){
    if(!Array.isArray(pairGaps)||pairGaps.length!==2||!pairGaps.every(rect))
      throw Error("The two observed door gaps could not be verified.");
    return pairGaps;
  }
  const [a,b]=d.traces_px;
  const horizontal=a[1]===b[1]&&a[3]===b[3]&&a[2]<b[0];
  const vertical=a[0]===b[0]&&a[2]===b[2]&&a[3]<b[1];
  if(horizontal===vertical)throw Error("One aligned opening could not be verified.");
  return horizontal?[a[2],a[1],b[0],a[3]]:[a[0],a[3],a[2],b[1]];
}
function rasterBimGapLabel(gap,id,layout,region){
  // The pairing service only supports perpendicular pairs. Determine direction
  // from the two trace faces, rather than an aspect-ratio guess for a thin gap.
  const [x,y,X,Y]=gap;
  const horizontal=layout.traces_px.some(r=>r[2]===x&&r[1]===y&&r[3]===Y)&&
                   layout.traces_px.some(r=>r[0]===X&&r[1]===y&&r[3]===Y);
  const [dx,dy]=region?.crop_px||[0,0];
  const position=`image x ${x+dx}–${X+dx}, y ${y+dy}–${Y+dy} pixels`;
  return `${id}, ${horizontal?"horizontal":"vertical"} partition, ${position}`;
}
function rasterBimPaintGapIds(painter,gaps,w,h){
  const font=Math.max(9,w*.043),pad=font*.2,boxH=font+pad*2;
  painter.font=`bold ${font}px sans-serif`;painter.textBaseline="middle";
  const placed=[];
  for(const [i,[x,y,X,Y]] of gaps.entries()){
    const tag=`D0${i+1}`,boxW=painter.measureText(tag).width+pad*2;
    const cx=(x+X)/2,cy=(y+Y)/2;
    const clamp=(v,size,total)=>Math.max(1,Math.min(v,total-size-1));
    const options=[[cx-boxW/2,y-boxH-pad],[cx-boxW/2,Y+pad],[X+pad,cy-boxH/2],[x-boxW-pad,cy-boxH/2]]
      .map(([a,b])=>[clamp(a,boxW,w),clamp(b,boxH,h)]);
    const [a,b]=options.find(([qx,qy])=>placed.every(([px,py,pW,pH])=>
      qx+boxW<px||px+pW<qx||qy+boxH<py||py+pH<qy))
      ||[w-boxW-1,i*(boxH+2)+1];
    placed.push([a,b,boxW,boxH]);
    painter.strokeStyle="#1a2634";painter.beginPath();painter.moveTo(cx,cy);
    painter.lineTo(a+boxW/2,b+boxH/2);painter.stroke();
    painter.fillStyle="#ffffff";painter.fillRect(a,b,boxW,boxH);
    painter.strokeRect(a,b,boxW,boxH);
    painter.fillStyle="#172333";painter.fillText(tag,a+pad,b+boxH/2);
  }
}
async function rasterBimDraw(input,whenCurrent){
  const evidence=input.layout,verified=rasterBimLayout(evidence,input.pair?input.gaps:null),
    [gap,second]=input.pair?verified:[verified],bitmap=await createImageBitmap(input.file);
  try{
    if(!whenCurrent())return;
    const region=input.region,[dx,dy,Xc,Yc]=region?.crop_px||[0,0,bitmap.width,bitmap.height];
    if(bitmap.width!==(region?.source_width_px??evidence.width_px)||bitmap.height!==(region?.source_height_px??evidence.height_px))
      throw Error("This overlay does not match the selected image.");
    const c=$("raster-bim-overlay");c.width=bitmap.width;c.height=bitmap.height;
    const painter=c.getContext("2d");
    painter.drawImage(bitmap,0,0);painter.lineWidth=Math.max(1,bitmap.width/240);
    if(region){
      painter.strokeStyle="#4533ac";painter.strokeRect(dx,dy,Xc-dx,Yc-dy);
      c.dataset.crop=region.crop_px.join(",");
    }
    for(const [boxes,color] of [[[evidence.outer_px,evidence.inner_px],"#2462b6"],[evidence.traces_px,"#bc5926"],[[gap],"#007b61"],[second?[second]:[],"#4533ac"]]){
      painter.strokeStyle=color;
      for(const [x,y,X,Y] of boxes)painter.strokeRect(x+dx,y+dy,X-x,Y-y);
    }
    const sourceGap=([x,y,X,Y])=>[x+dx,y+dy,X+dx,Y+dy];
    c.dataset.gap=sourceGap(gap).join(",");
    if(second){c.dataset.secondGap=sourceGap(second).join(",");rasterBimPaintGapIds(painter,[sourceGap(gap),sourceGap(second)],bitmap.width,bitmap.height);}
  }finally{bitmap.close();}
}
async function rasterBimWork(action){
  if(rasterBimPending||busy||$("upload-form").hidden||$("source-section").hidden)return;
  rasterBimPending=true;
  $("raster-bim-inspect").disabled=$("raster-bim-review").disabled=$("raster-bim-create").disabled=true;
  try{await action();}
  catch(error){rasterBimReadout(error.message);}
  finally{
    rasterBimPending=false;
    $("raster-bim-inspect").disabled=$("raster-bim-review").disabled=false;
    $("raster-bim-create").disabled=!rasterBimReviewed;
  }
}
const rasterBimCurrent=(epoch,file)=>rasterBimEpoch===epoch&&rasterBimFile()===file&&
  $("raster-bim-panel").open&&!$("upload-form").hidden&&!$("source-section").hidden;
$("raster-bim-file").addEventListener("change",()=>{
  for(const id of rasterBimCropFields)$(id).value="";
  clearCropPreview();resetRasterBimFile();rasterBimReadout("");
});
$("raster-bim-profile").addEventListener("change",()=>{
  for(const id of rasterBimCropFields)$(id).value="";
  clearCropPreview();resetRasterBimFile();rasterBimReadout("");
});
for(const id of rasterBimCropFields)
  $(id).addEventListener("input",()=>{
    cropCorner=null;cropChanged();
    try{
      const bounds=rasterBimCropDraft().crop_px;
      cropHelp(bounds?"Selected region: "+bounds.join(", ")+". Check the bounds, then inspect.":"No region selected. Inspect the whole image or choose a region.");
    }catch(_){cropHelp("Enter four valid pixel bounds, then inspect.");}
  });
for(const id of [...Object.values(rasterBimFields),"raster-bim-confirm","raster-bim-second"])
  $(id).addEventListener("input",()=>{resetRasterBimReview();if(rasterBimInput)rasterBimReadout("Dimensions or confirmation changed. Review again before creating.");});
$("raster-bim-panel").addEventListener("toggle",()=>{if(!$("raster-bim-panel").open){clearCropPreview();resetRasterBimFile();rasterBimReadout("");}});
$("raster-bim-crop-controls").addEventListener("toggle",()=>{if(!$("raster-bim-crop-controls").open&&!cropCorner)clearCropPreview();});
$("raster-bim-inspect").addEventListener("click",()=>rasterBimWork(async()=>{
  resetRasterBimFile();
  const file=rasterBimFile(),epoch=rasterBimEpoch,live=()=>rasterBimCurrent(epoch,file);
  if(!file||file.size<1||file.size>1048576)throw Error("Choose one top-down PNG up to 1 MiB.");
  rasterBimReadout("Checking the exact pixel evidence…");
  const bytes=new Uint8Array(await file.arrayBuffer());
  let sample="";
  for(let i=0;i<bytes.length;i+=8192)sample+=String.fromCharCode(...bytes.subarray(i,i+8192));
  const png_base64=btoa(sample);
  if(!live())return;
  const pair=$("raster-bim-profile").value==="pair",endpoint=pair?"raster-bim-pair":"raster-bim";
  const crop=rasterBimCropDraft();
  const response=await send("/api/"+endpoint+"/inspect",{png_base64,...crop});
  if(!live())return;
  if(response.kind!==(pair?"raster_bim_pair_evidence":"raster_bim_evidence")||response.measured!==false||response.committed!==false||!rasterBimHash(response.source_sha256)||
     !rasterBimCropEvidence(response.reviewed_crop,crop.crop_px,response.layout))
    throw Error("The unscaled evidence could not be verified.");
  const input={file,png_base64,layout:response.layout,digest:response.source_sha256,pair,endpoint,gaps:response.gaps_px,crop,region:response.reviewed_crop};
  await rasterBimDraw(input,live);
  if(!live())return;
  rasterBimInput=input;
  $("raster-bim-second-label").hidden=!pair;
  const canvas=$("raster-bim-overlay");
  canvas.setAttribute("aria-label",pair
    ?"Original image with observed shell, partition traces, and two labeled doorway gaps D01 and D02"
    :"Original image with observed raster shell, partition traces and doorway-gap evidence");
  $("raster-bim-legend").textContent=pair
    ?(input.region?"Purple: selected region on the original image. ":"")+"Blue: shell. Orange: partition traces. D01 and D02 label the two observed gaps. Pixel positions below are measured from the image’s top-left and do not imply physical scale."
    :input.region?"Purple: selected region on the original image. Blue: shell. Orange: partition traces. Green: doorway gap. Everything outside purple is excluded."
    :"Blue: outer and inner shell. Orange: partition traces. Green: doorway gap. Correct the entered dimensions or replace the PNG if the overlay is wrong.";
  $("raster-bim-confirm-label").textContent=pair
    ?`Confirm doorway ${rasterBimGapLabel(input.gaps[0],"D01",input.layout,input.region)}.`
    :"I confirm the highlighted interior gap is a doorway.";
  if(pair)$("raster-bim-second-text").textContent=`Confirm doorway ${rasterBimGapLabel(input.gaps[1],"D02",input.layout,input.region)}.`;
  $("raster-bim-creation-note").textContent=pair
    ?"Preview only. Create a project to save both editable partitions and hosted doorways, with the exterior locked."
    :"Preview only. Create a project to save editable P01 and its hosted doorway D01, with the exterior locked.";
  $("raster-bim-evidence").hidden=false;
  rasterBimReadout("Image evidence only. Enter two independently known dimensions; the image has not been measured or saved.");
}));
$("raster-bim-review").addEventListener("click",()=>rasterBimWork(async()=>{
  resetRasterBimReview();
  const input=rasterBimInput,epoch=rasterBimEpoch;
  if(!input||rasterBimFile()!==input.file)throw Error("Inspect the selected PNG first.");
  const draft={png_base64:input.png_base64,...input.crop,...rasterBimDraft()};
  const response=await send("/api/"+input.endpoint+"/review",draft);
  if(!rasterBimCurrent(epoch,input.file))return;
  if(response.kind!==(input.pair?"raster_bim_pair_review":"raster_bim_review")||response.committed!==false||response.policy?.exterior_locked!==true||
     response.source_sha256!==input.digest||JSON.stringify(response.evidence?.layout)!==JSON.stringify(input.layout)||
     JSON.stringify(response.evidence?.reviewed_crop)!==JSON.stringify(input.region)||
     !/^[a-f0-9]{32}\.[a-f0-9]{64}$/.test(response.review_token)||
     response.model?.partitions?.length!==(input.pair?2:1) || (input.pair && (JSON.stringify(response.evidence?.confirmed_gaps_px)!==JSON.stringify(input.gaps) || response.model.partitions[1].id!=="P02" || response.model.partitions[1].doorway?.id!=="D02"))||response.model.partitions[0].id!=="P01"||
     response.model.partitions[0].doorway?.id!=="D01")
    throw Error("The measured review did not match the selected raster and hosted doorway.");
  const scale=response.evidence.scale;
  if(!Number.isSafeInteger(scale?.numerator)||!Number.isSafeInteger(scale?.denominator)||
     scale.numerator<=0||scale.denominator<=0)
    throw Error("The calibration response did not supply an exact scale.");
  const perPixel=scale.denominator===1?String(scale.numerator):scale.numerator+"/"+scale.denominator;
  $("raster-bim-dimensions").textContent=`${response.model.length} × ${response.model.depth} mm · both axes ${perPixel} mm per pixel · ${input.pair?"P01/D01 and P02/D02":"P01 and D01"}.`;
  const m=draft.measurements;
  $("raster-bim-verified-heights").textContent=`Reviewed, not image-measured: ${m.wall_height_mm} mm walls, ${m.slab_thickness_mm} mm slab, ${m.doorway_height_mm} mm doorway height${input.pair?" (both openings)":""}.`;
  $("raster-bim-reviewed").hidden=false;
  rasterBimReadout("Both dimensions agree with the same scale. Review only; no project saved.");
  rasterBimReviewed={draft,epoch,file:input.file,endpoint:input.endpoint,pair:input.pair,token:response.review_token,digest:input.digest,region:input.region};
}));
$("raster-bim-create").addEventListener("click",()=>rasterBimWork(async()=>{
  const entry=rasterBimReviewed;
  if(!entry||!rasterBimCurrent(entry.epoch,entry.file))throw Error("Review the current evidence before creating.");
  if(JSON.stringify({png_base64:rasterBimInput.png_base64,...rasterBimCropDraft(),...rasterBimDraft()})!==JSON.stringify(entry.draft))
    throw Error("The selected region or dimensions changed. Inspect and review again.");
  resetRasterBimReview();
  const fields=[$("raster-bim-file"),$("raster-bim-profile"),$("raster-bim-confirm"),$("raster-bim-second"),...rasterBimCropFields.map($),...Object.values(rasterBimFields).map($)];
  for(const field of fields)field.disabled=true;
  setBusy(true);
  try{
    const saved=await send("/api/projects/from-"+entry.endpoint+"-review",{...entry.draft,review_token:entry.token});
    if(saved.revision!==1||saved.source?.kind!=="raster"||saved.source?.sha256!==entry.digest||
       JSON.stringify(saved.source?.raster_bim?.reviewed_crop)!==JSON.stringify(entry.region)||saved.policy?.exterior_locked!==true||
       saved.model?.partitions?.[0]?.doorway?.id!=="D01" || (entry.pair && saved.model?.partitions?.[1]?.doorway?.id!=="D02"))
      throw Error("The created revision could not be verified. Check Saved projects before trying again.");
    sourceTitle=entry.file.name.replace(/\.png$/i,"")||"Measured PNG plan";
    clearCropPreview();resetRasterBimFile();
    await load(saved);
  }finally{
    for(const field of fields)field.disabled=false;
    setBusy(false);
  }
}));
const dxfInspectionSource=()=>$("pdf-file").files[0];
function clearDxfInspection(){
  inspectionSerial++;
  $("measured-l-hint").hidden=true;
  $("measured-l-fingerprint").textContent="";
  $("measured-l-copy").disabled=true;
  $("measured-l-copy").onclick=null;
  $("measured-l-copy-status").textContent="";
  $("measured-l-instructions").hidden=true;
  $("measured-l-instructions").open=false;
  clearDxfShell();
  $("inspect-dxf-panel").hidden=true;
  $("inspect-dxf-preview").hidden=true;
  $("inspect-dxf-preview").setAttribute("hidden","");
  $("inspect-dxf-preview").replaceChildren();
  $("inspect-dxf-size").hidden=true;
  $("inspect-dxf-size").textContent="";
  $("inspect-dxf-layers").replaceChildren();
  $("inspect-dxf-detail").hidden=true;
  $("inspect-dxf-status").textContent="";
  $("inspect-dxf-status").dataset.error="false";
  $("inspect-dxf-button").hidden=!/\.dxf$/i.test(dxfInspectionSource()?.name||"");
}
// Preview only: never use floating point linework to authorize a measured import.
function looksLikeMeasuredLPair(data){
  if(data.primitives.length!==2||data.layers.some(layer=>layer.source_off||layer.source_frozen))return false;
  function shape({kind,closed,points:p}){
    if(kind!=="LWPOLYLINE"||!closed||p.length!==6||!p.every(([x,y])=>Number.isSafeInteger(x)&&Number.isSafeInteger(y)))return null;
    const xs=[...new Set(p.map(q=>q[0]))].sort((a,b)=>a-b);
    const ys=[...new Set(p.map(q=>q[1]))].sort((a,b)=>a-b);
    if(xs.length!==3||ys.length!==3)return null;
    const cells=p.map(([x,y])=>3*xs.indexOf(x)+ys.indexOf(y));
    if(new Set(cells).size!==6||!cells.includes(4))return null;
    // The six occupied vertices omit one bounding corner and the two midpoints opposite it.
    const missing=[0,2,6,8].filter(c=>!cells.includes(c));
    if(missing.length!==1||cells.includes(missing[0]<3?7:1)||cells.includes(missing[0]%3?3:5))return null;
    const edges=p.map(([x,y],i)=>{
      const [a,b]=p[(i+1)%6];
      return x===a?1:y===b?2:0;
    });
    if(edges.some((v,i)=>!v||v===edges[(i+1)%6]))return null;
    return {corner:missing[0],xs,ys};
  }
  const [a,b]=data.primitives.map(shape);
  if(!a||!b||a.corner!==b.corner)return false;
  const [outer,inner]=a.xs[0]<b.xs[0]?[a,b]:[b,a];
  const t=inner.xs[0]-outer.xs[0];
  return t>0&&outer.xs[2]-inner.xs[2]===t&&inner.ys[0]-outer.ys[0]===t&&outer.ys[2]-inner.ys[2]===t&&
    inner.xs[1]-outer.xs[1]===(a.corner<3?t:-t)&&inner.ys[1]-outer.ys[1]===(a.corner%3?-t:t);
}
async function showMeasuredLHint(data,file,current){
  if(!looksLikeMeasuredLPair(data))return;
  let digest="";
  try{
    const hash=await crypto.subtle.digest("SHA-256",await file.arrayBuffer());
    digest=Array.from(new Uint8Array(hash),v=>v.toString(16).padStart(2,"0")).join("");
  }catch{/* The inspection still works when browser hashing is unavailable. */}
  if(!current())return;
  $("measured-l-fingerprint").textContent=digest?"File SHA-256: "+digest.match(/.{8}/g).join(" "):"File check unavailable. Inspect again before continuing.";
  $("measured-l-copy").disabled=!digest;
  $("measured-l-copy").onclick=digest?async()=>{
    if(!current())return;
    try{
      await navigator.clipboard.writeText(digest);
      if(current())$("measured-l-copy-status").textContent="Fingerprint copied. No file was sent.";
    }catch{
      if(current())$("measured-l-copy-status").textContent="Clipboard unavailable. Select and copy the eight fingerprint groups above.";
    }
  }:null;
  $("measured-l-instructions").hidden=!digest;
  $("measured-l-hint").hidden=false;
}
function renderDxfInspection(data){
  const svg=$("inspect-dxf-preview"),layers=$("inspect-dxf-layers");
  const finite=n=>typeof n==="number"&&Number.isFinite(n)&&Math.abs(n)<=2e6;
  const box=a=>Array.isArray(a)&&a.length===4&&a.every(finite)&&a[0]<=a[2]&&a[1]<=a[3];
  const point=p=>Array.isArray(p)&&p.length===2&&p.every(finite);
  if(data.kind!=="dxf_linework_evidence"||data.committed!==false||
     !["R2010","R2013","R2018"].includes(data.version)||!["mm","cm","m","in","ft"].includes(data.original_units)||
     !box(data.bounds_mm)||!Array.isArray(data.layers)||!data.layers.length||data.layers.length>96||
     !Array.isArray(data.primitives)||data.primitives.length!==data.entity_count||
     !data.entity_count||data.entity_count>250)
    throw Error("The drawing inspection result could not be verified.");
  const [x,y,X,Y]=data.bounds_mm,width=X-x,height=Y-y;
  const pad=Math.max(width,height,1)*.075;
  const result=new Map(),ns="http://www.w3.org/2000/svg";
  const palette=["#245e90","#126858","#985817","#943570","#6246a0","#45566a"];
  const number=n=>new Intl.NumberFormat(undefined,{maximumFractionDigits:3}).format(n);
  const size=b=>`${number(b[2]-b[0])} × ${number(b[3]-b[1])} mm`;
  for(const [i,layer] of data.layers.entries()){
    if(!/^[A-Za-z0-9_.$ -]{1,64}$/.test(layer.name)||result.has(layer.name)||!box(layer.bounds_mm)||
       !layer.counts||typeof layer.source_off!=="boolean"||typeof layer.source_frozen!=="boolean")
      throw Error("The drawing layer list could not be verified.");
    const entries=Object.entries(layer.counts);
    if(!entries.length||entries.some(([k,n])=>!["LINE","LWPOLYLINE","CIRCLE","ARC"].includes(k)||!Number.isInteger(n)||n<1))
      throw Error("The drawing layer counts could not be verified.");
    const count=entries.reduce((s,[k,n])=>s+n,0);
    const group=document.createElementNS(ns,"g");
    group.setAttribute("fill","none");group.setAttribute("stroke",palette[i%palette.length]);
    const li=document.createElement("li"),label=document.createElement("label"),input=document.createElement("input"),text=document.createElement("span");
    input.type="checkbox";input.checked=true;
    input.addEventListener("change",()=>group.style.display=input.checked?"":"none");
    const flagged=layer.source_off||layer.source_frozen?" · off/frozen in source":"";
    text.textContent=`${layer.name} · ${count} ${count===1?"entity":"entities"} · ${size(layer.bounds_mm)}${flagged}`;
    label.append(input,text);li.append(label);
    result.set(layer.name,{group,li,count,actual:0});
  }
  for(const [i,p] of data.primitives.entries()){
    const r=result.get(p.layer);
    if(!r)throw Error("Drawing entity is missing its listed layer.");
    r.actual++;
    const curve=p.kind==="ARC"||p.kind==="CIRCLE";
    let node;
    if(curve&&point(p.center_mm)&&finite(p.radius_mm)&&p.radius_mm>0){
      const [a,b]=p.center_mm,v=p.radius_mm;
      if(p.kind==="CIRCLE"){
        node=document.createElementNS(ns,"circle");
        node.setAttribute("cx",a);node.setAttribute("cy",-b);node.setAttribute("r",v);
      }else if(finite(p.start_deg)&&p.start_deg>=0&&p.start_deg<360&&finite(p.sweep_deg)&&p.sweep_deg>0&&p.sweep_deg<360){
        const t=p.start_deg*Math.PI/180,u=(p.start_deg+p.sweep_deg)*Math.PI/180;
        node=document.createElementNS(ns,"path");
        node.setAttribute("d",`M ${a+v*Math.cos(t)} ${-b-v*Math.sin(t)} A ${v} ${v} 0 ${p.sweep_deg>180?1:0} 0 ${a+v*Math.cos(u)} ${-b-v*Math.sin(u)}`);
      }
    }else if(["LINE","LWPOLYLINE"].includes(p.kind)&&Array.isArray(p.points)&&p.points.length>=2&&
             p.points.length<=512&&p.points.every(point)&&typeof p.closed==="boolean"){
      node=document.createElementNS(ns,"path");
      node.setAttribute("d","M "+p.points.map(([a,b])=>`${a} ${-b}`).join(" L ")+(p.closed?" Z":""));
    }
    if(!node)throw Error("Drawing entity could not be displayed safely.");
    node.setAttribute("vector-effect","non-scaling-stroke");
    node.setAttribute("stroke-width","2");
    node.dataset.dxfEntity=String(i+1);
    r.group.append(node);
  }
  if([...result.values()].some(r=>r.actual!==r.count))throw Error("Drawing layer entity counts do not match.");
  svg.setAttribute("viewBox",[x-pad,-Y-pad,width+2*pad,height+2*pad].join(" "));
  svg.replaceChildren(...[...result.values()].map(r=>r.group));
  layers.replaceChildren(...[...result.values()].map(r=>r.li));
  loadDxfShellOptions(data,box,size);
  svg.removeAttribute("hidden");
  $("inspect-dxf-size").textContent=`Overall linework: ${size(data.bounds_mm)}`;
  $("inspect-dxf-size").hidden=false;
  $("inspect-dxf-detail").hidden=false;
  $("inspect-dxf-status").textContent=`${data.version} · source units ${data.original_units} · ${data.entity_count} ${data.entity_count===1?"entity":"entities"}`;
}
$("inspect-dxf-button").addEventListener("click",async()=>{
  const file=dxfInspectionSource();
  if(busy||!/\.dxf$/i.test(file?.name||""))return;
  clearDxfInspection();
  const serial=inspectionSerial;
  const current=()=>serial===inspectionSerial&&dxfInspectionSource()===file&&!sourceSection.hidden&&!$("upload-form").hidden;
  $("inspect-dxf-panel").hidden=false;
  $("inspect-dxf-status").textContent="Reading drawing linework…";
  setBusy(true);
  try{
    const data=await request("/api/dxf-inspection",{method:"POST",headers:{"Content-Type":"application/dxf"},body:file});
    if(current()){
      renderDxfInspection(data);
      await showMeasuredLHint(data,file,current);
    }
  }catch(error){
    if(current()){
      $("inspect-dxf-status").textContent=error.message;
      $("inspect-dxf-status").dataset.error="true";
    }
  }finally{setBusy(false);}
});
$("pdf-file").addEventListener("change",resetResolution);
$("protect-import").addEventListener("change",()=>{
  $("protect-import-note").hidden=!$("protect-import").checked;
});
action("upload-form","Reading drawings and building solids…",body=>{
  if($("protect-import").checked)body.set("lock_exterior","true");
  const file=body.get("pdf");
  const ext=file?.name?.match(/\.(dxf|ifc)$/i)?.[1].toLowerCase();
  sourceTitle=file?.name?.replace(/\.(?:pdf|dxf|ifc)$/i,"").replaceAll("_"," ")||"Drawing project";
  if(ext){body.delete("pdf");body.delete("door_width_source");body.set(ext,file);}
  return request("/api/projects",{method:"POST",body});
});
const briefInput=$("brief-input"), briefStatus=$("brief-status"), briefDims=$("brief-dimensions"), briefClarification=$("brief-clarification");
const intakeButton=$("brief-check-details"), intakeResult=$("brief-intake-result");
const intakeFacts=$("brief-intake-facts"), intakeQuestion=$("brief-intake-question"), intakeStatus=$("brief-intake-status");
const intakeSources=$("brief-intake-sources"), intakeQuotes=$("brief-intake-quotes");
let intakeSerial=0,intakeRunning=false;
function syncBriefIntake(){
  intakeButton.disabled=busy||intakeRunning;
}
function sayBriefIntake(text){
  intakeStatus.textContent=text;intakeStatus.hidden=!text;
}
function resetBriefIntake(){
  intakeSerial++;intakeRunning=false;intakeResult.hidden=true;intakeFacts.replaceChildren();
  intakeQuestion.textContent="";intakeQuestion.hidden=true;intakeSources.open=false;intakeSources.hidden=true;
  intakeQuotes.replaceChildren();sayBriefIntake("");syncBriefIntake();
}
function briefFactText(row){
  const v=row.value;
  if(row.kind==="plot"||row.kind==="footprint"){
    return (row.kind==="plot"?"Plot size: ":"House footprint: ")+v.dimensions.map(d=>d.number+" "+d.unit).join(" × ");
  }
  if(row.kind==="occupancy"){
    return "Occupancy: "+(v.minimum_people===v.maximum_people?v.minimum_people:v.minimum_people+"–"+v.maximum_people)+" people";
  }
  if(row.kind==="location")return "Location: "+(v.relation==="near"?"near ":"")+v.name;
  if(row.kind==="style")return "Style: "+v;
  if(row.kind==="courtyard")return "Layout intent: "+v;
  return {preserve_exterior:"Keep the exterior unchanged",exterior_may_change:"Exterior may change",
    interiors_may_change:"Interiors may change",preserve_interiors:"Keep the interiors unchanged"}[row.kind]||null;
}
function showBriefIntake(review,raw){
  if(review.kind!=="literal_courtyard_brief_review"||review.committed!==false||!Array.isArray(review.facts)||
    review.facts.length>9||!(review.next_question===null||typeof review.next_question==="string"))
    throw Error("Could not verify the brief check.");
  const items=[],quotes=[];
  for(const fact of review.facts){
    const label=briefFactText(fact), from=fact.provenance;
    if(!label||!Number.isInteger(from?.start)||!Number.isInteger(from?.end)||from.start<0||from.end<=from.start||
       Array.from(raw).slice(from.start,from.end).join("")!==from.text)throw Error("A brief detail did not match your text.");
    const li=document.createElement("li"), quote=document.createElement("li");
    li.textContent=(fact.value?.approximate?"Approximate · ":"")+label;
    quote.textContent="“"+from.text+"”";items.push(li);quotes.push(quote);
  }
  if(!items.length){
    const li=document.createElement("li");li.textContent="No supported details could be confirmed from this wording.";items.push(li);
  }
  intakeFacts.replaceChildren(...items);intakeQuestion.textContent=review.next_question||"";
  intakeQuestion.hidden=!review.next_question;
  intakeQuotes.replaceChildren(...quotes);intakeSources.hidden=!quotes.length;intakeResult.hidden=false;
}
$("brief-intake-dismiss").addEventListener("click",()=>{
  resetBriefIntake();intakeButton.focus({preventScroll:true});
});
intakeButton.addEventListener("click",async()=>{
  if(busy||intakeRunning||!briefInput.reportValidity())return;
  if(!briefInput.value.trim()){sayBriefIntake("Enter a brief first.");return;}
  resetBriefIntake();
  const raw=briefInput.value, serial=intakeSerial;
  const current=()=>serial===intakeSerial&&briefInput.value===raw&&!$("brief-tools").hidden;
  intakeRunning=true;syncBriefIntake();sayBriefIntake("Checking stated details…");
  try{
    const result=await send("/api/brief/intake",{brief:raw});
    if(!current())return;
    showBriefIntake(result,raw);sayBriefIntake("Details checked. No model was previewed or created.");
  }catch(error){if(current())sayBriefIntake(error.message);}
  finally{if(serial===intakeSerial){intakeRunning=false;syncBriefIntake();}}
});
const shortReviewPanel=$("short-brief-review"), shortReviewSummary=$("short-brief-summary"), shortReviewFields=$("short-brief-fields");
let briefRequest=0, briefOverrides={}, shortReviewDirty=false;
const shortFields={
  length:"Footprint east–west",depth:"Footprint north–south",court_length:"Court east–west",court_depth:"Court north–south",walk:"Clear walk width",
  entry_side:"Entrance side",room_north:"North room",room_east:"East room",room_south:"South room",room_west:"West room",
  wall:"Wall thickness",wall_height:"Wall height",slab:"Slab thickness",canopy_depth:"Canopy thickness",
  canopy_underside:"Canopy underside height",door_width:"Door width",door_height:"Door height"
};
const shortGroups={"Footprint, court and walk":["length","depth","court_length","court_depth","walk"],
  "Entrance and rooms":["entry_side","room_north","room_east","room_south","room_west"],
  "Walls, floor, canopy and doors":["wall","wall_height","slab","canopy_depth","canopy_underside","door_width","door_height"]};
const shortSource={user_supplied:"From your brief",review_override:"Your review changes",
  concept_preset:"Assumed for this concept",preset_constrained_by_plot:"Assumed for this concept"};
const briefFormat=new Intl.NumberFormat("en",{maximumFractionDigits:7});
const editMmFormat=new Intl.NumberFormat("en",{maximumFractionDigits:7,useGrouping:false});
function showShortSummary(target,data){
  target.replaceChildren();
  if(!Array.isArray(data?.choices))return;
  const groups={"From your brief":["Single storey · four rooms · covered walk"],"Assumed for this concept":[],"Your review changes":[]};
  const pair=(a,b)=>`${briefFormat.format(a/1000)} × ${briefFormat.format(b/1000)} m`;
  const choices=new Map(data.choices.map(row=>[row.field,row]));
  const plot=data.plot_bound_mm;
  const road=Array.isArray(data.constraints)?data.constraints.find(row=>row.field==="road_side"&&row.source==="user_supplied"):null;
  if(["north","east","south","west"].includes(road?.value))groups["From your brief"].push(`Reported road edge: ${road.value} (access not verified)`);
  if(Array.isArray(plot)&&plot.length===2)groups["From your brief"].push(`Plot size: ${pair(...plot)}`);
  for(const [kind,keys] of [["Footprint",["length","depth"]],["Open court",["court_length","court_depth"]],["Entrance",["entry_side"]]]){
    const rows=keys.map(key=>choices.get(key));
    if(rows.some(row=>!shortSource[row?.source]))continue;
    if(rows.length===2&&shortSource[rows[0].source]===shortSource[rows[1].source])
      groups[shortSource[rows[0].source]].push(`${kind}: ${pair(...rows.map(row=>row.value))}`);
    else for(const row of rows)groups[shortSource[row.source]].push(`${keys.length===1?kind:shortFields[row.field]}: ${row.unit==="mm"?briefFormat.format(row.value/1000)+" m":row.value}`);
  }
  for(const [key,row] of choices){
    if(!shortFields[key]||["length","depth","court_length","court_depth","entry_side"].includes(key)||row.source!=="review_override")continue;
    groups["Your review changes"].push(`${shortFields[key]}: ${row.unit==="mm"?briefFormat.format(row.value)+" mm":row.value}`);
  }
  for(const [name,items] of Object.entries(groups)){
    if(!items.length)continue;
    const section=document.createElement("section"), title=document.createElement("h3"), list=document.createElement("ul");
    title.textContent=name;
    for(const item of items){const li=document.createElement("li");li.textContent=item;list.append(li);}
    section.append(title,list);target.append(section);
  }
  if(Array.isArray(plot)){
    const note=document.createElement("p");note.className="subtle";
    const capped=[...choices.values()].some(row=>row.source==="preset_constrained_by_plot");
    note.textContent=capped?"The footprint is capped using a provisional 1 m margin per side. This is not a verified setback; road access and siting still need checking.":
      "The stated plot size is not a surveyed boundary. It does not establish setbacks, road access or siting.";
    target.append(note);
  }
  if(["explicit_edit","restored_revision"].includes(data.current_entry?.source)){
    const note=document.createElement("p");note.textContent=data.current_entry.source==="restored_revision"?
      `Current entrance: ${data.current_entry.side}, restored from revision ${data.current_entry.restored_from}.`:
      `Current entrance: ${data.current_entry.side}, changed after this original review.`;
    target.append(note);
  }
}
function showShortControls(data){
  const choices=new Map(data.choices.map(row=>[row.field,row]));
  shortReviewFields.replaceChildren();
  for(const [name,keys] of Object.entries(shortGroups)){
    const box=document.createElement("fieldset"), legend=document.createElement("legend");legend.textContent=name;box.append(legend);
    for(const key of keys){
      const row=choices.get(key);if(!row?.editable)continue;
      const label=document.createElement("label"), input=document.createElement(key==="entry_side"?"select":"input");
      const title=document.createElement("span"), origin=document.createElement("small");
      title.textContent=shortFields[key]+(row.unit==="mm"?" (mm)":"");
      origin.textContent=shortSource[row.source]||"";
      if(key==="entry_side")for(const side of ["north","east","south","west"])input.append(new Option(side,side));
      else if(row.unit==="mm"){input.type="number";input.min="0.0001";input.max="30000";input.step="any";}
      else{input.type="text";input.maxLength=32;}
      input.name=key;input.value=row.value;input.required=true;
      const event=key==="entry_side"?"change":"input";
      input.addEventListener(event,()=>{
        briefOverrides[key]=row.unit==="mm"?input.valueAsNumber:input.value.trim();
        origin.textContent="Edited; not reviewed";
        invalidateShortReview();
      });
      label.append(title,input,origin);box.append(label);
    }
    shortReviewFields.append(box);
  }
  showShortSummary(shortReviewSummary,data);
  shortReviewSummary.hidden=false;shortReviewPanel.hidden=false;shortReviewDirty=false;
}
function clearBrief(){
  resetBriefIntake();
  briefOverrides={};shortReviewDirty=false;shortReviewPanel.hidden=true;
  shortReviewSummary.replaceChildren();shortReviewFields.replaceChildren();
  $("short-brief-controls").open=false;
  invalidateBrief();
}
function invalidateBrief(){
  briefRequest++;
  reviewedBrief=null;
  const wasReview=Boolean(courtyardReview);courtyardReview=null;
  if(wasReview&&viewerMode==="plan")switchViewer(courtyardGraph()?"plan":"model");
  briefDims.hidden=true;
  briefDims.replaceChildren();
  briefClarification.hidden=true;briefClarification.replaceChildren();
  briefStatus.textContent="No model is created until you confirm the preview.";
  briefStatus.dataset.error="false";
  $("brief-build").disabled=true;
  setBusy(busy);
}
function invalidateShortReview(){
  invalidateBrief();shortReviewDirty=true;shortReviewSummary.hidden=true;
  briefStatus.textContent="Values changed. Preview again before building.";
}
const courtyardExample="Courtyard concept 14 m east-west by 12 m north-south; open court 5 m by 4 m; covered walk 1.6 m clear; walls 180 mm thick and 3 m high; floor slab 180 mm thick; canopy 140 mm thick, underside 2.8 m; rooms north Studio, east Dining, south Entry, west Reading; entrance south; doors 900 mm wide and 2100 mm high.";
const shortCourtyardExample="Design a single-storey courtyard house with four rooms and a covered walk.";
for(const [id,value] of [["courtyard-example",shortCourtyardExample],["courtyard-exact-example",courtyardExample]])
  $(id).addEventListener("click",()=>{clearBrief();briefInput.value=value;briefInput.focus();});
$("short-brief-reset").addEventListener("click",()=>{
  briefOverrides={};invalidateShortReview();shortReviewFields.replaceChildren();
});
briefInput.addEventListener("input",clearBrief);
function showBriefError(error){briefStatus.textContent=error.message;briefStatus.dataset.error="true";}
$("brief-form").addEventListener("submit",async event=>{
  event.preventDefault();if(busy)return;
  if(shortReviewDirty){
    const invalid=[...shortReviewFields.querySelectorAll("input,select")].find(field=>!field.checkValidity());
    if(invalid){$("short-brief-controls").open=true;invalid.reportValidity();return;}
  }
  const brief=briefInput.value;
  const overrides={...briefOverrides}, body={brief,...(Object.keys(overrides).length?{overrides}:{})};
  invalidateBrief();
  const token=briefRequest;
  setBusy(true);
  briefStatus.textContent="Checking dimensions and opening locations…";
  try{
    const preview=await send("/api/brief/preview",body);
    if(token!==briefRequest||briefInput.value!==brief)return;
    if(preview.kind==="courtyard_brief_clarification"){
      const roads=["north","east","south","west"];
      if(!roads.includes(preview.road_side)||typeof preview.question!=="string"||preview.committed!==false)throw Error("Could not confirm the brief question.");
      briefStatus.textContent=preview.question;
      for(const side of roads){
        if(!Array.isArray(preview.choices)||!preview.choices.includes(side))continue;
        const btn=document.createElement("button");btn.type="button";btn.textContent=side[0].toUpperCase()+side.slice(1);
        btn.addEventListener("click",()=>{
          if(busy||token!==briefRequest||briefInput.value!==brief)return;
          briefOverrides={...overrides,entry_side:side};
          $("brief-form").requestSubmit();
        });
        briefClarification.append(btn);
      }
      briefClarification.hidden=false;
      return;
    }
    const m=preview.model;
    const rows=m.schema==="courtyard-ring-v1"?[...(preview.warnings||[])]:[`Exterior: ${m.length} × ${m.depth} mm`,`Wall height: ${m.height} mm · Walls: ${m.thickness} mm thick · Slab: ${m.slab} mm`,
      ...m.openings.map(o=>`${o.id} · ${o.wall} · center ${o.center} mm · ${o.width} × ${o.height} mm · sill ${o.base} mm`),
      ...(Array.isArray(preview.warnings)?preview.warnings:[])];
    briefDims.replaceChildren(...rows.map(row=>{const li=document.createElement("li");li.textContent=row;return li;}));
    briefDims.hidden=preview.mode==="short";
    briefStatus.textContent=m.schema==="courtyard-ring-v1"?"Review the courtyard plan below. Nothing has been saved.":"Preview only. Check these dimensions before you create the model.";
    if(m.schema==="courtyard-ring-v1"){
      if(typeof preview.review_token!=="string")throw Error("This courtyard needs a fresh review.");
      if(preview.mode==="short"){
        if(!Array.isArray(preview.choices))throw Error("Could not verify the concept assumptions.");
        showShortControls(preview);
      }
      courtyardReview={model:m,token:preview.review_token,overrides:body.overrides};
      switchViewer("plan");
    }
    reviewedBrief=brief;
  }catch(error){if(token===briefRequest&&briefInput.value===brief)showBriefError(error);}
  finally{setBusy(false);}
});
$("brief-build").addEventListener("click",async()=>{
  if(busy||reviewedBrief===null||briefInput.value!==reviewedBrief)return;
  const brief=reviewedBrief;
  setBusy(true);briefStatus.textContent="Building the reviewed model…";
  try{
    const next=await send("/api/projects/from-brief",{brief,...(courtyardReview?{review_token:courtyardReview.token,
      ...(courtyardReview.overrides?{overrides:courtyardReview.overrides}:{})}:{})});
    sourceTitle=courtyardReview?"Courtyard concept":"Written brief";
    await load(next);
    clearBrief();
    briefStatus.textContent="Model built from the reviewed dimensions.";
  }catch(error){invalidateBrief();showBriefError(error);}
  finally{setBusy(false);}
});
const snapshotFile=$("snapshot-file"), snapshotPanel=$("snapshot-review");
function authoringProvenance(p){
  return ["ARCHI COURTYARD AUTHORING V1","ARCHI COURTYARD AUTHORING V2"].includes(p?.profile)&&typeof p.source_unit==="string"&&Number.isFinite(p.mm_per_source_unit)&&p.mm_per_source_unit>0&&
    Array.isArray(p.source_origin_mm)&&p.source_origin_mm.length===2&&p.source_origin_mm.every(Number.isFinite)&&Number.isInteger(p.measured_entities)&&p.measured_entities>0;
}
function measuredCourtPosition(model){
  const center=model?.input?.court_center_mm, r=model?.court?.rect_mm, d=model?.input?.dimensions_mm;
  if(!Array.isArray(center)||center.length!==2||!center.every(Number.isFinite)||!Array.isArray(r)||r.length!==4||!d)return null;
  if(center.some((n,i)=>Math.abs(n-(r[i]+r[i+2])/2)>1e-6))return null;
  return {center,offset:[center[0]-d.length/2,center[1]-d.depth/2]};
}
function measuredPositionLabel(position,fmt){
  const [x,y]=position.center, [dx,dy]=position.offset;
  const shift=[dx&&`${fmt(Math.abs(dx))} mm ${dx>0?"east":"west"}`,dy&&`${fmt(Math.abs(dy))} mm ${dy>0?"north":"south"}`].filter(Boolean).join(" and ");
  return `Court centre: ${fmt(x)} mm east, ${fmt(y)} mm north of the footprint’s southwest corner`+
    (shift?` (${shift} of the footprint centre).`:".");
}
async function localFileBase64(file){
  const data=new Uint8Array(await file.arrayBuffer()), chunks=[];
  for(let i=0;i<data.length;i+=0x4000)chunks.push(String.fromCharCode(...data.subarray(i,i+0x4000)));
  return btoa(chunks.join(""));
}
function authoringReviewRows(model,provenance){
  const d=model.input.dimensions_mm, fmt=value=>briefFormat.format(value), pair=(a,b)=>`${fmt(a)} × ${fmt(b)} mm`;
  const position=measuredCourtPosition(model);
  return [
    `Tagged profile: ${provenance.profile.endsWith("V2")?"V2 · offset court":"V1 · centred court"}.`,
    `DXF units: ${provenance.source_unit} (1 unit = ${fmt(provenance.mm_per_source_unit)} mm). Source origin: ${provenance.source_origin_mm.map(fmt).join(", ")} mm.`,
    `Measured in plan: footprint ${pair(d.length,d.depth)}, open court ${pair(d.court_length,d.court_depth)}, clear walk ${fmt(d.walk)} mm, wall thickness ${fmt(d.wall)} mm and opening width ${fmt(d.door_width)} mm.`,
    ...(position?[measuredPositionLabel(position,fmt)]:[]),
    `Explicit DXF tags: finished floor 0 mm, wall height ${fmt(d.wall_height)} mm, slab thickness ${fmt(d.slab)} mm, canopy underside ${fmt(d.canopy_underside)} mm, canopy thickness ${fmt(d.canopy_depth)} mm and door height ${fmt(d.door_height)} mm.`,
    `Tagged rooms: ${model.rooms.map(room=>position?`${room.name} (${fmt(room.area_mm2/1000000)} m²)`:room.name).join(", ")}. Exterior starts locked.`,
    ...(model.windows||[]).map(w=>`${w.id}: measured ${fmt(w.width_mm)} mm opening in the ${w.host.replace("outside_","")} wall; tagged ${fmt(w.sill_mm)} mm sill and ${fmt(w.height_mm)} mm height.`)
  ];
}
function snapshotSay(message,error=false){
  const node=$("snapshot-status");node.textContent=message;node.dataset.error=String(error);
}
function clearSnapshotReview(redraw=true){
  snapshotEpoch++;
  const wasActive=Boolean(snapshotReview);
  snapshotReview=null;
  snapshotPanel.hidden=true;
  $("snapshot-review-details").replaceChildren();
  snapshotSay("");
  if(redraw&&wasActive&&viewerMode==="plan")switchViewer(courtyardGraph()||courtyardReview?"plan":"model");
  setBusy(busy);
}
snapshotFile.addEventListener("change",()=>{
  clearSnapshotReview();
  if(snapshotFile.files.length)snapshotSay("Ready to preview the selected file.");
});
$("snapshot-cancel").addEventListener("click",()=>{
  clearSnapshotReview();snapshotSay("Canceled. No project was created.");snapshotFile.focus();
});
$("snapshot-form").addEventListener("submit",async event=>{
  event.preventDefault();
  if(busy||!snapshotFile.files.length)return;
  clearSnapshotReview();
  const file=snapshotFile.files[0], epoch=snapshotEpoch, authoring=separateSourceMode==="authoring";
  if(file.size>(authoring?256:48)*1024){snapshotSay(authoring?"Choose a tagged DXF of 256 KiB or less.":"Choose an Archi courtyard file of 48 KiB or less.",true);return;}
  setBusy(true);snapshotSay(authoring?"Checking the tagged plan…":"Checking the local copy…");
  try{
    const body=authoring?{dxf_base64:await localFileBase64(file)}:{snapshot:await file.text()};
    if(epoch!==snapshotEpoch||snapshotFile.files[0]!==file||$("snapshot-tools").hidden)return;
    const preview=await send(authoring?"/api/courtyard-dxf/preview":"/api/snapshot/preview",body);
    if(epoch!==snapshotEpoch||snapshotFile.files[0]!==file||$("snapshot-tools").hidden)return;
    if(preview.kind!==(authoring?"courtyard_authoring_review":"courtyard_snapshot_review")||!courtyardGraph(preview)||preview.committed!==false||
      !(/^[0-9a-f]{32}\.[0-9a-f]{64}$/.test(preview.review_token))||
      (authoring?(!authoringProvenance(preview.provenance)||preview.policy?.exterior_locked!==true||
        preview.provenance.profile.endsWith("V2")!==Boolean(measuredCourtPosition(preview.model))):preview.provenance?.basis!=="transferred_unverified"))
      throw Error("Could not verify the selected file preview.");
    const graph=preview.model, bounds=preview.provenance.declared_plot_bound_mm;
    const selectedApproach=preview.design_context?.approach_side;
    const count=Array.isArray(preview.policy?.layer_locks)?preview.policy.layer_locks.length:0;
    const dims=modelDimensions(graph);
    const rows=authoring?[...authoringReviewRows(graph,preview.provenance),...(preview.warnings||[])]:[
      `Courtyard geometry: ${briefFormat.format(dims.length)} × ${briefFormat.format(dims.depth)} mm, ${graph.rooms.length} named rooms.`,
      `Protection carried over: exterior ${preview.policy?.exterior_locked?"locked":"not locked"}; ${count} layer or group lock${count===1?"":"s"}.`,
      selectedApproach?`Transferred site approach: ${selectedApproach} (unverified here).`:"No site approach was specified.",
      ...(Array.isArray(bounds)&&bounds.length===2?[`Declared plot size: ${bounds.map(n=>briefFormat.format(n/1000)).join(" × ")} m (unverified here).`]:[]),
      ...(Array.isArray(preview.warnings)?preview.warnings.filter(w=>typeof w==="string"&&w):[])
    ];
    for(const text of new Set(rows)){
      const li=document.createElement("li");li.textContent=text;$("snapshot-review-details").append(li);
    }
    clearChatProposal();
    clearCourtyardRestore();
    snapshotReview={model:graph,body,token:preview.review_token,file,authoring};
    snapshotPanel.hidden=false;
    snapshotSay("Preview only. Review before creating a separate project.");
    switchViewer("plan");
  }catch(error){if(epoch===snapshotEpoch)snapshotSay(error.message,true);}
  finally{setBusy(false);}
});
$("snapshot-build").addEventListener("click",async()=>{
  if(busy||!snapshotReview||snapshotReview.file!==snapshotFile.files[0])return;
  const {body,token,authoring}=snapshotReview;
  const sourceId=project?.id;
  setBusy(true);snapshotSay("Creating a separate project…");
  try{
    const next=await send(authoring?"/api/projects/from-courtyard-dxf":"/api/projects/from-snapshot",{...body,review_token:token});
    if(!courtyardGraph(next)||next.revision!==1||next.id===sourceId||next.id!==token.split(".")[0]||
      (authoring?(!authoringProvenance(next.authoring_provenance)||next.policy?.exterior_locked!==true||
        next.authoring_provenance.profile.endsWith("V2")!==Boolean(measuredCourtPosition(next.model))):next.snapshot_provenance?.basis!=="transferred_unverified"))
      throw Error("Could not verify the new project. Check Projects.");
    sourceTitle=authoring?"Measured courtyard DXF":"Imported courtyard snapshot";
    await load(next);
    setGalleryOpen(false);
    snapshotFile.value="";
    status(authoring?"Created a new editable courtyard at revision 1 with the exterior locked.":"Created a separate editable courtyard at revision 1. The source project was not changed.");
  }catch(error){clearSnapshotReview();snapshotSay(error.message,true);}
  finally{setBusy(false);}
});
const referenceFile=$("underlay-file");
const referenceInputs=[$("underlay-rotation"),$("underlay-x"),$("underlay-y")];
function underlayFeature(){return Boolean(courtyardGraph()&&project.project_features?.courtyard_underlay);}
function underlayTransform(){
  const [rotation,x,y]=referenceInputs;
  if(![x,y].every(node=>node.validity.valid&&Number.isFinite(node.valueAsNumber)))return null;
  const rotation_deg=Number(rotation.value);
  return [0,90,180,270].includes(rotation_deg)?{rotation_deg,translation_mm:[x.valueAsNumber,y.valueAsNumber]}:null;
}
function referenceSay(message,error=false){
  const node=$("underlay-status");
  node.textContent=message;node.dataset.error=String(error);
}
function syncUnderlayControls(){
  const show=underlayFeature()&&!snapshotReview, historical=isHistorical(project);
  const attached=Boolean(project?.underlay), enabled=show&&!busy&&!historical&&!attached;
  const ready=Boolean(underlayReview&&underlayReview.id===project?.id&&underlayReview.revision===project?.revision);
  $("underlay-tools").hidden=!show;
  $("underlay-form").hidden=historical||attached;
  $("underlay-description").textContent=attached?
    "This revision has a saved Plan reference. Use the Plan toggle to show it or hide it. The reference does not travel in CAD exports or Archi copies.":
    historical?"This earlier revision has no attached Plan reference. Return to latest to add one.":
      "Attach one marked outline to compare in Plan. It does not become walls, change locks, or travel in CAD exports or Archi copies.";
  for(const node of [referenceFile,...referenceInputs])node.disabled=!enabled;
  $("underlay-preview").disabled=!enabled||!referenceFile.files.length||!underlayTransform();
  $("underlay-review").hidden=!ready||historical;
  $("underlay-save").disabled=!enabled||!ready;
  $("underlay-cancel").disabled=!enabled||!ready;
}
function clearUnderlayReview(redraw=true){
  const had=Boolean(underlayReview);
  underlayReview=null;underlayEpoch++;
  $("underlay-review-details").replaceChildren();
  referenceSay("");syncUnderlayControls();
  if(redraw&&had&&viewerMode==="plan")switchViewer("plan",false);
}
function coordinateList(numbers){
  return numbers.map(n=>briefFormat.format(n)).join(", ");
}
function validateUnderlay(record){
  const points=record?.points_mm,bounds=record?.bounds_mm,tr=record?.transform;
  return record?.profile==="courtyard-control-outline-v1"&&Array.isArray(points)&&points.length>=4&&points.length<=32&&
    points.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite))&&
    Array.isArray(bounds)&&bounds.length===4&&bounds.every(Number.isFinite)&&
    [0,90,180,270].includes(tr?.rotation_deg)&&Array.isArray(tr.translation_mm)&&tr.translation_mm.length===2&&tr.translation_mm.every(Number.isFinite)&&
    Number.isFinite(record.mm_per_source_unit)&&record.mm_per_source_unit>0&&typeof record.source_unit==="string";
}
referenceFile.addEventListener("change",()=>{
  clearUnderlayReview();if(referenceFile.files.length)referenceSay("Ready to preview the selected local DXF.");
});
for(const node of referenceInputs)node.addEventListener("input",()=>{
  clearUnderlayReview();if(referenceFile.files.length)referenceSay("Placement changed. Preview again before saving.");
});
$("underlay-cancel").addEventListener("click",()=>{
  clearUnderlayReview();referenceSay("Canceled. No reference change was saved.");
});
$("underlay-form").addEventListener("submit",async event=>{
  event.preventDefault();
  if(busy||$("underlay-preview").disabled||!underlayFeature())return;
  clearUnderlayReview();clearChatProposal();
  const file=referenceFile.files[0], transform=underlayTransform(), epoch=underlayEpoch, id=project.id, revision=project.revision;
  if(file.size>256*1024){referenceSay("Choose a DXF of 256 KiB or less.",true);return;}
  setBusy(true);referenceSay("Checking the marked local outline…");
  try{
    const dxf_base64=await localFileBase64(file);
    if(epoch!==underlayEpoch||referenceFile.files[0]!==file||project?.id!==id||project.revision!==revision)return;
    const body={revision,dxf_base64,transform};
    const review=await send(route("/underlay/propose"),body);
    if(epoch!==underlayEpoch||project?.id!==id||project.revision!==revision)return;
    const record=review.underlay;
    if(review.kind!=="courtyard_control_outline"||review.id!==id||review.revision!==revision||review.committed!==false||
      typeof review.proposal_token!=="string"||!validateUnderlay(record)||
      record.transform.rotation_deg!==transform.rotation_deg||!record.transform.translation_mm.every((v,i)=>v===transform.translation_mm[i]))
      throw Error("Could not verify the reference or its placement.");
    const [x1,y1,x2,y2]=record.bounds_mm;
    const facts=[`DXF source: ${record.source_unit} · 1 source unit = ${briefFormat.format(record.mm_per_source_unit)} mm.`,
      `Rotation ${transform.rotation_deg}° counterclockwise · offset ${coordinateList(transform.translation_mm)} mm (east, north).`,
      `Reference extents: ${briefFormat.format(x2-x1)} × ${briefFormat.format(y2-y1)} mm · southwest at (${coordinateList([x1,y1])}) mm.`,
      ...(Array.isArray(review.warnings)?review.warnings.filter(w=>typeof w==="string"&&w):[])];
    for(const fact of new Set(facts)){const li=document.createElement("li");li.textContent=fact;$("underlay-review-details").append(li);}
    underlayReview={id,revision,body,record,token:review.proposal_token};
    referenceSay("Preview only. The model and its locks are unchanged.");
    switchViewer("plan");
  }catch(error){if(epoch===underlayEpoch)referenceSay(error.message,true);}
  finally{setBusy(false);}
});
$("underlay-save").addEventListener("click",async()=>{
  if(busy||$("underlay-save").disabled||!underlayReview)return;
  const {id,revision,body,token,record}=underlayReview;
  setBusy(true);referenceSay("Saving Plan reference…");
  try{
    const next=await send(route("/underlay/apply"),{...body,proposal_token:token});
    if(next.id!==id||next.revision!==revision+1||next.underlay?.source_sha256!==record.source_sha256)
      throw Error("Could not verify the saved reference. Reopen the project.");
    await load(next);
    status("Saved Plan reference in a new revision. Model geometry and locks are unchanged.");
  }catch(error){clearUnderlayReview();referenceSay(error.message,true);}
  finally{setBusy(false);}
});
function showGeometryProposal(show){
  const preview=reviewedChat?.preview;
  const meshList=proposalMeshes(preview),hasPreview=meshList.size>0;
  showProposedGeometry=Boolean(show&&hasPreview);
  $("proposal-badge").hidden=viewerMode==="plan"?!(courtyardReview||snapshotReview||underlayReview||(showProposedGeometry&&courtyardPlanReview())):!showProposedGeometry||viewerMode!=="model";
  $("proposal-guide").hidden=!showProposedGeometry;
  $("orbit-guide").hidden=showProposedGeometry;
  $("preview-toggle").hidden=!hasPreview;
  $("preview-toggle").textContent=showProposedGeometry?"Show saved model":"Show proposed model";
  $("preview-toggle").setAttribute("aria-pressed",String(showProposedGeometry));
  $("view-section").disabled=!project||project.lineage_read_only||savedSixRoom()||hasPreview;
  $("view-measure").disabled=!project||project.lineage_read_only||savedSixRoom()||hasPreview;
  canvas.dataset.previewLayer=showProposedGeometry?preview.layer_id:"";
  canvas.dataset.previewLayers=showProposedGeometry?[...meshList.keys()].join(","):"";
  $("no-layers").hidden=!ctx||!project||shownLayers().length!==0||showProposedGeometry;
  if(viewerMode==="plan")paintCourtyardPlan();else draw();
}
function clearEntryClarification(){
  interiorPositionOptions=null;
  $("interior-position-options").hidden=true;
  $("interior-position-cards").replaceChildren();
  chatProposalSerial++;
  clearChatCompareAnswer();
  entryClarification=null;
  courtOptions=null;
  $("entry-clarification").hidden=true;
  $("entry-clarification-options").replaceChildren();
  $("court-alternatives").hidden=true;
  $("court-alternative-options").replaceChildren();
  roomLinkChoice=null;
  $("room-link-choice").hidden=true;
  $("room-link-choice-form").reset();
  $("room-link-choice-status").textContent="";
  $("room-link-choice-status").dataset.error="false";
}
function showRoomLinkChoice(result,requestId){
  const {id,revision,rooms,host,required,command_prefix}=result, model=courtyardGraph();
  const order=["north","east","south","west"];
  const finitePair=row=>Array.isArray(row)&&row.length===2&&row.every(Number.isFinite)&&row[0]<row[1];
  const limits=row=>row&&[row.min,row.max].every(Number.isFinite)&&row.min>0&&row.min<=row.max;
  const wall=model?.walls.find(w=>w.id===host?.id);
  if(!model||model.room_link||!project.project_features?.courtyard_room_link||result.committed!==false||
    id!==project.id||revision!==project.revision||!Array.isArray(rooms)||rooms.length!==2||
    !rooms.every(r=>order.includes(r.side)&&r.id===`room_${r.side}`&&model.rooms.some(local=>local.id===r.id&&local.name===r.name))||
    rooms[0].id===rooms[1].id||!wall||!host.id.startsWith("room_divider_")||host.axis!=="x"||
    !finitePair(host.span_mm)||host.span_mm[0]!==wall.rect_mm[0]||host.span_mm[1]!==wall.rect_mm[2]||
    !finitePair(host.clear_edges_mm)||host.clear_edges_mm[0]<host.span_mm[0]||host.clear_edges_mm[1]>host.span_mm[1]||
    !limits(host.width_mm)||!limits(host.height_mm)||
    JSON.stringify(required)!==JSON.stringify(["station_mm","width_mm","height_mm"])||
    ![rooms,[...rooms].reverse()].some(pair=>command_prefix===`Add a passage between the ${pair[0].side} and ${pair[1].side} rooms`))
    throw Error("The room-passage details could not be matched to this saved revision.");
  const fmt=n=>briefFormat.format(n);
  const span=host.span_mm.map(fmt).join("–"), clear=host.clear_edges_mm.map(fmt).join("–");
  $("room-link-choice-title").textContent=`Passage between ${rooms.map(r=>r.name).join(" and ")}`;
  $("room-link-choice-bounds").textContent=`Shared divider: ${span} mm east of the southwest corner. Between the reserved jambs: ${clear} mm. Nominal width ${fmt(host.width_mm.min)}–${fmt(host.width_mm.max)} mm, height ${fmt(host.height_mm.min)}–${fmt(host.height_mm.max)} mm. Not every combination fits; Preview checks the opening and both approaches.`;
  roomLinkChoice={id,revision,requestId,command_prefix};
  $("room-link-choice").hidden=false;
}
$("room-link-choice-cancel").addEventListener("click",()=>{
  clearEntryClarification();$("instruction").focus({preventScroll:true});
});
$("room-link-choice-form").addEventListener("submit",event=>{
  event.preventDefault();
  if(busy||!roomLinkChoice||snapshotReview||isHistorical(project)||roomLinkChoice.id!==project?.id||roomLinkChoice.revision!==project.revision)return;
  const dimensions=["station","width","height"].map(key=>$("room-link-choice-"+key).value);
  if(dimensions.some(value=>!/^\d{1,5}(?:\.\d{1,4})?$/.test(value)||!(Number(value)>0))){
    const message=$("room-link-choice-status");
    message.textContent="Enter three positive millimetre values, with up to four decimal places.";
    message.dataset.error="true";return;
  }
  const [station,width,height]=dimensions;
  $("instruction").value=`${roomLinkChoice.command_prefix}, station ${station} mm, width ${width} mm, height ${height} mm`;
  $("plan-form").requestSubmit();
});
function showCourtOptions(result,requestId){
  const {id,revision,options}=result, model=courtyardGraph();
  if(!model||!project.project_features?.courtyard_court_alternatives||result.committed!==false||
    id!==project.id||revision!==project.revision||!Array.isArray(options)||options.length!==2||
    !options.every((option,i)=>option?.id===`option_${i+1}`&&Number.isFinite(option.width_mm)&&option.width_mm>0&&
      ["available","unavailable"].includes(option.status)))
    throw Error("The proposed widths could not be matched to this saved revision.");
  const make=(tag,value)=>{const n=document.createElement(tag);n.textContent=value||"";return n;};
  const format=new Intl.NumberFormat("en",{maximumFractionDigits:8});
  const mm=n=>format.format(n)+" mm", area=n=>format.format(n/1000000)+" m²";
  const rows=[];
  for(const option of options){
    const row=make("article"), width=mm(option.width_mm);
    row.dataset.courtOption=option.id;
    row.append(make("h4",width+(option.status==="unavailable"?" · Unavailable":" · Available to preview")));
    if(option.status==="unavailable"){
      if(typeof option.reason!=="string"||!option.reason)throw Error("No failure reason was provided for this width.");
      row.append(make("p",option.reason));
    }else{
      const {metrics,instruction}=option;
      const match=typeof instruction==="string"&&/^Resize the open court to (\d+(?:\.\d+)?)\s*(mm|cm|m|in|ft) east-west wide\.?$/i.exec(instruction);
      const factors={mm:1,cm:10,m:1000,in:25.4,ft:304.8};
      if(!match||Math.abs(Number(match[1])*factors[match[2].toLowerCase()]-option.width_mm)>1e-6||
        !Number.isFinite(metrics?.court_area_mm2)||!Number.isFinite(metrics?.court_delta_mm2)||!Array.isArray(metrics?.room_changes)||
        metrics.room_changes.some(change=>!model.rooms.some(r=>r.id===change.room)||
          !Number.isFinite(change.from_area_mm2)||!Number.isFinite(change.to_area_mm2)))
        throw Error("An available width was missing its verified dimensions or areas.");
      const change=metrics.court_delta_mm2;
      row.append(make("p",`Open court: ${area(metrics.court_area_mm2)} (${change>0?"+":change<0?"−":""}${area(Math.abs(change))} vs saved).`));
      const list=make("ul");
      for(const change of metrics.room_changes){
        const room=model.rooms.find(r=>r.id===change.room);
        list.append(make("li",`${room.name}: ${area(change.from_area_mm2)} → ${area(change.to_area_mm2)}`));
      }
      if(list.children.length)row.append(list);
      const action=make("button",`Preview ${width} width`);action.type="button";action.disabled=busy;
      action.addEventListener("click",()=>{
        if(busy||snapshotReview||isHistorical(project)||courtOptions?.id!==project?.id||
          courtOptions.revision!==project.revision||courtOptions.requestId!==requestId)return;
        $("instruction").value=instruction;$("plan-form").requestSubmit();
      });
      row.append(action);
    }
    rows.push(row);
  }
  courtOptions={id,revision,requestId};
  $("court-alternative-options").replaceChildren(...rows);
  $("court-alternatives").hidden=false;
}
function showInteriorPositionOptions(result,requestId){
  const {partition:p,options,id,revision}=result;
  const model=project.model;
  const good=n=>Number.isInteger(n)&&n>0&&n<1e6;
  const expected=(row,c)=>row.axis==="x"?[row.start,c-row.thickness/2,row.end,c+row.thickness/2]:
    [c-row.thickness/2,row.start,c+row.thickness/2,row.end];
  if(!project.project_features?.interior_partition_chat||courtyardGraph()||id!==project.id||
    revision!==project.revision||result.committed!==false||
    ["preview","operation","proposal_token"].some(k=>Object.hasOwn(result,k))||
    typeof p?.id!=="string"||!/^P[0-9]{1,4}$/.test(p.id)||!["x","y"].includes(p.axis)||
    ![p.start,p.end,p.thickness,p.height].every(good)||p.end<=p.start||
    (model.partitions||[]).some(s=>s.id===p.id)||!Array.isArray(options)||options.length<2||options.length>3||
    new Set(options.map(o=>o?.center_mm)).size!==options.length)
    throw Error("The interior positions do not match this saved project.");
  const proposed=model.partitions||[];
  const figures=[];
  const fmt=new Intl.NumberFormat(undefined,{maximumFractionDigits:6});
  const make=(tag,text)=>{const el=document.createElement(tag);if(text)el.textContent=text;return el;};
  const vector=(tag,attrs)=>{const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [name,val] of Object.entries(attrs))el.setAttribute(name,val);return el;};
  function rect(svg,[x,y,a,b],kind){
    svg.append(vector("rect",{x,y:model.depth-b,width:a-x,height:b-y,"data-scope":kind}));
  }
  for(const o of options){
    if(!good(o?.center_mm)||!["available","blocked"].includes(o.status)||
      ["proposal_token","operation","preview"].some(k=>Object.hasOwn(o,k)))
      throw Error("An interior position could not be verified.");
    const card=make("section");
    card.dataset.centerMm=o.center_mm;
    card.dataset.availability=o.status;
    card.append(make("strong",fmt.format(o.center_mm)+" mm"));
    if(o.status==="blocked"){
      if(typeof o.reason!=="string"||!o.reason.trim()||o.reason.length>300)
        throw Error("An interior position has no valid blocked explanation.");
      card.append(make("p",o.reason));
    }else{
      const area=(p.end-p.start)*p.thickness*p.height, r=expected(p,o.center_mm);
      if(!Array.isArray(o.rect_mm)||o.rect_mm.length!==4||
        !o.rect_mm.every((n,j)=>Number.isFinite(n)&&Math.abs(n-r[j])<1e-6)||
        o.rect_mm[0]<=0||o.rect_mm[1]<=0||o.rect_mm[2]>=model.length||o.rect_mm[3]>=model.depth||
        !Number.isFinite(o.added_mm3)||Math.abs(o.added_mm3-area)>.01)
        throw Error("The candidate footprint does not match the verified solid.");
      const svg=vector("svg",{viewBox:`0 0 ${model.length} ${model.depth}`,role:"img",
        "aria-label":`Saved exterior, existing partitions and one proposed partition at ${o.center_mm} millimetres`});
      rect(svg,[0,0,model.length,model.depth],"exterior");
      for(const prior of proposed)rect(svg,expected(prior,prior.centerline),"existing");
      rect(svg,o.rect_mm,"candidate");
      card.append(svg,make("p",fmt.format(o.added_mm3/1e9)+" m³ added"));
      const choose=make("button","Preview "+fmt.format(o.center_mm)+" mm");
      choose.type="button";
      choose.addEventListener("click",()=>{
        const active=interiorPositionOptions;
        if(!active||!project||busy||snapshotReview||isHistorical(project)||active.id!==project.id||
          active.revision!==project.revision||active.requestId!==requestId||requestId!==chatProposalSerial)return;
        $("instruction").value=`Add interior partition ${p.id} along ${p.axis}, centerline ${o.center_mm} mm, start ${p.start} mm, end ${p.end} mm, thickness ${p.thickness} mm, height ${p.height} mm`;
        $("plan-form").requestSubmit();
      });
      card.append(choose);
    }
    figures.push(card);
  }
  interiorPositionOptions={id,revision,requestId};
  figures.sort((a,b)=>Number(a.dataset.availability==="blocked")-Number(b.dataset.availability==="blocked"));
  $("interior-position-cards").replaceChildren(...figures);
  $("interior-position-options").hidden=false;
}
function showEntryClarification(result,requestId){
  const {id,revision,current_side,choices}=result;
  const allowed=new Set(["north","east","south","west"]);
  if(!courtyardGraph()||result.committed!==false||id!==project.id||revision!==project.revision||
    current_side!==project.model.input.entry_side||!Array.isArray(choices)||!choices.length||choices.length>3||
    new Set(choices.map(c=>c?.side)).size!==choices.length||
    choices.some(c=>!allowed.has(c?.side)||c.side===current_side||
      c.instruction!==`Move the entrance to the ${c.side} side`||typeof c.label!=="string"||!c.label.trim()))
    throw Error("These entrance choices could not be matched to the saved revision.");
  entryClarification={id,revision,requestId};
  const options=$("entry-clarification-options");
  options.replaceChildren(...choices.map(choice=>{
    const button=document.createElement("button");
    button.type="button";
    button.dataset.entrySide=choice.side;
    button.textContent=choice.label;
    button.disabled=busy;
    button.addEventListener("click",()=>{
      if(busy||!entryClarification||isHistorical(project)||entryClarification.id!==project?.id||
        entryClarification.revision!==project?.revision||entryClarification.requestId!==requestId)return;
      $("instruction").value=choice.instruction;
      $("plan-form").requestSubmit();
    });
    return button;
  }));
  $("entry-clarification").hidden=false;
}
function clearChatCompareAnswer(){
  chatCompareAnswer=null;
  chatCompareOpening=false;
  $("chat-compare-answer").hidden=true;
  $("chat-open-comparison").disabled=true;
  $("chat-compare-feedback").hidden=true;
  for(const id of ["chat-compare-title","chat-compare-geometry","chat-compare-rules","chat-compare-brief","chat-compare-feedback"])
    $(id).textContent="";
}
function chatCompareCurrent(answer){
  return !!answer&&chatCompareAnswer===answer&&answer.requestId===chatProposalSerial&&
    answer.id===project?.id&&answer.source===project?.revision&&!isHistorical(project);
}
function showChatCompareAnswer(result,requestId){
  const from=result.from_revision,to=result.to_revision, t=result.totals, rules=result.recorded_changes;
  const unsigned=x=>Number.isFinite(x)&&x>=0;
  const validLock=x=>x&&["group","layer"].includes(x.kind)&&typeof x.id==="string"&&/^[a-z0-9_]{1,80}$/.test(x.id);
  const validLocks=list=>Array.isArray(list)&&list.length<=100&&list.every(validLock);
  const ext=rules?.exterior_locked;
  const brief=rules?.brief_fields;
  if(result.id!==project?.id||result.revision!==project?.revision||result.committed!==false||
    ["operation","preview","proposal_token"].some(key=>Object.hasOwn(result,key))||
    ![from,to,result.affected_layers].every(Number.isSafeInteger)||!(0<from&&from<to&&to<=result.revision)||
    result.affected_layers<0||!unsigned(t?.added_mm3)||!unsigned(t?.removed_mm3)||
    !rules||!(ext===null||(typeof ext?.from==="boolean"&&typeof ext?.to==="boolean"&&ext.from!==ext.to))||
    !validLocks(rules.added_locks)||!validLocks(rules.removed_locks)||
    !Array.isArray(brief)||brief.length>20||!brief.every(n=>typeof n==="string"&&/^[a-z_]{1,50}$/.test(n)))
    throw Error("This comparison no longer matches the saved revisions.");
  const volume=n=>new Intl.NumberFormat(undefined,{maximumFractionDigits:9}).format(n/1e9)+" m³";
  const name=lock=>lock.kind==="layer"?layerLabel(lock.id):
    (project.layer_lock_targets?.find(g=>g.kind==="group"&&g.id===lock.id)?.label??lock.id.replaceAll("_"," "));
  const shortList=(list,format)=>list.slice(0,2).map(format).join(", ")+(list.length>2?` and ${list.length-2} more`:"");
  const lines=[];
  if(ext)lines.push("Exterior "+(ext.to?"locked":"unlocked"));
  if(rules.added_locks.length)lines.push("Locks added: "+shortList(rules.added_locks,name));
  if(rules.removed_locks.length)lines.push("Locks removed: "+shortList(rules.removed_locks,name));
  const briefNames={approach_side:"approach side",approach_basis:"approach basis",occupants:"occupancy",measurement_basis:"measurement basis"};
  $("chat-compare-title").textContent=`Revision ${from} → ${to} · Read-only`;
  $("chat-compare-geometry").textContent=result.affected_layers?
    `Added ${volume(t.added_mm3)} and removed ${volume(t.removed_mm3)} across ${result.affected_layers} ${result.affected_layers===1?"layer":"layers"}.`:
    "No geometry changed between these revisions.";
  $("chat-compare-rules").textContent=lines.join(" · ");
  $("chat-compare-rules").hidden=!lines.length;
  $("chat-compare-brief").textContent=brief.length?
    "Recorded brief changed: "+shortList(brief,n=>briefNames[n]??n.replaceAll("_"," "))+".":"";
  $("chat-compare-brief").hidden=!brief.length;
  chatCompareAnswer={id:result.id,source:result.revision,requestId,from,to};
  $("chat-compare-answer").hidden=false;
}
$("chat-open-comparison").addEventListener("click",async()=>{
  const answer=chatCompareAnswer, button=$("chat-open-comparison"), feedback=$("chat-compare-feedback");
  if(busy||chatCompareOpening||!chatCompareCurrent(answer))return;
  chatCompareOpening=true;
  button.disabled=true;
  feedback.hidden=true;
  try{
    const ready=await showInspector("history",answer);
    if(!chatCompareCurrent(answer)||historyPanel.hidden)return;
    if(!ready||Number(compareFrom.value)!==answer.from||Number(compareTo.value)!==answer.to)
      throw Error(`Couldn't open revisions ${answer.from} and ${answer.to}. The pinned comparison hasn't changed.`);
    $("compare-tools").open=true;
    compareFrom.scrollIntoView({block:"nearest"});
    compareFrom.focus({preventScroll:true});
    if(!busy)$("compare-form").requestSubmit();
  }catch(e){
    if(chatCompareCurrent(answer)){feedback.hidden=false;feedback.textContent=e.message;}
  }finally{
    if(chatCompareCurrent(answer)){chatCompareOpening=false;button.disabled=busy;}
  }
});
function clearChatProposal(){
  clearEntryClarification();
  reviewedChat=null;
  $("instruction-preview").hidden=true;
  $("chat-save").disabled=true;
  $("chat-save").textContent="Save to this project";
  $("chat-cancel").textContent="Cancel";
  $("preview-change").hidden=true;
  $("preview-members").hidden=true;
  $("preview-members").replaceChildren();
  showGeometryProposal(false);
}
const sixSuggestPanel=$("six-room-suggestion"), sixSuggestForm=$("six-suggest-form");
const sixSuggestStatus=$("six-suggest-status"), sixSuggestResult=$("six-suggest-result");
const sixSuggestUse=$("six-suggest-use"), sixSuggestNames=["north_west","north_east","west_south","west_north"];
let sixSuggestSerial=0,sixSuggestPending=false,sixSuggestion=null;
function canSuggestSix(){
  return Boolean(sixAllowed()&&project.project_features.six_room_suggestion===true&&
    project.model.schema==="courtyard-ring-v1"&&project.model.rooms?.length===4);
}
function sixSuggestSay(message){
  sixSuggestStatus.textContent=message;sixSuggestStatus.hidden=!message;
}
function resetSixSuggestion(resetForm=false){
  sixSuggestSerial++;sixSuggestPending=false;sixSuggestion=null;sixSuggestResult.hidden=true;
  $("six-suggest-measures").replaceChildren();sixSuggestSay("");
  if(resetForm){sixSuggestForm.reset();sixSuggestPanel.open=false;}
}
function syncSixSuggestion(){
  sixSuggestPanel.hidden=!canSuggestSix();
  $("six-suggest-fields").disabled=busy||sixSuggestPanel.hidden;
  $("six-suggest-run").disabled=busy||sixSuggestPanel.hidden||sixSuggestPending;
  sixSuggestUse.disabled=busy||sixSuggestPanel.hidden||sixSuggestPending||!sixSuggestion;
  $("six-suggest-discard").disabled=busy||sixSuggestPanel.hidden;
}
function sixSuggestionCurrent(active,serial){
  return active===project&&serial===sixSuggestSerial&&sixSuggestPanel.open&&canSuggestSix();
}
const sixSuggestWhole=(number,min,max)=>Number.isInteger(number)&&number>=min&&number<=max;
function inspectSixSuggestion(offer,active,packet){
  if(offer.kind!=="balanced_north_west_draft_suggestion"||offer.committed!==false||
    offer.project_id!==active.id||offer.revision!==active.revision||
    offer.objective!=="equal_clear_area_per_wing")return false;
  for(const [wing,index] of [["north",0],["west",2]]){
    const draft=offer.drafts?.[wing], d=draft?.divider, doors=draft?.rooms;
    if(draft?.revision!==active.revision||draft.fingerprint!==active.project_features[wing+"_split_review"].fingerprint||
       !sixSuggestWhole(d?.center_mm,1,30000)||d.thickness_mm!==packet.divider_thickness_mm||
       (wing==="west"&&(d.line_axis!=="x"||d.station_axis!=="y"))||!Array.isArray(doors)||doors.length!==2)
      return false;
    for(const [position,row] of doors.entries()){
      const key=sixSuggestNames[index+position], door=row?.door, area=offer.room_areas_mm2?.[key];
      if(row?.name!==packet.room_names[key]||!sixSuggestWhole(door?.center_mm,1,30000)||
         door.sill_mm!==0||door.height_mm!==packet.clear_door_head_mm||
         (wing==="west"?(door.axis!=="y"||door.width_mm!==packet.clear_door_width_mm):
          door.clear_width_mm!==packet.clear_door_width_mm)||
         !Number.isFinite(area)||area<=0)return false;
    }
    const diff=offer.area_difference_mm2?.[wing];
    if(!Number.isFinite(diff)||diff<0||
       diff!==Math.abs(offer.room_areas_mm2[sixSuggestNames[index]]-offer.room_areas_mm2[sixSuggestNames[index+1]]))
      return false;
  }
  return true;
}
function showSixSuggestion(offer){
  const el=(tag,text)=>{const item=document.createElement(tag);item.textContent=text;return item;};
  const m2=mm=>new Intl.NumberFormat(undefined,{maximumFractionDigits:7}).format(mm/1000000);
  const root=$("six-suggest-measures");root.replaceChildren();
  for(const [wing,axis,index] of [["north","X",0],["west","Y",2]]){
    const draft=offer.drafts[wing], list=el("ul","");
    const title=el("strong",(wing==="north"?"North wing":"West wing")+" · divider "+axis+" "+draft.divider.center_mm+" mm");
    for(const [i,row] of draft.rooms.entries()) list.append(el("li",row.name+" · "+
      m2(offer.room_areas_mm2[sixSuggestNames[index+i]])+" m² clear · doorway "+axis+" "+row.door.center_mm+" mm"));
    const diff=offer.area_difference_mm2[wing];
    root.append(title,list,el("p",diff===0?"Equal clear areas.":"Clear-area difference: "+new Intl.NumberFormat().format(diff)+" mm² (whole-mm rounding)."));
  }
  sixSuggestResult.hidden=false;
}
sixSuggestForm.addEventListener("input",()=>{resetSixSuggestion();syncSixSuggestion();});
sixSuggestPanel.addEventListener("toggle",()=>{if(!sixSuggestPanel.open){resetSixSuggestion();syncSixSuggestion();}});
$("six-suggest-discard").addEventListener("click",()=>{
  if(busy)return;
  resetSixSuggestion();syncSixSuggestion();sixSuggestSay("Suggestion discarded. Both forms are unchanged.");
});
sixSuggestForm.addEventListener("submit",async event=>{
  event.preventDefault();
  if(busy||sixSuggestPending||!sixSuggestPanel.open||!canSuggestSix()||!sixSuggestForm.reportValidity())return;
  resetSixSuggestion();
  const active=project, serial=sixSuggestSerial, value=key=>$("six-suggest-"+key);
  const packet={revision:active.revision,objective:"equal_clear_area_per_wing",
    room_names:Object.fromEntries(sixSuggestNames.map(key=>[key,value(key).value])),
    divider_thickness_mm:value("thickness").valueAsNumber,
    clear_door_width_mm:value("width").valueAsNumber,clear_door_head_mm:value("head").valueAsNumber};
  sixSuggestPending=true;syncSixSuggestion();sixSuggestSay("Checking both measured splits and all four doorways…");
  try{
    const offer=await send(route("/six-room-suggestion"),packet);
    if(!sixSuggestionCurrent(active,serial))return;
    if(!inspectSixSuggestion(offer,active,packet))throw Error("The suggestion no longer matches this project and its measurements.");
    sixSuggestion={active,serial,drafts:offer.drafts};showSixSuggestion(offer);
    sixSuggestSay("Suggestion ready. Neither form has been changed.");
  }catch(error){if(sixSuggestionCurrent(active,serial))sixSuggestSay(error.message);}
  finally{if(serial===sixSuggestSerial){sixSuggestPending=false;syncSixSuggestion();}}
});
sixSuggestUse.addEventListener("click",()=>{
  const current=sixSuggestion;
  if(!current||busy||!sixSuggestionCurrent(current.active,current.serial))return;
  resetNorthSplit();resetNorthSuggestion(true);resetWestSplit();clearSix();
  const put=(id,value)=>{$(id).value=String(value);};
  for(const [wing,prefix,sides] of [["north","split-",["west","east"]],["west","west-split-",["south","north"]]]){
    const draft=current.drafts[wing];
    put(prefix+"center",draft.divider.center_mm);put(prefix+"thickness",draft.divider.thickness_mm);
    for(const [i,row] of draft.rooms.entries()){
      const field=prefix+sides[i]+"-",door=row.door;
      put(field+"name",row.name);put(field+"center",door.center_mm);
      put(field+"width",wing==="north"?door.clear_width_mm:door.width_mm);
      put(field+(wing==="north"?"height":"head"),door.height_mm);
      if(wing==="north")put(field+"sill",0);
    }
  }
  resetSixSuggestion();syncSixSuggestion();syncNorthSplit();syncWestSplit();
  sixSuggestSay("North and West forms filled. Review each split separately before combining them.");
  splitSay("Suggested measurements filled. Preview this split, then preview the West split.");
  westSay("Suggested measurements filled. Preview this split before combining.");
  northSplit.open=true;
  $("split-center").focus();
});

const sixPanel=$("six-room-preview"), sixSubmit=$("six-room-run"), sixResult=$("six-room-result");
const sixDraftLabel=$("six-room-drafts"), sixStatus=$("six-room-status"), sixClear=$("six-room-clear");
const sixDrafts={north:null,west:null};
const sixSave=$("six-room-save-controls"), sixPrepare=$("six-room-prepare"), sixConfirm=$("six-room-confirm"),
  sixAck=$("six-room-ack"), sixApply=$("six-room-apply"), sixCancel=$("six-room-cancel");
let sixSerial=0,sixPending=false,sixPreview=null,sixApproval=null,sixAttempt=null;
const sixApprovalPattern=/^[a-f0-9]{112}$/;
const northDemo=new URLSearchParams(globalThis.location?.search||"").get("sixNorth")==="1";
const enrollNorth=$("six-north-enroll"), originalScope=$("six-room-scope").textContent;
$("six-north-enroll-label").hidden=!northDemo;
enrollNorth.checked=false;
const sixSaveURL=(id,action,opt)=>`/api/projects/${id}/${opt?"six-room-opt-in":"six-room-save"}/${action}`;
function revokeSixApproval(record){
  return send(sixSaveURL(record.id,"cancel",record.opt),{approval:record.approval});
}
function sixSaveEligible(){
  return Boolean(sixPreview&&sixPreview.active===project&&sixAllowed()&&sixPanel.open&&
    project.project_features?.six_room_save===true&&
    sixPreview.north===sixDrafts.north&&sixPreview.west===sixDrafts.west&&sixCurrent("north")&&sixCurrent("west"));
}
function sixStillActive(record){
  return sixSaveEligible()&&sixPreview===record.preview&&record.serial===sixSerial;
}
function sixSay(message){
  sixStatus.textContent=message;sixStatus.hidden=!message;
}
function sixAllowed(){
  return Boolean(project?.project_features?.north_split_review&&project?.project_features?.west_split_review&&
    project?.model?.input?.entry_side==="south"&&!isHistorical(project)&&!snapshotReview);
}
function sixCurrent(side){
  const row=sixDrafts[side];
  return row&&row.id===project?.id&&row.draft.revision===project.revision&&
    row.draft.fingerprint===project.project_features?.[side+"_split_review"]?.fingerprint;
}
function syncSix(){
  syncSixSuggestion();
  sixPanel.hidden=!sixAllowed();
  const a=sixCurrent("north"),b=sixCurrent("west");
  sixDraftLabel.textContent="North: "+(a?"ready":"preview first")+" · West: "+(b?"ready":"preview first");
  sixSubmit.disabled=sixPanel.hidden||busy||sixPending||Boolean(sixAttempt)||!a||!b;
  sixClear.hidden=sixResult.hidden;
  sixClear.disabled=busy||Boolean(sixAttempt);
  sixSave.hidden=!sixSaveEligible();
  $("six-north-enroll-label").hidden=!northDemo||!project?.project_features?.six_room_opt_in;
  enrollNorth.disabled=Boolean(sixAttempt||sixApproval||busy);
  $("six-room-scope").textContent=sixApproval?.opt?
    "Save this exact plan with one future North divider move. That move needs a new preview and confirmation. No other edits or restore.":originalScope;
  sixConfirm.hidden=!sixApproval;
  sixPrepare.hidden=Boolean(sixApproval);
  sixPrepare.disabled=sixSave.hidden||busy||Boolean(sixAttempt);
  sixAck.disabled=sixSave.hidden||busy||Boolean(sixAttempt);
  sixApply.disabled=sixAck.disabled||!sixAck.checked||!sixApproval;
  sixCancel.disabled=sixAck.disabled||!sixApproval;
}
function resetSixResult(){
  enrollNorth.checked=false;
  const oldApproval=sixApproval;
  sixSerial++;sixPending=false;sixPreview=null;sixApproval=null;sixAttempt=null;sixAck.checked=false;
  if(oldApproval&&!oldApproval.applying) revokeSixApproval(oldApproval).catch(()=>{});
  sixResult.hidden=true;sixResult.replaceChildren();sixSay("");
}
function clearSix(side){
  if(side) sixDrafts[side]=null;
  else {sixDrafts.north=sixDrafts.west=null;sixPanel.open=false;}
  resetSixResult();syncSix();
}
function rememberSix(side,draft,active){
  if(active!==project||!sixAllowed())return;
  resetSixResult();
  sixDrafts[side]={id:active.id,draft:structuredClone(draft)};
  syncSix();
}
function showSix(review){
  const html=(tag,text)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;return el;};
  const svg=(tag,attrs)=>{const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);return el;};
  const all=review.section.paths.flatMap(r=>r.points_mm);
  const x=Math.min(...all.map(p=>p[0])),X=Math.max(...all.map(p=>p[0]));
  const y=Math.min(...all.map(p=>p[1])),Y=Math.max(...all.map(p=>p[1]));
  const image=svg("svg",{width:"100%",viewBox:[x-260,-Y-260,X-x+520,Y-y+520].join(" "),
    role:"img","aria-label":"Native courtyard plan at plus 1000 millimetres showing six room positions and both new dividers"});
  const fill=(r,color)=>image.append(svg("rect",{x:r[0],y:-r[3],width:r[2]-r[0],height:r[3]-r[1],fill:color}));
  fill(review.court.rect_mm,"#e7edf6");
  for(const room of review.rooms)fill(room.rect_mm,"#dceade");
  for(const band of review.walk)fill(band.rect_mm,"#fae9ca");
  const paths=new Map();
  for(const path of review.section.paths)paths.set(path.layer,(paths.get(path.layer)||"")+
    "M"+path.points_mm.map(p=>p[0]+","+(-p[1])).join("L")+"Z");
  for(const [layer,d] of paths)image.append(svg("path",{d,"fill-rule":"evenodd",
    fill:layer.endsWith("_split")?"#1c6a55":"#273743"}));
  const items=html("ol");
  review.rooms.forEach((room,i)=>{
    const [a,b,c,d]=room.rect_mm;
    const marker=svg("text",{x:(a+c)/2,y:-(b+d)/2,fill:"#152d24","font-size":720,"text-anchor":"middle"});
    marker.textContent=String(i+1);image.append(marker);
    const access=review.doors.find(p=>p.nodes[0]===room.id);
    const detail=access?" · "+(access.station_mm[1]-access.station_mm[0])+" mm opening to the "+
      (access.host.endsWith("_north")?"North":"West")+" covered walk":" · unchanged room";
    items.append(html("li",room.name+detail));
  });
  sixResult.replaceChildren(html("strong","Unsaved six-room concept · from R"+review.revision),image,items,
    html("p","North and West split only. The original South entry, exterior and open court are unchanged. Concept geometry only; not a structural or code review."));
  sixResult.hidden=false;
}
sixSubmit.addEventListener("click",async()=>{
  if(!sixAllowed()||busy||sixPending||!sixCurrent("north")||!sixCurrent("west"))return;
  resetSixResult();
  const active=project,serial=sixSerial;
  sixPending=true;syncSix();sixSay("Checking both measured drafts together…");
  const current=()=>project===active&&serial===sixSerial&&sixAllowed()&&sixPanel.open;
  try{
    const review=await send(route("/six-room-preview"),{north:sixDrafts.north.draft,west:sixDrafts.west.draft});
    if(!current())return;
    if(review.kind!=="six_room_north_west_preview"||review.committed!==false||review.project_id!==active.id||
      review.revision!==active.revision||review.rooms.length!==6||review.doors.length!==4||
      review.section.scope!=="unsaved_six_room_candidate"||review.section.plane.coordinate_mm!==1000)
      throw Error("The preview no longer matches this saved revision.");
    showSix(review);
    sixPreview={active,north:sixDrafts.north,west:sixDrafts.west,rooms:review.rooms};
    sixSay("Both drafts previewed. Nothing was saved.");
  }catch(error){if(current())sixSay(error.message);}
  finally{if(serial===sixSerial){sixPending=false;syncSix();}}
});
sixPanel.addEventListener("toggle",()=>{
  if(!sixPanel.open){
    if(sixApproval?.applying){sixPanel.open=true;return;}
    resetSixResult();syncSix();
  }
});
sixClear.addEventListener("click",()=>{resetSixResult();syncSix();sixSay("Preview cleared. Nothing was saved.");});
sixAck.addEventListener("change",syncSix);
sixPrepare.addEventListener("click",async()=>{
  if(!sixSaveEligible()||busy||sixAttempt||sixApproval)return;
  const record={preview:sixPreview,serial:sixSerial,id:project.id,opt:northDemo&&project.project_features?.six_room_opt_in===true&&enrollNorth.checked};
  const draft=structuredClone({north:sixPreview.north.draft,west:sixPreview.west.draft});
  sixAttempt=record;syncSix();sixSay("Preparing a separate Save review…");
  try{
    const offer=await send(sixSaveURL(record.id,"prepare",record.opt),draft);
    const approval=typeof offer.approval==="string"&&sixApprovalPattern.test(offer.approval)?offer.approval:null;
    const valid=approval&&offer.kind==="six_room_signed_review"&&offer.committed===false&&offer.project_id===record.id&&
      offer.base_revision===record.preview.active.revision&&offer.scope===(record.opt?"one_reviewed_north_move_available":"terminal_view_export_only")&&
      Array.isArray(offer.rooms)&&offer.rooms.length===6&&record.preview.rooms.every((room,i)=>
        room.id===offer.rooms[i]?.id&&room.name===offer.rooms[i]?.name);
    if(!valid||!sixStillActive(record)){
      if(approval) revokeSixApproval({...record,approval}).catch(()=>{});
      if(sixStillActive(record)) throw Error("The Save review did not match this six-room preview.");
      return;
    }
    sixApproval={...record,approval,draft,applying:false};sixAck.checked=false;
    sixSay("Save prepared. Nothing was saved yet.");
  }catch(error){if(sixStillActive(record))sixSay(error.message);}
  finally{if(sixAttempt===record){sixAttempt=null;syncSix();if(sixApproval)sixAck.focus({preventScroll:true});}}
});
sixCancel.addEventListener("click",async()=>{
  const record=sixApproval;
  if(!record||!sixStillActive(record)||busy||sixAttempt)return;
  sixApproval=null;sixAttempt=record;sixAck.checked=false;syncSix();
  try{
    await revokeSixApproval(record);
    if(sixStillActive(record))sixSay("Save review canceled. Nothing was saved.");
  }catch(error){if(sixStillActive(record))sixSay("Save was not sent. Could not confirm cancellation: "+error.message);}
  finally{if(sixAttempt===record){sixAttempt=null;syncSix();sixPrepare.focus({preventScroll:true});}}
});
sixApply.addEventListener("click",async()=>{
  const record=sixApproval;
  if(!record||!sixStillActive(record)||busy||sixAttempt||!sixAck.checked)return;
  record.applying=true;sixAttempt=record;
  setBusy(true);syncSix();sixSay("Saving this reviewed six-room revision…");
  try{
    const next=await send(sixSaveURL(record.id,"apply",record.opt),{
      draft:record.draft,approval:record.approval,[record.opt?"approve_six_room_with_one_north_edit":"acknowledge_composite_view_export_only"]:true
    });
    if(!savedSixRoom(next)||next.id!==record.id||next.revision!==record.preview.active.revision+1)
      throw Error("The saved revision could not be verified.");
    if(project===record.preview.active)await load(next);
  }catch(error){
    if(project===record.preview.active){
      resetSixResult();sixSay(error.message+" Reopen this project in History before trying again.");
    }
  }finally{if(sixAttempt===record)sixAttempt=null;setBusy(false);syncSix();}
});

// Private static overlay. Requires explicit demo URL and both local server flags.
// The browser never decides whether the saved project can actually be edited.
const moveSixPanel=$("six-north-panel"),moveSixInput=$("six-north-mm"),moveSixPreview=$("six-north-preview"),
  moveSixCommit=$("six-north-commit"),moveSixDiscard=$("six-north-discard"),moveSixText=$("six-north-change");
let reviewedNorth=null,northRun=0;
function canMoveSixNorth(view){
  return northDemo&&view?.project_features?.six_room_north_move===true&&savedSixRoom(view)&&!isHistorical(view)&&view.revision===view.latest_revision&&
    view.model?.schema==="courtyard-six-one-north-eligible.v1"&&view.operation?.type==="consent_one_north_move";
}
const northEndpoint=(view,action)=>`/api/projects/${view.id}/six-room-north/${action}`;
function discardMoveSix(){
  const old=reviewedNorth;
  reviewedNorth=null;northRun++;
  moveSixText.textContent="";
  moveSixDiscard.hidden=moveSixCommit.hidden=true;
  if(old)send(northEndpoint(old.view,"cancel"),{approval:old.approval}).catch(()=>{});
}
function resetNorthMove(){
  discardMoveSix();
  moveSixPanel.hidden=!canMoveSixNorth(project);
  moveSixPanel.open=false;
  moveSixInput.value="";
  moveSixPreview.disabled=moveSixInput.disabled=false;
}
moveSixInput.addEventListener("input",discardMoveSix);
moveSixDiscard.onclick=()=>{discardMoveSix();moveSixInput.focus();};
moveSixPanel.ontoggle=()=>{if(!moveSixPanel.open&&!moveSixInput.disabled)discardMoveSix();};
moveSixPreview.onclick=async()=>{
  if(busy||!canMoveSixNorth(project)||moveSixPreview.disabled)return;
  discardMoveSix();
  const dx=moveSixInput.valueAsNumber;
  if(!Number.isInteger(dx)||!dx||!moveSixInput.checkValidity()){
    moveSixText.textContent="Enter a nonzero whole number in millimetres.";moveSixInput.focus();return;
  }
  const view=project,run=northRun;
  const draft={base_revision:view.revision,divider:"room_divider_north_split",delta_x_mm:dx};
  moveSixPreview.disabled=moveSixInput.disabled=true;
  moveSixText.textContent="Checking room widths and fixed openings…";
  try{
    const result=await send(northEndpoint(view,"prepare"),draft);
    const {approval,receipt:r}=result;
    if(run!==northRun||view!==project||!moveSixPanel.open){
      if(sixApprovalPattern.test(approval))send(northEndpoint(view,"cancel"),{approval}).catch(()=>{});
      return;
    }
    if(result.kind!=="six_room_signed_review"||result.scope!=="final_north_move_view_export_only"||
       result.committed!==false||result.project_id!==view.id||result.base_revision!==view.revision||
       !sixApprovalPattern.test(approval)||r?.divider!==draft.divider||r.delta_x_mm!==dx||
       r.unchanged_native_bodies!==21||Object.keys(r.door_access).length!==4||
       r.after_mm[0]-r.before_mm[0]!==dx)throw Error("The preview did not match this move.");
    const areas=result.rooms.filter(x=>["room_north_west","room_north_east"].includes(x.id))
      .map(x=>x.name+": "+(x.area_mm2/1e6).toFixed(2)+" m²");
    if(areas.length!==2)throw Error("Missing measured North rooms.");
    moveSixText.textContent=`R${view.revision} · ${Math.abs(dx)} mm ${dx>0?"east":"west"}. North divider left edge: ${r.before_mm[0]} → ${r.after_mm[0]} mm. ${areas.join(" · ")}. Four openings retained. Saving ends editing.`;
    reviewedNorth={view,draft,approval};
    moveSixDiscard.hidden=moveSixCommit.hidden=false;
    moveSixCommit.focus();
  }catch(error){if(run===northRun)moveSixText.textContent=error.message;}
  finally{if(run===northRun)moveSixPreview.disabled=moveSixInput.disabled=false;}
};
moveSixCommit.onclick=async()=>{
  const review=reviewedNorth;
  if(!review||busy||review.view!==project||!canMoveSixNorth(project)||
     review.draft.delta_x_mm!==moveSixInput.valueAsNumber)return;
  const {view,draft,approval}=review;
  reviewedNorth=null;
  discardMoveSix();setBusy(true);moveSixPreview.disabled=moveSixInput.disabled=true;
  moveSixText.textContent="Saving the reviewed move…";
  try{
    const next=await send(northEndpoint(view,"apply"),{draft,approval,approve_exact_north_move:true});
    if(next.id!==view.id||next.revision!==view.revision+1||next.model?.schema!=="courtyard-six-one-north-complete.v1")
      throw Error("The save result could not be verified.");
    if(project===view)await load(next);
  }catch(error){if(project===view)moveSixText.textContent=error.message+" Reopen the project before retrying.";}
  finally{setBusy(false);}
};

const northSplit=$("north-split"), northSplitForm=$("north-split-form");
const northSplitStatus=$("north-split-status"), northSplitResult=$("north-split-result");
const suggestNorth=$("north-suggest"), suggestNorthForm=$("north-suggest-form"), suggestNorthStatus=$("north-suggest-status"), suggestNorthResult=$("north-suggest-result");
let suggestNorthSerial=0, suggestNorthPending=false;
function suggestSay(text){suggestNorthStatus.textContent=text;suggestNorthStatus.hidden=!text;}
function resetNorthSuggestion(resetForm=false){
  suggestNorthSerial++;suggestNorthPending=false;
  suggestNorthResult.replaceChildren();suggestNorthResult.hidden=true;suggestSay("");
  if(resetForm){suggestNorthForm.reset();suggestNorth.open=false;}
}
let northSplitSerial=0, approvedNorthSplit=null;
function resetNorthSplit(resetForm=false){
  northSplitSerial++;approvedNorthSplit=null;
  northSplitResult.replaceChildren();northSplitResult.hidden=true;
  northSplitStatus.hidden=true;northSplitStatus.textContent="";
  if(resetForm){northSplitForm.reset();northSplit.open=false;}
}
function syncNorthSplit(){
  const eligible=project?.project_features?.north_split_review;
  northSplit.hidden=!eligible||isHistorical(project)||Boolean(snapshotReview);
  $("north-split-fields").disabled=busy||northSplit.hidden;
  $("north-suggest-fields").disabled=busy||northSplit.hidden;
  $("north-suggest-submit").disabled=busy||suggestNorthPending||northSplit.hidden;
  for(const button of suggestNorthResult.querySelectorAll("button"))button.disabled=busy||northSplit.hidden;
  const ack=$("north-split-ack");
  if(ack){
    ack.disabled=busy||northSplit.hidden;
    $("north-split-apply").disabled=ack.disabled||!ack.checked;
    $("north-split-cancel").disabled=ack.disabled;
  }
}
function loadNorthSplit(doc){
  resetNorthSplit(true);
  resetNorthSuggestion(true);
  syncNorthSplit();
  if(northSplit.hidden)return;
  const room=doc.model.rooms.find(r=>r.id==="room_north");
  const wall=doc.model.walls.find(w=>w.id==="walk_wall_north");
  $("north-split-guide").textContent="Local X increases east from the southwest corner. Clear North slot X: "+
    room.rect_mm[0]+"–"+room.rect_mm[2]+" mm. Walk wall X: "+wall.rect_mm[0]+"–"+wall.rect_mm[2]+" mm. Each door must be inside its own room and leave jamb clearance.";
}
function splitSay(info){northSplitStatus.textContent=info;northSplitStatus.hidden=!info;}
function showNorthSplit(review,proposal){
  const html=(tag,text)=>{const node=document.createElement(tag);node.textContent=text;return node;};
  const heading=html("strong","Unsaved concept · from R"+review.revision);
  const note=html("p","Open court and exterior unchanged. The new divider and two floor-level openings were checked in the native model. Not a structural or compliance review.");
  const list=document.createElement("ul");
  review.rooms.forEach(room=>{
    const door=review.doors.find(d=>d.nodes[0]===room.id&&d.nodes[1]==="walk_north");
    const area=new Intl.NumberFormat(undefined,{maximumFractionDigits:6}).format(room.area_mm2/1000000);
    list.append(html("li",room.name+" · "+area+" m² clear · "+(door.station_mm[1]-door.station_mm[0])+
      " × "+door.height_mm+" mm opening to the North covered walk"));
  });
  const fig=document.createElement("figure"), ns="http://www.w3.org/2000/svg";
  const svg=(tag,attrs)=>{
    const node=document.createElementNS(ns,tag);
    Object.entries(attrs).forEach(([key,value])=>node.setAttribute(key,value));return node;
  };
  const [x,y,X,Y]=project.model.walls.reduce(([a,b,c,d],w)=>[
    Math.min(a,w.rect_mm[0]),Math.min(b,w.rect_mm[1]),Math.max(c,w.rect_mm[2]),Math.max(d,w.rect_mm[3])
  ],[Infinity,Infinity,-Infinity,-Infinity]);
  const image=svg("svg",{viewBox:[x-275,-Y-275,X-x+550,Y-y+550].join(" "),role:"img",
    "aria-label":"Native horizontal cut at plus 1000 millimetres. Two North rooms each have an opening onto the covered walk. North is up."});
  function rect(r,color){
    image.append(svg("rect",{x:r[0],y:-r[3],width:r[2]-r[0],height:r[3]-r[1],fill:color}));
  }
  review.rooms.forEach(r=>rect(r.rect_mm,"#dceade"));rect(review.court.rect_mm,"#e7edf6");rect(review.walk.rect_mm,"#f6e6c9");
  const paths=new Map();
  review.section.paths.forEach(path=>{
    const shape="M"+path.points_mm.map(([u,v])=>u+","+(-v)).join("L")+"Z";
    paths.set(path.layer,(paths.get(path.layer)||"")+shape);
  });
  for(const [layer,d] of paths) image.append(svg("path",{d,fill:layer==="room_divider_north_split"?"#1c6a55":"#273743","fill-rule":"evenodd"}));
  function label(r,value){const t=svg("text",{x:(r[0]+r[2])/2,y:-(r[1]+r[3])/2,"text-anchor":"middle","font-size":590,fill:"#24333e"});t.textContent=value;image.append(t);}
  label(review.rooms[0].rect_mm,"1");label(review.rooms[1].rect_mm,"2");label(review.court.rect_mm,"Open court");label(review.walk.rect_mm,"North walk");
  list.children[0].prepend("1 · ");list.children[1].prepend("2 · ");
  fig.append(image,html("figcaption","Native plan cut at +1,000 mm · North up · Green: rooms and new divider."));
  const scope=html("p","Saving creates revision "+(review.revision+1)+
    ". You can view and export it, and save up to eight North divider moves plus one North walk doorway move. Other editing and restoring are unavailable. Earlier drawings still open in History; opening one does not revert the project.");
  const acknowledgment=document.createElement("label");
  const ack=document.createElement("input");ack.id="north-split-ack";ack.type="checkbox";
  acknowledgment.append(ack,html("span","I understand: 8 North divider moves, 1 walk doorway move. No restore."));
  ack.addEventListener("change",syncNorthSplit);
  const controls=document.createElement("div");controls.className="chat-review";
  const save=html("button","Save five-room revision"), cancel=html("button","Cancel");
  save.type=cancel.type="button";save.className="primary";save.id="north-split-apply";cancel.id="north-split-cancel";
  save.addEventListener("click",()=>saveNorthSplit(proposal));cancel.addEventListener("click",()=>{
    resetNorthSplit();splitSay("Preview discarded. Nothing was saved.");
    $("north-split-submit").focus();
  });
  controls.append(save,cancel);
  northSplitResult.replaceChildren(heading,fig,list,note,scope,acknowledgment,controls);northSplitResult.hidden=false;
  syncNorthSplit();
}
suggestNorth.addEventListener("toggle",()=>{if(!suggestNorth.open){resetNorthSuggestion();syncNorthSplit();}});
suggestNorthForm.addEventListener("input",()=>{resetNorthSuggestion();syncNorthSplit();});
suggestNorthForm.addEventListener("submit",async event=>{
  event.preventDefault();
  if(busy||northSplit.hidden||!northSplit.open||!suggestNorth.open||suggestNorthPending)return;
  resetNorthSuggestion();suggestNorthPending=true;syncNorthSplit();
  const active=project, serial=suggestNorthSerial;
  const current=()=>project===active&&serial===suggestNorthSerial&&northSplit.open&&suggestNorth.open&&!northSplit.hidden;
  const sourceField=name=>$("north-suggest-"+name).value;
  const fingerprint=active.project_features.north_split_review.fingerprint;
  const request={objective:"equal_clear_area",room_names:[sourceField("west"),sourceField("east")],
    divider_thickness_mm:Number(sourceField("thickness")),clear_door_width_mm:Number(sourceField("width")),
    clear_door_head_mm:Number(sourceField("head"))};
  suggestSay("Checking both openings and equal clear room area…");
  try{
    const candidate=await send(route("/north-split-suggestion"),{revision:active.revision,fingerprint,request});
    if(!current())return;
    const {draft,rooms}=candidate;
    if(candidate.kind!=="north_split_equal_suggestion"||candidate.committed!==false||candidate.project_id!==active.id||
       draft?.revision!==active.revision||draft.fingerprint!==fingerprint||!Array.isArray(rooms)||rooms.length!==2)
      throw Error("This suggestion no longer matches the selected project.");
    const p=document.createElement("p");
    p.textContent="Suggested divider X "+draft.divider.center_mm+" mm. "+rooms.map((r,i)=>r.name+
      ": "+(r.area_mm2/1000000).toFixed(6).replace(/0+$/,"").replace(/[.]$/,"")+" m²; doorway X "+draft.rooms[i].door.center_mm+" mm").join(" · ")+".";
    const note=document.createElement("p");
    note.textContent="Uses the nearest whole-mm divider and centers each opening in its feasible span. No structural or code review. Adopt to fill the manual fields; Preview and Save are still separate.";
    const adopt=document.createElement("button");adopt.type="button";adopt.id="north-suggest-adopt";adopt.textContent="Use these measurements";
    adopt.addEventListener("click",()=>{
      if(!current()||busy)return;
      resetNorthSplit();
      clearSix("north");
      const put=(key,value)=>{$("split-"+key).value=String(value);};
      put("center",draft.divider.center_mm);put("thickness",draft.divider.thickness_mm);
      ["west","east"].forEach((side,i)=>{
        const room=draft.rooms[i];put(side+"-name",room.name);put(side+"-center",room.door.center_mm);
        put(side+"-width",room.door.clear_width_mm);put(side+"-height",room.door.height_mm);put(side+"-sill",room.door.sill_mm);
      });
      resetNorthSuggestion();suggestNorth.open=false;syncNorthSplit();splitSay("Measurements filled. Preview the split before deciding whether to save.");
      $("split-center").focus();
    });
    suggestNorthResult.replaceChildren(p,note,adopt);suggestNorthResult.hidden=false;
    suggestSay("Suggestion ready. No measurements or project were changed.");
  }catch(error){if(current())suggestSay(error.message);}
  finally{if(current()){suggestNorthPending=false;syncNorthSplit();}}
});
northSplitForm.addEventListener("input",()=>{resetNorthSplit();clearSix("north");});
northSplit.addEventListener("toggle",()=>{if(!northSplit.open){resetNorthSplit();resetNorthSuggestion();syncNorthSplit();}});
northSplitForm.addEventListener("submit",async event=>{
  event.preventDefault();
  if(busy||northSplit.hidden||!northSplit.open)return;
  resetNorthSplit();
  const serial=northSplitSerial, active=project, fingerprint=active.project_features.north_split_review.fingerprint;
  const val=key=>$("split-"+key).value, mm=key=>Number(val(key));
  const draft={revision:active.revision,fingerprint,divider:{center_mm:mm("center"),thickness_mm:mm("thickness")},
    rooms:["west","east"].map(side=>({name:val(side+"-name"),door:{center_mm:mm(side+"-center"),clear_width_mm:mm(side+"-width"),
      height_mm:mm(side+"-height"),sill_mm:mm(side+"-sill")}}))};
  const stillCurrent=()=>northSplitSerial===serial&&active===project&&northSplit.open&&!northSplit.hidden;
  splitSay("Checking the two rooms and the native plan…");
  $("north-split-submit").disabled=true;
  try{
    const review=await send(route("/north-split-review"),draft);
    if(!stillCurrent())return;
    if(review.kind!=="north_split_read_only"||review.committed!==false||review.revision!==active.revision||
       review.fingerprint!==fingerprint||!/^([0-9a-f]{64})$/.test(review.review_token))
      throw Error("The result no longer matches this saved revision.");
    const proposal={active,serial,body:{draft,review_token:review.review_token}};
    approvedNorthSplit=proposal;
    rememberSix("north",draft,active);
    showNorthSplit(review,proposal);
    splitSay("Review ready. Nothing was saved.");
  }catch(error){if(stillCurrent())splitSay(error.message);}
  finally{$("north-split-submit").disabled=false;}
});

async function saveNorthSplit(proposal){
  if(busy||northSplit.hidden||!northSplit.open||!$("north-split-ack")?.checked||approvedNorthSplit!==proposal||project!==proposal.active||
     proposal.serial!==northSplitSerial)return;
  approvedNorthSplit=null;
  setBusy(true);
  splitSay("Saving the reviewed model and verifying its native STEP…");
  try{
    const next=await send(route("/north-split-review/apply"),{...proposal.body,acknowledge_read_only:true});
    if(!savedNorthSplit(next)||next.id!==proposal.active.id||next.revision!==proposal.active.revision+1)
      throw Error("The save result could not be verified. Reopen the latest project.");
    await load(next);
  }catch(error){
    resetNorthSplit();
    splitSay(error.message);
  }finally{setBusy(false);}
}

const westSplit=$("west-split"), westForm=$("west-split-form"), westResult=$("west-split-result"), westStatus=$("west-split-status");
let westSerial=0, westPending=false;
function westSay(text){westStatus.textContent=text;westStatus.hidden=!text;}
function resetWestSplit(form=false){
  westSerial++;westPending=false;westResult.replaceChildren();westResult.hidden=true;westSay("");
  if(form){westForm.reset();westSplit.open=false;}
}
function syncWestSplit(){
  westSplit.hidden=!project?.project_features?.west_split_review||isHistorical(project)||Boolean(snapshotReview);
  $("west-split-fields").disabled=busy||westSplit.hidden;
  $("west-split-preview").disabled=busy||westSplit.hidden||westPending;
  const prepare=$("west-split-prepare"), ack=$("west-split-save-ack"), save=$("west-split-apply");
  if(prepare)prepare.disabled=busy||westPending||westSplit.hidden;
  if(ack){ack.disabled=busy||westPending||westSplit.hidden;save.disabled=ack.disabled||!ack.checked;}
}
function loadWestSplit(doc){
  resetWestSplit(true);syncWestSplit();
  if(!westSplit.hidden)$("west-split-guide").textContent="Local Y increases north. The measured West walk interval is "+
    doc.project_features.west_split_review.walk_station_mm.join("–")+" mm. Both openings must fit this interval with clear jambs.";
}
function showWestSplit(review,prepareSave){
  const make=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el;};
  const svg=(tag,attrs)=>{const el=document.createElementNS("http://www.w3.org/2000/svg",tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);return el;};
  const pts=review.section.paths.flatMap(p=>p.points_mm);
  const x0=Math.min(...pts.map(p=>p[0])),x1=Math.max(...pts.map(p=>p[0]));
  const y0=Math.min(...pts.map(p=>p[1])),y1=Math.max(...pts.map(p=>p[1]));
  const pad=400;
  const image=svg("svg",{viewBox:[x0-pad,-y1-pad,x1-x0+2*pad,y1-y0+2*pad].join(" "),
    role:"img","aria-label":"West split, native +1000 mm plan, north up. Teal divider and two separate West walk openings.",
    width:"100%",height:"auto"});
  const groups=new Map();
  for(const row of review.section.paths){
    const wire=row.points_mm.map((p,i)=>(i?"L":"M")+p[0]+" "+(-p[1])).join(" ")+" Z ";
    groups.set(row.layer,(groups.get(row.layer)||"")+wire);
  }
  for(const [layer,d] of groups)image.append(svg("path",{d,"fill-rule":"evenodd",
    fill:layer==="room_divider_west_split"?"#0b7455":"#273743","data-west-layer":layer}));
  const D=review.divider.rect_mm[2], items=make("ul","");
  for(const [i,room] of review.rooms.entries()){
    const door=review.doors.find(p=>p.nodes[0]===room.id);
    const [a,b]=door.station_mm;
    const area=new Intl.NumberFormat(undefined,{maximumFractionDigits:6}).format(room.area_mm2/1e6);
    items.append(make("li",String(i+1)+" · "+room.name+" · "+area+" m² clear · Y "+a+"–"+b+" mm opening, "+door.height_mm+" mm high"));
    image.append(svg("line",{x1:D,x2:review.walk.rect_mm[0],y1:-(a+b)/2,y2:-(a+b)/2,
      stroke:"#0b7455","stroke-width":160,"data-west-opening":door.id}));
    const r=room.rect_mm, label=svg("text",{x:(r[0]+r[2])/2,y:-(r[1]+r[3])/2,"text-anchor":"middle","font-size":620,fill:"#192f38"});
    label.textContent=String(i+1);image.append(label);
  }
  const figure=document.createElement("figure");figure.append(image,make("figcaption","Native plan cut at +1,000 mm · north up · both openings on the West walk."));
  const prepare=make("button","Prepare a West Save");prepare.type="button";prepare.id="west-split-prepare";
  prepare.addEventListener("click",prepareSave);
  westResult.replaceChildren(make("strong","Unsaved West split · from R"+review.revision),figure,items,
    make("p","The exterior, court and other rooms stay unchanged. To save, separately approve the view/export-only limits."),prepare);
  westResult.hidden=false;
}
westForm.addEventListener("input",()=>{resetWestSplit();syncWestSplit();clearSix("west");});
westSplit.addEventListener("toggle",()=>{if(!westSplit.open){resetWestSplit();syncWestSplit();}});
westForm.addEventListener("submit",async event=>{
  event.preventDefault();
  if(busy||westPending||westSplit.hidden||!westSplit.open)return;
  resetWestSplit();westPending=true;syncWestSplit();
  const active=project,serial=westSerial,fp=active.project_features.west_split_review.fingerprint;
  const current=()=>project===active&&serial===westSerial&&westSplit.open&&!westSplit.hidden;
  const field=name=>$("west-split-"+name).value, mm=name=>Number(field(name));
  const payload={revision:active.revision,fingerprint:fp,divider:{line_axis:"x",station_axis:"y",center_mm:mm("center"),thickness_mm:mm("thickness")},
    rooms:["south","north"].map(side=>({name:field(side+"-name"),door:{axis:"y",center_mm:mm(side+"-center"),
      width_mm:mm(side+"-width"),height_mm:mm(side+"-head"),sill_mm:0}}))};
  westSay("Checking the West divider and both measured door openings…");
  try{
    const review=await send(route("/west-split-review"),payload);
    if(!current())return;
    if(review.kind!=="west_split_read_only"||review.committed!==false||review.revision!==active.revision||
       review.project_id!==active.id||review.fingerprint!==fp)throw Error("This West review no longer matches the selected project.");
    rememberSix("west",payload,active);
    showWestSplit(review,async()=>{
      if(!current()||busy||westPending)return;
      westPending=true;syncWestSplit();
      try{
        const offer=await send(route("/west-split-save/prepare"),{draft:payload});
        if(!current())return;
        if(offer.kind!=="west_split_signed_review"||offer.committed!==false||offer.read_only!==true||
           offer.revision!==active.revision||!/^[a-f0-9]{64}$/.test(offer.review_token))
          throw Error("The Save review no longer matches this West revision.");
        $("west-split-prepare").remove();
        const ack=document.createElement("input");ack.type="checkbox";ack.id="west-split-save-ack";
        const label=document.createElement("label");
        const text=document.createElement("span");
        text.textContent="I understand: only an eligible South-entry West divider can move once. No other editing or restore. Earlier versions only reopen.";
        label.append(ack,text);
        const save=document.createElement("button");save.type="button";save.id="west-split-apply";save.textContent="Save West split";
        ack.addEventListener("change",syncWestSplit);
        save.addEventListener("click",async()=>{
          if(!current()||busy||!ack.checked)return;
          setBusy(true);
          try{
            const next=await send(route("/west-split-save/apply"),{draft:payload,review_token:offer.review_token,
              acknowledge_west_view_export_only:true});
            if(!savedWestSplit(next)||next.id!==active.id||next.revision!==active.revision+1)
              throw Error("The saved West revision could not be verified. Reopen the project.");
            await load(next);
          }catch(error){resetWestSplit();westSay(error.message);}
          finally{setBusy(false);}
        });
        westResult.append(label,save);westSay("Save prepared. Nothing was saved yet.");
      }catch(error){if(current())westSay(error.message);}
      finally{if(current()){westPending=false;syncWestSplit();}}
    });westSay("Preview ready. Nothing was saved.");
  }catch(error){if(current())westSay(error.message);}
  finally{if(current()){westPending=false;syncWestSplit();}}
});
const wingPanel=$("oriented-wing"), wingForm=$("oriented-wing-form"), wingChoice=$("oriented-wing-choice"),
  wingResult=$("oriented-wing-result"), wingStatus=$("oriented-wing-status");
let wingSerial=0, wingPending=false;
const wingFeature=()=>project?.project_features?.oriented_wing_review||{};
function wingSay(text){wingStatus.textContent=text;wingStatus.hidden=!text;}
function clearWing(){wingSerial++;wingPending=false;wingResult.replaceChildren();wingResult.hidden=true;wingSay("");}
function syncOrientedWing(){
  wingPanel.hidden=!Object.keys(wingFeature()).length||isHistorical(project)||Boolean(snapshotReview);
  $("oriented-wing-fields").disabled=busy||wingPanel.hidden;
  $("oriented-wing-preview").disabled=busy||wingPanel.hidden||wingPending;
}
function wingAxisCopy(){
  const option=wingFeature()[wingChoice.value];
  if(!option){$("oriented-wing-guide").textContent="";return;}
  const axis=option.axis.toUpperCase(), direction=option.axis==="y"?"north":"east";
  $("oriented-wing-guide").textContent=axis+" increases "+direction+" from the local southwest origin. Divider and both doors use "+axis+
    " stations. Measured walk interval: "+option.walk_station_mm.join("–")+" mm. Both openings require floor-level sills and clear jambs.";
  const sides=option.axis==="y"?["South","North"]:["West","East"];
  sides.forEach((side,i)=>$("oriented-wing-room-"+(i+1)).textContent=side+" room and opening");
}
function loadOrientedWing(){
  clearWing();wingForm.reset();wingPanel.open=false;wingChoice.replaceChildren();
  for(const key of ["east","south"])if(wingFeature()[key]){
    const op=document.createElement("option");op.value=key;op.textContent=key==="east"?"East wing · Y stations":"South wing · X stations";
    wingChoice.append(op);
  }
  syncOrientedWing();wingAxisCopy();
}
function showWing(review){
  const text=(name,value)=>{const x=document.createElement(name);x.textContent=value;return x;};
  const svg=(name,attributes)=>{const x=document.createElementNS("http://www.w3.org/2000/svg",name);for(const [k,v] of Object.entries(attributes))x.setAttribute(k,v);return x;};
  const points=review.section.paths.flatMap(p=>p.points_mm), xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
  const xl=Math.min(...xs),xr=Math.max(...xs),yb=Math.min(...ys),yt=Math.max(...ys),pad=400;
  const plan=svg("svg",{viewBox:[xl-pad,-yt-pad,xr-xl+2*pad,yt-yb+2*pad].join(" "),"aria-label":"Native floor plan with two separate "+review.wing+" walk openings",role:"img",width:"100%",height:"auto"});
  const layers=new Map();
  for(const row of review.section.paths){
    const wire=row.points_mm.map(([x,y],i)=>(i?"L":"M")+x+" "+(-y)).join(" ")+" Z ";
    layers.set(row.layer,(layers.get(row.layer)||"")+wire);
  }
  for(const [layer,d] of layers)plan.append(svg("path",{d,fill:layer===review.divider.id?"#0b7455":"#273743","fill-rule":"evenodd","data-wing-layer":layer}));
  const items=text("ul","");
  for(const [i,room] of review.rooms.entries()){
    const door=review.doors.find(p=>p.nodes[0]===room.id), r=room.rect_mm, w=review.walk.rect_mm, [a,b]=door.station_mm;
    const p=(a+b)/2;
    const line=review.axis==="x"?{x1:p,x2:p,y1:-r[3],y2:-w[1]}:{x1:r[0],x2:w[2],y1:-p,y2:-p};
    plan.append(svg("line",{...line,"data-wing-opening":door.id,stroke:"#0b7455","stroke-width":160}));
    const number=svg("text",{x:(r[0]+r[2])/2,y:-(r[1]+r[3])/2,"text-anchor":"middle","font-size":590,fill:"#273743"});
    number.textContent=String(i+1);plan.append(number);
    const area=new Intl.NumberFormat(undefined,{maximumFractionDigits:6}).format(room.area_mm2/1e6);
    items.append(text("li",(i+1)+" · "+room.name+" · "+area+" m² clear · "+review.axis.toUpperCase()+" "+a+"–"+b+" mm opening"));
  }
  const figure=document.createElement("figure");figure.append(plan,text("figcaption","Native plan cut at +1,000 mm · north up."));
  const which=review.wing[0].toUpperCase()+review.wing.slice(1);
  wingResult.replaceChildren(text("strong","Unsaved "+which+" split · from R"+review.revision),figure,items,
    text("p","Both doorways face the "+which+" walk. The exterior, open court and other rooms are unchanged. This preview has no Save or export."));
  wingResult.hidden=false;
}
wingForm.addEventListener("input",()=>{clearWing();wingAxisCopy();syncOrientedWing();});
wingChoice.addEventListener("change",()=>{
  // No station/dimensions silently transfer to another physical orientation.
  const chosen=wingChoice.value;wingForm.reset();wingChoice.value=chosen;
  clearWing();wingAxisCopy();syncOrientedWing();
});
wingPanel.addEventListener("toggle",()=>{if(!wingPanel.open){clearWing();syncOrientedWing();}});
wingForm.addEventListener("submit",async event=>{
  event.preventDefault();
  const option=wingFeature()[wingChoice.value];
  if(!option||busy||wingPanel.hidden||!wingPanel.open||wingPending)return;
  clearWing();wingPending=true;syncOrientedWing();
  const active=project,serial=wingSerial,wing=wingChoice.value;
  const current=()=>project===active&&serial===wingSerial&&wingPanel.open&&!wingPanel.hidden;
  const val=k=>$("oriented-wing-"+k).value, mm=k=>Number(val(k));
  const draft={wing,revision:active.revision,fingerprint:option.fingerprint,
    divider:{axis:option.axis,center_mm:mm("center"),thickness_mm:mm("thickness")},
    rooms:[1,2].map(i=>({name:val("name-"+i),door:{axis:option.axis,center_mm:mm("door-"+i),
      width_mm:mm("width-"+i),head_mm:mm("head-"+i),sill_mm:0}}))};
  wingSay("Checking both openings and the native plan cut…");
  try{
    const review=await send(route("/oriented-wing-review"),draft);
    if(!current())return;
    if(review.kind!=="oriented_wing_read_only"||review.committed!==false||review.project_id!==active.id||
       review.revision!==active.revision||review.wing!==wing||review.axis!==option.axis||review.fingerprint!==option.fingerprint)
      throw Error("The wing review no longer matches this project.");
    showWing(review);wingSay("Preview ready. Nothing was saved.");
  }catch(error){if(current())wingSay(error.message);}
  finally{if(current()){wingPending=false;syncOrientedWing();}}
});
const westMove=$("west-divider-edit"), westMoveForm=$("west-divider-form"), westMoveResult=$("west-divider-result"), westMoveStatus=$("west-divider-status");
let westMoveSerial=0, westMovePending=false;
function westMoveSay(text){westMoveStatus.textContent=text;westMoveStatus.hidden=!text;}
function resetWestMove(){westMoveSerial++;westMovePending=false;westMoveResult.replaceChildren();westMoveResult.hidden=true;westMoveSay("");}
function syncWestDivider(){
  westMove.hidden=!savedWestSplit()||isHistorical(project)||project.project_features?.west_divider_move!==true;
  $("west-divider-fields").disabled=busy||westMove.hidden;
  $("west-divider-preview").disabled=busy||westMovePending||westMove.hidden;
  for(const el of westMoveResult.querySelectorAll("button"))el.disabled=busy||westMove.hidden;
}
function loadWestDivider(){resetWestMove();westMoveForm.reset();westMove.open=false;syncWestDivider();}
westMoveForm.addEventListener("input",()=>{resetWestMove();syncWestDivider();});
westMove.addEventListener("toggle",()=>{if(!westMove.open){resetWestMove();syncWestDivider();}});
westMoveForm.addEventListener("submit",async event=>{
  event.preventDefault();
  if(westMove.hidden||busy||westMovePending||!westMove.open)return;
  resetWestMove();westMovePending=true;syncWestDivider();
  const active=project,serial=westMoveSerial,dir=$("west-divider-direction").value;
  const delta=$("west-divider-distance").valueAsNumber*(dir==="north"?1:-1);
  const operation={type:"courtyard_west_divider_move",base_revision:active.revision,delta_mm:delta};
  const current=()=>active===project&&westMove.open&&!westMove.hidden&&westMoveSerial===serial;
  westMoveSay("Checking the measured West divider and fixed door jambs…");
  try{
    const offer=await send(route("/west-divider/propose"),{operation});
    if(!current())return;
    if(offer.kind!=="west_divider_move_preview"||offer.committed!==false||offer.project_id!==active.id||
       offer.base_revision!==active.revision||offer.operation?.delta_mm!==delta||!/^[0-9a-f]{64}$/.test(offer.review_token))
      throw Error("The West divider preview no longer matches this revision.");
    const make=(tag,value)=>{const e=document.createElement(tag);e.textContent=value;return e;};
    const svg=(tag,attrs)=>{const e=document.createElementNS("http://www.w3.org/2000/svg",tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);return e;};
    const points=offer.section.paths.flatMap(p=>p.points_mm);
    const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]),x=Math.min(...xs),y=Math.min(...ys),X=Math.max(...xs),Y=Math.max(...ys);
    const image=svg("svg",{viewBox:[x-400,-Y-400,X-x+800,Y-y+800].join(" "),role:"img","aria-label":"Native plan preview showing the single West divider move.",width:"100%",height:"auto"});
    const paths=new Map();
    for(const row of offer.section.paths){
      const line=row.points_mm.map((p,i)=>(i?"L":"M")+p[0]+" "+(-p[1])).join(" ")+" Z ";
      paths.set(row.layer,(paths.get(row.layer)||"")+line);
    }
    for(const [layer,d] of paths)image.append(svg("path",{d,fill:layer==="room_divider_west_split"?"#0b7455":"#273743","fill-rule":"evenodd","data-west-moving-layer":layer}));
    const before=active.model.walls.find(w=>w.id==="room_divider_west_split").rect_mm;
    image.append(svg("rect",{x:before[0],y:-before[3],width:before[2]-before[0],height:before[3]-before[1],fill:"none",stroke:"#4f8172","stroke-width":65,"stroke-dasharray":"200 120"}));
    const fig=document.createElement("figure");fig.append(image,make("figcaption","Native +1,000 mm cut · green: proposed divider · dashed: current position."));
    const roomSizes=make("ul","");
    for(const room of offer.rooms)roomSizes.append(make("li",room.name+": "+(room.area_mm2/1e6).toFixed(4)+" m² clear"));
    const save=make("button","Save West divider move"),cancel=make("button","Cancel");
    save.type=cancel.type="button";save.id="west-divider-apply";cancel.id="west-divider-cancel";
    cancel.addEventListener("click",()=>{resetWestMove();syncWestDivider();westMoveSay("Preview discarded. Nothing was saved.");});
    save.addEventListener("click",async()=>{
      if(busy||!current())return;
      setBusy(true);
      try{
        const next=await send(route("/west-divider/apply"),{operation,review_token:offer.review_token});
        if(!savedWestSplit(next)||next.id!==active.id||next.revision!==active.revision+1)
          throw Error("Saved West revision could not be confirmed. Reopen the project.");
        await load(next);status("West divider moved. Both doors, the exterior and court are unchanged.");
      }catch(error){resetWestMove();westMoveSay(error.message);}
      finally{setBusy(false);}
    });
    westMoveResult.replaceChildren(make("strong","Unsaved West divider move · from R"+offer.base_revision),fig,roomSizes,
      make("p","Both West walk doors, the exterior and open court stay fixed."),save,cancel);
    westMoveResult.hidden=false;
    westMoveSay("Preview ready. Nothing was saved.");
  }catch(error){if(current())westMoveSay(error.message);}
  finally{if(current()){westMovePending=false;syncWestDivider();}}
});
const dividerEdit=$("five-room-divider"), dividerForm=$("five-room-divider-form");
const dividerInput=$("five-room-divider-instruction"), dividerResult=$("five-room-divider-result");
const dividerMsg=$("five-room-divider-status"), dividerPreviewButton=$("five-room-divider-preview");
let dividerSerial=0, dividerPending=false, dividerApproval=null, dividerQuestion=null;
const dividerRoute=id=>`/api/projects/${id}/five-room-divider/propose`;
function discardDividerQuestion(question){
  if(!question)return;
  send(dividerRoute(question.active.id),{cancel_clarification:question.token}).catch(()=>{});
}
window.addEventListener("pagehide",()=>{
  if(!dividerQuestion)return;
  const {active,token}=dividerQuestion;dividerQuestion=null;
  fetch(dividerRoute(active.id),{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({cancel_clarification:token}),keepalive:true}).catch(()=>{});
});
function dividerSay(text){dividerMsg.textContent=text;dividerMsg.hidden=!text;}
function resetDivider(clear=false){
  dividerSerial++;dividerPending=false;dividerApproval=null;
  const outstanding=dividerQuestion;dividerQuestion=null;
  discardDividerQuestion(outstanding);
  dividerResult.replaceChildren();dividerResult.hidden=true;dividerSay("");
  if(clear){dividerInput.value="";dividerEdit.open=false;}
}
function syncDividerEdit(){
  dividerEdit.hidden=!savedNorthSplit()||isHistorical(project)||project.project_features?.north_divider_review!==true;
  dividerInput.disabled=busy||dividerEdit.hidden;
  dividerPreviewButton.hidden=Boolean(dividerQuestion);
  dividerPreviewButton.disabled=busy||dividerPending||dividerEdit.hidden;
  for(const field of dividerResult.querySelectorAll("button,input"))field.disabled=busy||dividerPending||dividerEdit.hidden;
}
function loadDividerEdit(doc){
  resetDivider(true);
  syncDividerEdit();
  const limitNotice=$("five-room-divider-limit");
  const cap=doc.project_features?.north_divider_moves_limit;
  const remaining=doc.project_features?.north_divider_moves_remaining;
  const hasCount=savedNorthSplit()&&!isHistorical(project)&&Number.isInteger(cap)&&cap>0&&Number.isInteger(remaining)&&remaining>=0&&remaining<=cap;
  limitNotice.hidden=!hasCount;
  limitNotice.textContent=hasCount?(remaining===0
    ?"North divider move limit reached ("+cap+" saved moves). History and exports are still available."
    :remaining+" of "+cap+" North divider moves remaining. Review and save each move separately."):"";
  if(dividerEdit.hidden)return;
  const [west,east]=doc.model.rooms.slice(-2).map(room=>room.name);
  const example='Shift the divider between "'+west+'" and "'+east+'" by 300 mm east.';
  dividerInput.placeholder=example;
  $("five-room-divider-guide").textContent="Name "+west+" and "+east+
    " and give the distance, units and east or west. The doors, exterior and open court stay fixed.";
}
function dividerPreviewFigure(review,model){
  const ns="http://www.w3.org/2000/svg";
  const [x,y,X,Y]=model.walls.reduce(([a,b,c,d],wall)=>[
    Math.min(a,wall.rect_mm[0]),Math.min(b,wall.rect_mm[1]),Math.max(c,wall.rect_mm[2]),Math.max(d,wall.rect_mm[3])
  ],[Infinity,Infinity,-Infinity,-Infinity]);
  function node(tag,attrs){
    const n=document.createElementNS(ns,tag);
    Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,v));
    return n;
  }
  const svg=node("svg",{viewBox:[x-275,-Y-275,X-x+550,Y-y+550].join(" "),role:"img",
    "aria-label":"Native cut at plus 1000 millimetres. Green divider has moved; both openings still connect to the covered walk."});
  const rect=(r,fill)=>svg.append(node("rect",{x:r[0],y:-r[3],width:r[2]-r[0],height:r[3]-r[1],fill}));
  rect(review.court.rect_mm,"#e7edf6");
  review.rooms.forEach(r=>rect(r.rect_mm,"#dceade"));
  const prior=model.walls.find(w=>w.id==="room_divider_north_split").rect_mm;
  svg.append(node("rect",{x:prior[0],y:-prior[3],width:prior[2]-prior[0],height:prior[3]-prior[1],
    fill:"#88a49c","fill-opacity":"0.65"}));
  const layers=new Map();
  for(const path of review.section.paths){
    const d="M"+path.points_mm.map(([a,b])=>a+","+(-b)).join("L")+"Z";
    layers.set(path.layer,(layers.get(path.layer)||"")+d);
  }
  for(const [id,d] of layers)svg.append(node("path",{d,fill:id==="room_divider_north_split"?"#007854":"#273743","fill-rule":"evenodd"}));
  function label(r,text){
    const n=node("text",{x:(r[0]+r[2])/2,y:-(r[1]+r[3])/2,"font-size":600,
      "text-anchor":"middle",fill:"#24333e"});
    n.textContent=text;svg.append(n);
  }
  review.rooms.forEach((r,i)=>label(r.rect_mm,String(i+1)));
  label(review.court.rect_mm,"Open court");
  const figure=document.createElement("figure"), cap=document.createElement("figcaption");
  cap.textContent="Native plan cut at +1,000 mm · dark green: proposed divider · pale line: current revision position";
  figure.append(svg,cap);return figure;
}
function showDividerProposal(review,proposal,custom=null){
  const html=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;return n;};
  const heading=html("strong","Unsaved divider move · from R"+review.base_revision);
  const direction=review.operation.delta_mm>0?"east":"west";
  const summary=html("p","Move the North divider "+Math.abs(review.operation.delta_mm)+" mm "+direction+
    ". Both doors, the exterior and the open court stay fixed.");
  const list=document.createElement("ul");
  const fmt=new Intl.NumberFormat(undefined,{maximumFractionDigits:6});
  for(const [i,room] of review.rooms.entries()){
    const prior=review.prior_rooms.find(r=>r.id===room.id);
    const widths=custom?.widthGoal?[prior,room].map(r=>r.rect_mm[2]-r.rect_mm[0]):null;
    const clear=widths?fmt.format(widths[0])+" → "+fmt.format(widths[1])+" mm clear east–west · ":"";
    list.append(html("li",(i+1)+" · "+room.name+" · "+clear+
      fmt.format(prior.area_mm2/1000000)+" → "+fmt.format(room.area_mm2/1000000)+" m²"));
  }
  const row=document.createElement("div");row.className="chat-review";
  const save=html("button","Save divider move"), cancel=html("button","Cancel");
  save.type=cancel.type="button";save.className="primary";save.id="five-room-divider-save";cancel.id="five-room-divider-cancel";
  save.addEventListener("click",()=>custom?custom.save():applyDividerProposal(proposal));
  cancel.addEventListener("click",custom?custom.cancel:()=>{resetDivider();syncDividerEdit();dividerSay("Preview discarded. Nothing was saved.");dividerPreviewButton.focus();});
  row.append(save,cancel);
  const target=custom?.targetLabel?[html("p",custom.targetLabel)]:[];
  (custom?.target||dividerResult).replaceChildren(heading,...target,summary,dividerPreviewFigure(review,proposal.active.model),list,
    html("p","Saving adds one revision. Earlier plans and exports stay in History."),row);
  (custom?.target||dividerResult).hidden=false;
}
function acceptDividerPreview(review,active,serial){
  if(review.kind==="unsupported"){dividerSay(review.reason);return;}
  if(review.kind!=="five_room_divider_preview"||review.committed!==false||
     review.project_id!==active.id||review.base_revision!==active.revision||
     !/^[0-9a-f]{64}$/.test(review.review_token))throw Error("The review no longer matches this saved revision.");
  const proposal={active,serial,body:{operation:review.operation,review_token:review.review_token}};
  dividerApproval=proposal;showDividerProposal(review,proposal);
  dividerSay("Preview ready. Nothing was saved.");
}
function showDividerQuestion(review,active,serial){
  if(review.committed!==false||review.project_id!==active.id||review.revision!==active.revision||
     review.required?.length!==1||!["unit","direction"].includes(review.required[0]))
    throw Error("The question no longer matches this saved revision.");
  const unit=review.required[0]==="unit";
  const question={active,serial,token:review.clarification_token};
  dividerQuestion=question;
  const form=document.createElement("form"), label=document.createElement("label"),
    input=document.createElement("input"), row=document.createElement("div"),
    next=document.createElement("button"), cancel=document.createElement("button");
  form.id="five-room-divider-question";input.id="five-room-divider-answer";label.htmlFor=input.id;
  label.textContent=unit?"What distance unit did you mean?":"Which way should the divider move?";
  input.placeholder=unit?"mm, cm, m or in":"East or west";
  input.maxLength=24;input.required=true;input.autocomplete="off";
  row.className="chat-review";
  next.type="submit";next.textContent="Preview divider move";next.id="five-room-divider-answer-preview";
  cancel.type="button";cancel.textContent="Cancel";cancel.id="five-room-divider-question-cancel";
  cancel.addEventListener("click",()=>{resetDivider();syncDividerEdit();dividerSay("Question canceled. Nothing was saved.");dividerPreviewButton.focus();});
  form.addEventListener("submit",async event=>{
    event.preventDefault();
    if(busy||dividerPending||dividerEdit.hidden||!dividerEdit.open||dividerQuestion!==question||
       project!==active||serial!==dividerSerial)return;
    dividerQuestion=null;dividerPending=true;dividerResult.replaceChildren();dividerResult.hidden=true;syncDividerEdit();
    const current=()=>serial===dividerSerial&&active===project&&!dividerEdit.hidden&&dividerEdit.open;
    dividerSay("Checking the answered move against this revision…");
    try{
      const answer=await send(dividerRoute(active.id),{clarification_token:question.token,answer:input.value});
      if(current())acceptDividerPreview(answer,active,serial);
    }catch(error){if(current())dividerSay(error.message);}
    finally{if(current()){dividerPending=false;syncDividerEdit();}}
  });
  row.append(next,cancel);form.append(label,input,row);dividerResult.replaceChildren(form);dividerResult.hidden=false;
  input.focus();
}
dividerInput.addEventListener("input",()=>{resetDivider();syncDividerEdit();});
dividerEdit.addEventListener("toggle",()=>{if(!dividerEdit.open){resetDivider();syncDividerEdit();}});
dividerForm.addEventListener("submit",async event=>{
  event.preventDefault();
  if(busy||dividerPending||dividerEdit.hidden||!dividerEdit.open)return;
  resetDivider();dividerPending=true;syncDividerEdit();
  const serial=dividerSerial, active=project;
  const current=()=>serial===dividerSerial&&active===project&&!dividerEdit.hidden&&dividerEdit.open;
  dividerSay("Checking this divider, the two rooms and their door clearances…");
  try{
    const review=await send(dividerRoute(active.id),{instruction:dividerInput.value});
    if(!current()){
      if(/^[0-9a-f]{48}$/.test(review.clarification_token))discardDividerQuestion({active,token:review.clarification_token});
      return;
    }
    if(review.kind==="clarification"){
      dividerSay("Add the missing "+review.required.join(", ")+". Nothing was changed.");
      if(/^[0-9a-f]{48}$/.test(review.clarification_token)){
        if(review.project_id!==active.id||review.revision!==active.revision){
          discardDividerQuestion({active,token:review.clarification_token});
          throw Error("The question no longer matches this saved revision.");
        }
        showDividerQuestion(review,active,serial);
      }
      return;
    }
    acceptDividerPreview(review,active,serial);
  }catch(error){if(current())dividerSay(error.message);}
  finally{if(current()){dividerPending=false;syncDividerEdit();}}
});
async function applyDividerProposal(proposal){
  if(busy||dividerEdit.hidden||!dividerEdit.open||proposal!==dividerApproval||
     proposal.active!==project||proposal.serial!==dividerSerial)return;
  dividerApproval=null;setBusy(true);dividerSay("Saving the divider move and checking the native STEP…");
  try{
    const next=await send(route("/five-room-divider/apply"),proposal.body);
    if(!savedNorthSplit(next)||next.id!==proposal.active.id||next.revision!==proposal.active.revision+1||
       next.operation?.type!=="courtyard_north_divider_move")throw Error("The result could not be verified. Reopen the latest project.");
    await load(next);
    status("Saved the divider move. Both doors and the exterior stayed fixed.");
  }catch(error){resetDivider();dividerSay(error.message);}
  finally{setBusy(false);}
}

const northDoorPanel=$("five-room-door"), northDoorForm=$("five-room-door-form");
const northDoorChoice=$("five-room-door-opening"), northDoorDistance=$("five-room-door-distance");
const northDoorDirection=$("five-room-door-direction"), northDoorPreview=$("five-room-door-preview");
const northDoorResult=$("five-room-door-result"), northDoorMsg=$("five-room-door-status");
const northDoorOptions={portal_north_west:"West",portal_north_east:"East"};
let northDoorSerial=0,northDoorPending=false,northDoorApproval=null;
const northDoorType="courtyard_north_walk_door_move";
const doorIsStation=p=>Array.isArray(p?.station_mm)&&p.station_mm.length===2&&
  p.station_mm.every(Number.isFinite)&&p.station_mm[0]<p.station_mm[1];
const northDoorCenter=p=>(p.station_mm[0]+p.station_mm[1])/2;
const northDoorWidth=p=>p.station_mm[1]-p.station_mm[0];
const northDoorNumber=new Intl.NumberFormat(undefined,{maximumFractionDigits:6});
function northDoorPort(view,id){
  return view?.model?.portals?.find(p=>p.id===id&&p.host==="walk_wall_north"&&p.axis==="x"&&doorIsStation(p));
}
function northDoorLabel(view,id){
  const p=northDoorPort(view,id);
  const room=view.model.rooms.find(r=>p?.nodes?.[0]===r.id);
  return (room?room.name+" · ":"")+"North walk, "+northDoorOptions[id].toLowerCase()+" doorway";
}
function northDoorSay(text){northDoorMsg.textContent=text;northDoorMsg.hidden=!text;}
function resetNorthDoor(clear=false){
  northDoorSerial++;northDoorPending=false;northDoorApproval=null;
  northDoorResult.replaceChildren();northDoorResult.hidden=true;northDoorSay("");
  if(clear){northDoorForm.reset();northDoorPanel.open=false;}
}
function northDoorInfo(){
  const p=northDoorPort(project,northDoorChoice.value),hint=$("five-room-door-opening-info");
  hint.textContent=p?"Current center: X "+northDoorNumber.format(northDoorCenter(p))+
    " mm · clear width "+northDoorNumber.format(northDoorWidth(p))+" mm.":"Choose the actual opening to move.";
}
function syncNorthDoor(){
  const eligible=savedNorthSplit()&&!isHistorical(project)&&!snapshotReview&&
    project.project_features?.north_walk_door_review===true&&
    project.project_features.north_walk_door_moves_remaining===1&&
    Object.keys(northDoorOptions).every(id=>northDoorPort(project,id));
  northDoorPanel.hidden=!eligible;
  $("five-room-door-fields").disabled=busy||northDoorPanel.hidden;
  northDoorPreview.disabled=busy||northDoorPending||northDoorPanel.hidden;
  for(const button of northDoorResult.querySelectorAll("button"))
    button.disabled=busy||northDoorPending||northDoorPanel.hidden;
}
function loadNorthDoor(view){
  resetNorthDoor(true);
  northDoorChoice.replaceChildren(new Option("Choose an opening",""));
  if(savedNorthSplit(view)){
    for(const id of Object.keys(northDoorOptions))if(northDoorPort(view,id)){
      northDoorChoice.append(new Option(northDoorLabel(view,id),id));
    }
  }
  northDoorInfo();syncNorthDoor();
}
function northDoorFigure(review,view,opening){
  const ns="http://www.w3.org/2000/svg";
  const geom=view.model, host=geom.walls.find(w=>w.id==="walk_wall_north");
  const original=review.prior_door, proposed=review.door;
  if(!host||!Array.isArray(review.section?.paths)||review.section.plane?.axis!=="z"||
     review.section.plane.coordinate_mm!==1000)throw Error("This review does not contain the verified native doorway plan.");
  const west=geom.rooms.find(r=>r.id==="room_north_west"),east=geom.rooms.find(r=>r.id==="room_north_east");
  if(!west||!east)throw Error("The saved North room layout no longer matches.");
  const node=(tag,attrs)=>{
    const el=document.createElementNS(ns,tag);
    for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
    return el;
  };
  const left=west.rect_mm[0],right=east.rect_mm[2],top=Math.max(west.rect_mm[3],east.rect_mm[3]);
  const lower=host.rect_mm[1]-1200;
  const svg=node("svg",{viewBox:[left-250,-top-280,right-left+500,top-lower+540].join(" "),
    role:"img","aria-label":"Native North walk plan at +1,000 mm. West and East identify the two doorways along the North walk. Dashed outline is the old opening and blue is the proposed opening."});
  const box=(r,attr)=>svg.append(node("rect",{x:r[0],y:-r[3],width:r[2]-r[0],height:r[3]-r[1],...attr}));
  for(const r of [west,east])box(r.rect_mm,{fill:"#e4ede5"});
  const band=geom.circulation?.bands?.find(b=>b.id==="walk_north");
  if(band)box(band.rect_mm,{fill:"#f7edd5"});
  const layers=new Map();
  for(const path of review.section.paths){
    if(!Array.isArray(path.points_mm)||path.points_mm.length<4||
       !path.points_mm.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)))
      throw Error("The returned native plan is incomplete.");
    const d="M"+path.points_mm.map(([x,y])=>x+","+(-y)).join("L")+"Z";
    layers.set(path.layer,(layers.get(path.layer)||"")+d);
  }
  if(!layers.has("walk_wall_north"))throw Error("The returned native plan has no verified North host.");
  for(const [id,d] of layers)svg.append(node("path",{d,fill:id==="walk_wall_north"?"#314654":"#53616a","fill-rule":"evenodd"}));
  const y=host.rect_mm[1],Y=host.rect_mm[3];
  const markerBox=(p,attr)=>box([p.station_mm[0],y-38,p.station_mm[1],Y+38],attr);
  markerBox(proposed,{fill:"#59b6da","fill-opacity":.72,stroke:"#005e86","stroke-width":48});
  markerBox(original,{fill:"none",stroke:"#76501b","stroke-width":42,"stroke-dasharray":"94 64"});
  const label=(x,y,value,attrs={})=>{
    const t=node("text",{x,y:-y,"text-anchor":"middle","font-size":490,"font-weight":650,fill:"#223643",...attrs});
    t.textContent=value;svg.append(t);
  };
  label((west.rect_mm[0]+west.rect_mm[2])/2,Y+800,"West room");
  label((east.rect_mm[0]+east.rect_mm[2])/2,Y+800,"East room");
  for(const id of Object.keys(northDoorOptions)){
    const selected=id===opening,p=selected?proposed:northDoorPort(view,id);
    const x=northDoorCenter(p);
    svg.append(node("line",{x1:x,x2:x,y1:-y+75,y2:-y+290,stroke:selected?"#005e86":"#596a76","stroke-width":35}));
    label(x,y-775,northDoorOptions[id],{fill:selected?"#005e86":"#445560"});
  }
  const figure=document.createElement("figure"),caption=document.createElement("figcaption");
  caption.textContent="Native North plan cut, +1,000 mm. Dashed amber: current opening. Solid blue: proposed opening.";
  figure.append(svg,caption);return figure;
}
function exactNorthDoorReview(review,active,operation){
  const got=review.operation,original=northDoorPort(active,operation.opening);
  const same=["type","base_revision","opening","delta_mm"].every(k=>got?.[k]===operation[k]);
  const old=review.prior_door,next=review.door;
  const stationSame=(p,q)=>doorIsStation(p)&&doorIsStation(q)&&p.station_mm.every((v,i)=>q.station_mm[i]===v);
  const samePortal=(p)=>p?.id===original.id&&p.host===original.host&&p.axis===original.axis&&
    p.height_mm===original.height_mm&&p.base_mm===original.base_mm&&
    Array.isArray(p.nodes)&&p.nodes.join("|")===original.nodes.join("|");
  return review.kind==="five_room_door_preview"&&review.committed===false&&review.project_id===active.id&&
    review.base_revision===active.revision&&same&&samePortal(old)&&samePortal(next)&&stationSame(old,original)&&
    doorIsStation(next)&&next.station_mm.every((v,i)=>v===old.station_mm[i]+operation.delta_mm)&&
    Array.isArray(review.changed_layers)&&review.changed_layers.length===1&&review.changed_layers[0]==="walk_wall_north"&&
    /^[0-9a-f]{64}$/.test(review.review_token);
}
function showNorthDoor(review,proposal,custom=null){
  const el=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;return n;};
  const operation=proposal.body.operation;
  const old=review.prior_door,proposed=review.door;
  const direction=operation.delta_mm>0?"east":"west";
  const heading=el("strong","Unsaved doorway move · from R"+review.base_revision);
  const summary=el("p",northDoorLabel(proposal.active,operation.opening)+" · "+Math.abs(operation.delta_mm)+" mm "+direction+
    ". Center X "+northDoorNumber.format(northDoorCenter(old))+" → "+northDoorNumber.format(northDoorCenter(proposed))+" mm.");
  const note=el("p","The clear opening stays "+northDoorNumber.format(northDoorWidth(proposed))+
    " × "+northDoorNumber.format(proposed.height_mm)+" mm. The other doorway, divider, exterior and open court stay fixed.");
  const controls=document.createElement("div");controls.className="chat-review";
  const save=el("button","Save doorway move"),cancel=el("button","Cancel");
  save.type=cancel.type="button";save.className="primary";save.id="five-room-door-save";cancel.id="five-room-door-cancel";
  save.addEventListener("click",()=>custom?custom.save():applyNorthDoor(proposal));
  cancel.addEventListener("click",custom?custom.cancel:()=>{
    resetNorthDoor();syncNorthDoor();northDoorSay("Preview discarded. Nothing was saved.");northDoorPreview.focus();
  });
  controls.append(save,cancel);
  (custom?.target||northDoorResult).replaceChildren(heading,summary,northDoorFigure(review,proposal.active,operation.opening),note,
    el("p","Saving adds one revision. Earlier plans remain available in History."),controls);
  (custom?.target||northDoorResult).hidden=false;
}
northDoorForm.addEventListener("input",()=>{resetNorthDoor();northDoorInfo();syncNorthDoor();});
northDoorPanel.addEventListener("toggle",()=>{if(!northDoorPanel.open){resetNorthDoor();syncNorthDoor();}});
northDoorForm.addEventListener("submit",async event=>{
  event.preventDefault();
  if(busy||northDoorPanel.hidden||!northDoorPanel.open||northDoorPending)return;
  resetNorthDoor();
  const active=project,serial=northDoorSerial,opening=northDoorChoice.value,direction=northDoorDirection.value;
  const raw=northDoorDistance.value;
  if(!/^[0-9]{1,5}$/.test(raw)||Number(raw)<1||Number(raw)>30000||
     !northDoorPort(active,opening)||!["east","west"].includes(direction)){
    northDoorSay("Choose the opening, enter a positive whole-mm distance, and pick east or west.");return;
  }
  const operation={type:northDoorType,base_revision:active.revision,opening,delta_mm:Number(raw)*(direction==="east"?1:-1)};
  northDoorPending=true;syncNorthDoor();northDoorSay("Checking the exact doorway move…");
  const current=()=>active===project&&serial===northDoorSerial&&northDoorPanel.open&&!northDoorPanel.hidden;
  try{
    const review=await send(route("/five-room-door/propose"),{operation});
    if(!current())return;
    if(!exactNorthDoorReview(review,active,operation))throw Error("This doorway review no longer matches the selected move and revision.");
    const proposal={active,serial,body:{operation,review_token:review.review_token}};
    showNorthDoor(review,proposal);northDoorApproval=proposal;
    northDoorSay("Preview ready. Nothing was saved.");
  }catch(error){if(current())northDoorSay(error.message);}
  finally{if(current()){northDoorPending=false;syncNorthDoor();}}
});
async function applyNorthDoor(proposal){
  if(busy||northDoorPending||!northDoorPanel.open||northDoorPanel.hidden||
    northDoorApproval!==proposal||proposal.active!==project||proposal.serial!==northDoorSerial)return;
  northDoorApproval=null;setBusy(true);northDoorSay("Saving the doorway move and checking the native STEP…");
  try{
    const next=await send(route("/five-room-door/apply"),proposal.body);
    const op=proposal.body.operation, changed=next.operation;
    if(!savedNorthSplit(next)||next.id!==proposal.active.id||next.revision!==proposal.active.revision+1||
       !["type","base_revision","opening","delta_mm"].every(k=>changed?.[k]===op[k]))
      throw Error("The save result could not be verified. Reopen the latest project.");
    await load(next);
    status("Saved the North walk doorway move. The other doorway and exterior stayed fixed.");
  }catch(error){resetNorthDoor();northDoorSay(error.message);}
  finally{setBusy(false);}
}

const openingPicker=$("opening-picker"), pickerTarget=$("opening-picker-target");
const pickerDistance=$("opening-picker-distance"), pickerDirection=$("opening-picker-direction");
const pickerInsert=$("opening-picker-insert"), pickerInfo=$("opening-picker-target-info");
const pickerMessage=$("opening-picker-status");
const pickerMM=new Intl.NumberFormat(undefined,{maximumFractionDigits:6});
const pickerDirections={x:["east","west"],y:["north","south"]};
const markPattern=/^[DW][0-9]{1,4}$/;
const pickerTitle=s=>s[0].toUpperCase()+s.slice(1);
let openingPickerSource=null;

function openingPickerSay(text){
  pickerMessage.textContent=text;pickerMessage.hidden=!text;
}

function getOpeningChoices(view){
  if(!view?.model||courtyardGraph(view)||!Array.isArray(view.model.openings))return [];
  const doors=[];
  for(const o of view.model.openings){
    if(typeof o?.id!=="string"||!markPattern.test(o.id)||!WALLS.includes(o.wall)||
      !Number.isFinite(o.center)||!Number.isFinite(o.width))continue;
    doors.push({id:o.id,noun:o.id.startsWith("D")?"door":"window",host:pickerTitle(o.wall)+" wall",
      axis:["south","north"].includes(o.wall)?"x":"y",center:o.center,width:o.width,exterior:true});
  }
  for(const p of (Array.isArray(view.model.partitions)?view.model.partitions:[])){
    const d=p?.doorway;
    if(typeof p?.id!=="string"||!/^P[0-9]{1,4}$/.test(p.id)||!["x","y"].includes(p.axis)||
      typeof d?.id!=="string"||!/^D[0-9]{1,4}$/.test(d.id)||!Number.isFinite(d.center)||
      !Number.isFinite(d.width))continue;
    doors.push({id:d.id,noun:"doorway",host:"Interior · partition "+p.id,partitionId:p.id,axis:p.axis,center:d.center,
      width:d.width,exterior:false});
  }
  const byMark=new Map();
  // A mark is usable only when it unambiguously identifies one opening.
  for(const row of doors)byMark.set(row.id,byMark.has(row.id)?null:row);
  return [...byMark.values()].filter(Boolean).sort((a,b)=>Number(b.exterior)-Number(a.exterior)||
    a.host.localeCompare(b.host)||a.center-b.center||a.id.localeCompare(b.id));
}

function loadOpeningPicker(view){
  const choices=getOpeningChoices(view);
  openingPickerSource={pid:view.id,revision:view.revision,rows:new Map(choices.map(row=>[row.id,row]))};
  openingPicker.hidden=!choices.length;
  openingPicker.open=false;
  pickerTarget.replaceChildren(new Option("Choose a door or window",""),...choices.map(row=>{
    const option=new Option(`${row.host} · ${row.noun} · ${pickerMM.format(row.center)} mm ${pickerDirections[row.axis][0]} · ${row.id}`,row.id);
    option.disabled=row.exterior&&view.policy?.exterior_locked===true;
    return option;
  }));
  pickerTarget.value="";
  pickerDirection.replaceChildren(new Option("Choose a direction",""));
  pickerDistance.value="";
  openingPickerSay("");
  syncOpeningPicker();
}

function samePickerSource(){
  return !!openingPickerSource&&openingPickerSource.pid===project?.id&&openingPickerSource.revision===project?.revision;
}
function pickerRow(){return samePickerSource()?openingPickerSource.rows.get(pickerTarget.value):null;}
function pickerOpenForUse(){return samePickerSource()&&!busy&&!chatNeedsReload()&&!snapshotReview&&!isHistorical(project)&&!courtyardGraph();}
function pickerEditable(row){return !!row&&(!row.exterior||project.policy?.exterior_locked!==true);}
// Selected doorway writes: reuse the signed named parser, never guess a target.
const selectedDoorReference=/\bthis\s+door(?:way)?\b/i;
const selectedDoorGrammar=/^(?:(?:can|could|would) +you +)?(?:please +)?(?:move|shift) +this +door(?:way)? +(?:by +)?([0-9]{1,6}(?:\.[0-9]{1,6})?) *(mm|cm|m) +(?:to +the +)?(east|west|north|south)[.?]?$/i;
const selectedDoorCenterGrammar=/^(?:(?:can|could|would) +you +)?(?:please +)?(?:cent(?:er|re) +this +door(?:way)?|(?:put|place|move) +this +door(?:way)? +(?:in|at|to) +the +(?:middle|cent(?:er|re)) +of +its +(?:divider|partition))[.?]?$/i;
function exactSelectedDoor(view,source,mark){
  if(!view||!source||view.id!==source.pid||view.revision!==source.revision||isHistorical(view))return null;
  const row=source.rows.get(mark);
  if(!row||row.exterior||row.noun!=="doorway"||!/^D[0-9]{1,4}$/.test(row.id)||
     !/^P[0-9]{1,4}$/.test(row.partitionId)||!["x","y"].includes(row.axis))return null;
  const current=getOpeningChoices(view).find(d=>d.id===mark);
  if(!current||current.exterior||current.partitionId!==row.partitionId||current.axis!==row.axis||
    current.center!==row.center||current.width!==row.width||
    view.policy?.layer_locks?.some(lock=>lock.kind==="layer"&&lock.id==="partition_"+row.partitionId.toLowerCase()))return null;
  return row;
}
function resolveSelectedDoor(raw,view,source,mark){
  if(!selectedDoorReference.test(raw))return null;
  const row=exactSelectedDoor(view,source,mark);
  if(!row)throw Error("Choose an available interior doorway in Pick an opening for this saved revision.");
  const line=raw.length<=200&&!/[\r\n\t]/.test(raw)?raw.trim():"";
  if(selectedDoorCenterGrammar.test(line))
    return {opening:row.id,partitionId:row.partitionId,kind:"center",instruction:`Center ${row.id}`};
  const match=selectedDoorGrammar.exec(line);
  if(!match||Number(match[1])<=0)throw Error("Use one distance and compass direction, like Move this door 50 mm west, or ask to Center this door.");
  const direction=match[3].toLowerCase();
  if(!pickerDirections[row.axis].includes(direction))throw Error("Move this doorway along its partition: "+pickerDirections[row.axis].join(" or ")+".");
  return {opening:row.id,partitionId:row.partitionId,kind:"move",instruction:`Move doorway ${row.id} ${match[1]} ${match[2].toLowerCase()} ${direction}`};
}
$("selected-chat-door-clear").addEventListener("click",()=>{
  if(!pickerOpenForUse())return;
  pickerTarget.value="";
  pickerTarget.dispatchEvent(new Event("change"));
  $("instruction").focus();
});
// End selected doorway writes.
function pickerAmount(){
  const value=pickerDistance.value.trim();
  return /^[0-9]{1,6}(?:\.[0-9]{1,6})?$/.test(value)&&Number(value)>0?value:null;
}
function syncOpeningPicker(){
  const editable=pickerOpenForUse(), selected=pickerRow();
  const anchor=exactSelectedDoor(project,openingPickerSource,pickerTarget.value);
  $("selected-chat-door").hidden=!anchor;
  $("selected-chat-door-clear").disabled=!editable;
  $("selected-chat-door-label").textContent=anchor?
    `Selected doorway ${anchor.id} · partition ${anchor.partitionId} · R${project.revision}`:"";
  const rows=samePickerSource()?[...openingPickerSource.rows.values()]:[];
  const any=rows.some(pickerEditable);
  for(const item of pickerTarget.options)item.disabled=Boolean(item.value&&!pickerEditable(openingPickerSource?.rows.get(item.value)));
  pickerTarget.disabled=!editable||!any;
  pickerDirection.disabled=pickerDistance.disabled=!editable||!pickerEditable(selected);
  const canInsert=editable&&pickerEditable(selected)&&pickerAmount()&&pickerDirections[selected.axis].includes(pickerDirection.value);
  pickerInsert.disabled=!canInsert;
  pickerInsert.textContent=$("instruction").value.trim()?"Replace draft in chat":"Put instruction in chat";
  pickerInfo.textContent=!samePickerSource()?"":isHistorical(project)?"Archived revision. Return to latest to draft an edit.":
    !any&&rows.length?"Exterior openings are locked. There are no available interior doorways.":
    selected&&pickerEditable(selected)?
      `${pickerTitle(selected.noun)} ${selected.id} · ${selected.host} · width ${pickerMM.format(selected.width)} mm. Center measured from the exterior southwest corner.`:
      project?.policy?.exterior_locked?"Exterior openings are locked. Choose an interior doorway.":"";
}
pickerTarget.addEventListener("change",()=>{
  if(selectedDoorReference.test($("instruction").value)||reviewedChat?.selectedDoor){
    clearChatProposal();chatSay("");
  }
  const selected=pickerRow();
  const choices=selected&&pickerEditable(selected)?pickerDirections[selected.axis]:[];
  pickerDirection.replaceChildren(new Option("Choose a direction",""),...choices.map(d=>new Option(pickerTitle(d),d)));
  pickerDistance.value="";
  openingPickerSay("");
  syncOpeningPicker();
});
for(const field of [pickerDirection,pickerDistance])field.addEventListener("input",syncOpeningPicker);
$("opening-picker-form").addEventListener("submit",event=>{
  event.preventDefault();
  const row=pickerRow(), amount=pickerAmount(), direction=pickerDirection.value;
  if(!pickerOpenForUse()||!pickerEditable(row)||!amount||!pickerDirections[row.axis].includes(direction))return;
  // Text only. No submit/preview, token, API request, or geometry mutation.
  const instruction=$("instruction");
  instruction.value=`Move the ${row.noun} ${row.id} ${amount} mm ${direction}`;
  instruction.dispatchEvent(new Event("input",{bubbles:true}));
  openingPicker.open=false;
  openingPickerSay("Draft added. Check it in chat, then choose Preview. Nothing has changed.");
  instruction.focus();
});

function chatSay(message,error=false){
  if(chatNeedsReload())return;
  const box=$("chat-status");
  const file=$("chat-drawing-set");
  $("chat-drawing-actions").hidden=true;file.removeAttribute("href");
  box.hidden=!message;box.textContent=message;
  box.dataset.error=String(error);
  $("chat-latest").hidden=!(error&&message.includes("Current revision has changed"));
}
async function refreshChat(view){
  const token=++chatSerial, list=$("chat-turns"), context=$("chat-context");
  list.replaceChildren();list.hidden=true;context.textContent="";
  if(savedSixRoom(view)){
    context.textContent="Use History to view earlier revisions.";
    return;
  }
  if(isHistorical(view)){
    context.textContent="This version is read-only. Return to latest to continue the chat.";
    return;
  }
  try{
    const chat=await request(route("/chat"));
    if(token!==chatSerial||project?.id!==view.id||project?.revision!==view.revision)return;
    if(chat.current_revision!==view.revision){
      chatSay("Current revision has changed. Load the latest version before editing.",true);
      return;
    }
    savedChangeSummaries=new Map((chat.turns||[]).map(turn=>[turn.revision,turn.summary]));
    for(const detail of document.querySelectorAll("[data-history-summary]")){
      const summary=savedChangeSummaries.get(Number(detail.dataset.historySummary));
      if(summary)detail.textContent=summary;
    }
    const rows=(chat.turns||[]).slice(-6);
    for(const turn of rows){
      const li=document.createElement("li"), text=document.createElement("span"), meta=document.createElement("small");
      text.textContent=turn.summary;
      meta.textContent="Saved · Revision "+turn.revision;
      li.append(text,meta);list.append(li);
    }
    list.hidden=!rows.length;
    list.scrollTop=list.scrollHeight;
    const name=chat.context?.opening||chat.context?.target||chat.context?.id;
    const group=chat.context?.kind==="window_group"?chat.context:null;
    const courtGroup=chat.context?.kind==="courtyard_window_group"&&chat.context.source_revision===view.revision?chat.context:null;
    const sameWall=courtGroup&&courtyardWindowPairs(view).find(pair=>pair.host===courtGroup.host&&pair.side===courtGroup.wall);
    if(sameWall&&Array.isArray(courtGroup.openings)&&courtGroup.openings.length===2&&
      sameWall.windows.every(w=>courtGroup.openings.includes(w.id)&&w.axis===courtGroup.axis)){
      context.textContent=`“Them” means ${courtGroup.openings.join(" and ")} on the ${courtGroup.wall} wall.`;
      if(!project.policy?.exterior_locked)$("composer-example").textContent=`Try “Move them another 50 mm ${courtGroup.axis==="x"?"east":"north"}”`;
      return;
    }
    if((chat.turns||[]).some(r=>r.revision===7&&r.operation?.type==="v4_door_center")){
      const supported=chat.complete&&chat.turns.every(r=>r.revision<=7||
        ["v4_door_offset","v4_door_recenter","design_context_update"].includes(r.operation?.type));
      context.textContent=view.revision>=15?"Reviewed doorway chat stops at revision 15. Other tools are unaffected.":
        !supported?"Doorway chat needs uninterrupted reviewed door or brief edits after revision 7. Other tools are unaffected.":
        (name?`“It” means ${name}. `:"Name one interior door. ")+"Doorway follow-ups through revision 15, including brief edits.";
      return;
    }
    context.textContent=courtyardCanEdit(view)?`Current entrance: ${view.model.input.entry_side}. Name the new side explicitly.`:
      group?`“Them” refers to the ${group.openings.length} windows on the ${group.wall} wall.`:
      name?`Continue with ${name}, or name a different opening.`:
      rows.length?"Name an opening or a group to start the next move.":"Saved changes will appear here.";
  }catch(e){
    if(token===chatSerial)context.textContent="Saved changes are temporarily unavailable.";
  }
}
function chatNeedsReload(){return !!project&&chatRecovery===project;}
function recoverChatSave(message){
  clearChatProposal();
  $("delta").value="";
  chatSay(message,true);
  status(message,true);
  $("chat-latest").hidden=false;
  chatRecovery=project;
}
async function commitReviewedChat(){
  if(busy||chatNeedsReload()||!project||!reviewedChat||isHistorical(project)||snapshotReview)return;
  const base=project,review=reviewedChat,serial=chatProposalSerial;
  const {id,revision,instruction,proposal_token}=review;
  if(review.selectedDoor){
    try{
      const fresh=resolveSelectedDoor($("instruction").value,base,openingPickerSource,pickerTarget.value);
      if($("instruction").value!==review.selectedDoorRaw||fresh?.instruction!==instruction||
         fresh?.opening!==review.selectedDoor.opening||fresh?.partitionId!==review.selectedDoor.partitionId)throw Error();
    }catch{clearChatProposal();chatSay("Preview the selected doorway again before saving.",true);return;}
  }
  if(id!==base.id||revision!==base.revision||!proposal_token){
    clearChatProposal();chatSay("Preview this change again before saving.",true);return;
  }
  const current=()=>epoch===busyEpoch&&project===base&&base.id===id&&base.revision===revision&&
    !isHistorical(base)&&reviewedChat===review&&serial===chatProposalSerial;
  const unknown="Save outcome unverified. Load latest and check History before retrying.";
  let saved=null;
  setBusy(true);const epoch=busyEpoch;chatSay("Saving this revision…");
  try{
    const res=await fetch(route("/chat/apply"),{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({revision,instruction,proposal_token})});
    const data=await res.json();
    if(!current())return;
    if(res.status===409||res.status===422){
      recoverChatSave(data?.error||"Change rejected. Load latest before retrying.");
      return;
    }
    if(res.status!==201||data?.id!==id||data.revision!==revision+1){
      recoverChatSave(unknown);return;
    }
    saved=data;
    await load(saved,current);
    if(epoch===busyEpoch&&project===saved)savedChatReceipt(base,saved);
  }catch{
    // Apply is a write; refreshing the mesh is a separate read. Never replay the write.
    if(current()||(saved&&epoch===busyEpoch&&project===saved)){
      recoverChatSave(saved?"Saved as revision "+saved.revision+". Preview didn’t load. Load latest.":unknown);
    }
  }finally{if(epoch===busyEpoch)setBusy(false);}
}
action("edit-form","Regenerating scoped geometry…",()=>{
  if(isHistorical(project))throw Error("Go back to the latest revision to edit.");
  return send(route("/edit"),{opening:$("opening").value,delta_mm:Number($("delta").value),revision:project.revision});
});
$("plan-form").addEventListener("submit",async e=>{
  e.preventDefault();if(busy||!project||isHistorical(project)||snapshotReview)return;
  if(chatNeedsReload())return;
  const raw=$("instruction").value;
  clearChatProposal();
  let picked=null;
  try{picked=resolveSelectedDoor(raw,project,openingPickerSource,pickerTarget.value);}
  catch(e){chatSay(e.message,true);return;}
  const instruction=picked?.instruction??raw;
  const requestId=chatProposalSerial, projectId=project.id, sourceRevision=project.revision;
  setBusy(true);chatSay("Checking this change…");
  try{
    const result=await send(route("/chat/propose"),{instruction,revision:sourceRevision});
    if(requestId!==chatProposalSerial||project?.id!==projectId||project?.revision!==sourceRevision)return;
    if(result.kind==="courtyard_entry_clarification"){
      showEntryClarification(result,requestId);
      chatSay("");
      status("Choose a wall to preview the entrance move. Nothing has changed.");
      return;
    }
    if(result.kind==="court_alternatives"){
      showCourtOptions(result,requestId);chatSay("");
      status("Court-width options are unsaved. Choose one to preview; nothing has changed.");
      return;
    }
    if(result.kind==="courtyard_room_link_clarification"){
      showRoomLinkChoice(result,requestId);chatSay("");
      status("Add the passage dimensions to preview it. Nothing has changed.");
      return;
    }
    if(result.kind==="revision_compare_answer"){
      showChatCompareAnswer(result,requestId);
      chatSay("");
      status("Compared the two saved revisions. No model change.");
      return;
    }
    if(result.kind==="interior_partition_options"){
      showInteriorPositionOptions(result,requestId);
      chatSay("");
      status("Compared unsaved interior positions. No project change.");
      return;
    }
    if(result.kind==="opening_move_clarification"){
      const {opening,required,allowed_directions:directions,summary}=result;
      if(result.id!==project.id||result.revision!==project.revision||result.committed!==false||
        ["operation","preview","proposal_token"].some(key=>Object.hasOwn(result,key))||
        typeof opening!=="string"||!(/^[DW][0-9]{1,4}$/).test(opening)||
        !Array.isArray(required)||!required.length||new Set(required).size!==required.length||
        required.some(key=>!["distance","unit","direction"].includes(key))||
        !Array.isArray(directions)||!["east,west","north,south"].includes(directions.join(","))||
        typeof summary!=="string"||!summary.trim())
        throw Error("This clarification no longer matches the saved version.");
      chatSay(summary);
      status("Add the missing details and preview again. No model change.");
      return;
    }
    if(result.kind==="opening_evidence"){
      if(result.id!==project.id||result.revision!==project.revision||result.committed!==false||
         typeof result.summary!=="string"||!result.summary.trim())
        throw Error("The opening evidence does not match this saved version.");
      chatSay(result.summary);
      status("Checked modeled apertures and connections. No model change.");
      return;
    }
    if(result.kind==="context_answer"){
      chatSay(result.summary);
      status("Read the current project brief. No model change.");
      return;
    }
    if(result.kind==="drawing_set"){
      if(result.id!==project.id||result.revision!==project.revision||result.committed!==false)
        throw Error("The drawing set no longer matches this saved version.");
      const uri=route("/export/drawing-set")+"?revision="+project.revision;
      if(result.artifact?.format!=="drawing-set"||result.artifact.url!==uri)
        throw Error("The drawing set link could not be verified.");
      chatSay(result.summary);
      const file=$("chat-drawing-set");
      file.href=uri;$("chat-drawing-actions").hidden=false;
      file.textContent=`Download ${result.artifact.sheet_count}-sheet PDF · Revision ${result.revision}`;
      status("Drawing set for the saved revision. No model change.");
      return;
    }
    const op=result.operation;
    const ifcCentered=result.kind==="ifc_partition_center_review";
    if(ifcCentered){
      const evidence=result.center_evidence, host=project.model.partitions?.find(p=>p.id===op?.partition_id);
      const paths=proposalMeshes(result.preview), layer=host?"partition_"+host.id.toLowerCase():null;
      const mm=v=>Number.isFinite(v)&&v>0&&v<1000000&&Math.abs(v-Math.round(v))<=1e-7;
      if(project.source?.kind!=="ifc"||project.policy?.exterior_locked!==true||
        result.id!==project.id||result.revision!==project.revision||result.committed!==false||
        op?.type!=="partition_doorway_move"||op.origin!=="chat"||!/^D[0-9]{1,4}$/.test(op.opening)||
        !host?.doorway||host.doorway.id!==op.opening||op.from_mm!==host.doorway.center||
        !["x","y"].includes(host.axis)||host.axis!==evidence?.axis||
        ![host.start,host.end,op.from_mm,op.to_mm].every(mm)||host.start>=host.end||
        Math.round(host.start)!==evidence.start_mm||Math.round(host.end)!==evidence.end_mm||
        !Number.isSafeInteger(op.to_mm)||op.to_mm!==evidence.center_mm||
        2*op.to_mm!==evidence.start_mm+evidence.end_mm||
        op.delta_mm!==op.to_mm-op.from_mm||op.delta_mm===0||
        result.preview?.base_revision!==project.revision||result.preview.layer_id!==layer||
        paths.size!==1||!paths.has(layer))throw Error("The IFC doorway midpoint did not match its exact saved host.");
    }
    if(picked){
      const step=picked.kind==="center"?
        (ifcCentered&&op?.type==="partition_doorway_move"?op:
          ["v4_door_center","v4_door_recenter"].includes(op?.type)&&op.steps?.length===1?op.steps[0]:null):
        (op?.type==="v4_door_offset"&&op.steps?.length===1?op.steps[0]:op?.type==="partition_doorway_move"?op:null);
      if(!step||step.opening!==picked.opening||step.partition_id!==picked.partitionId||
         result.id!==projectId||result.revision!==sourceRevision||result.committed!==false)
        throw Error("The preview is not for the selected doorway on this saved revision.");
    }
    const newPartition=op?.type==="partition_add"&&op.origin==="chat"?op.partition:null;
    if(op?.type==="partition_add"){
      const preview=result.preview, paths=proposalMeshes(preview), mark=newPartition?.id;
      const layer=typeof mark==="string"?"partition_"+mark.toLowerCase():null;
      const validNum=x=>Number.isFinite(x)&&x>0&&x<1e6;
      if(!newPartition||!project.project_features?.interior_partition_chat||
        result.id!==project.id||result.revision!==project.revision||result.committed!==false||
        preview?.base_revision!==project.revision||preview?.layer_id!==layer||
        !/^P[0-9]{1,4}$/.test(mark)||op.partition_id!==mark||!["x","y"].includes(newPartition.axis)||
        !["start","end","centerline","thickness","height"].every(k=>validNum(newPartition[k]))||
        newPartition.end<=newPartition.start||project.model.partitions?.some(p=>p.id===mark)||
        paths.size!==1||!paths.has(layer)||preview.change?.removed_mm3!==0||
        !Number.isFinite(preview.change?.added_mm3)||
        Math.abs(preview.change.added_mm3-(newPartition.end-newPartition.start)*newPartition.thickness*newPartition.height)>.01)
        throw Error("This interior partition preview no longer matches the saved revision.");
    }
    const apertureKind=op?.type==="door_aperture_add"?"door":op?.type==="window_aperture_add"?"window":null;
    const newAperture=apertureKind?op.aperture:null;
    if(apertureKind){
      const preview=result.preview, paths=proposalMeshes(preview), m=project.model;
      const good=x=>Number.isFinite(x)&&x>0&&x<1e6;
      const a=newAperture;
      const mark=apertureKind==="door"?/^D[0-9]{1,4}$/:/^W[0-9]{1,4}$/;
      const run=["north","south"].includes(a?.wall)?m.length:m.depth;
      if(!a||!project.project_features?.[op.type]||project.policy?.exterior_locked||
        result.id!==project.id||result.revision!==project.revision||result.committed!==false||
        preview?.base_revision!==project.revision||preview.layer_id!==a.wall||
        !WALLS.includes(a.wall)||!mark.test(a.id)||
        m.openings.some(o=>o.id===a.id)||m.partitions?.some(p=>p.doorway?.id===a.id)||
        (apertureKind==="door"?a.base!==0:!good(a.base))||![a.center,a.width,a.height].every(good)||
        a.base+a.height>=m.height||a.center-a.width/2<=m.thickness||a.center+a.width/2>=run-m.thickness||
        paths.size!==1||!paths.has(a.wall)||preview.change?.added_mm3!==0||
        !Number.isFinite(preview.change?.removed_mm3)||
        Math.abs(preview.change.removed_mm3-m.thickness*a.width*a.height)>.01)
        throw Error(`This ${apertureKind} opening preview no longer matches the saved revision.`);
    }
    const frameProposal=op.type==="window_assembly_apply";
    const courtFrameProposal=op.type==="courtyard_window_frame_apply";
    const entryProposal=op.type==="courtyard_entry_relocate";
    const windowProposal=op.type==="courtyard_window_add";
    const batchProposal=op.type==="courtyard_entry_window_batch";
    const [entryStep,windowStep]=batchProposal&&Array.isArray(op.steps)?op.steps:[];
    const batchAperture=windowStep?.window;
    if(batchProposal){
      const candidate=courtyardGraph(result.preview), before=project.model;
      const old=before.windows||[], next=candidate?.windows||[], meshes=proposalMeshes(result.preview);
      const sameWindow=(a,b)=>["id","host","axis","center_mm","width_mm","height_mm","sill_mm"].every(k=>a?.[k]===b?.[k]);
      const expected=new Set([`outside_${entryStep?.from_side}`,`outside_${entryStep?.to_side}`,windowStep?.host]);
      const sides=["north","east","south","west"];
      if(!project.project_features?.courtyard_entry_window_batch||result.id!==project.id||
        result.revision!==project.revision||result.preview?.base_revision!==project.revision||result.committed!==false||op.steps?.length!==2||
        entryStep?.type!=="courtyard_entry_relocate"||windowStep?.type!=="courtyard_window_add"||entryStep.portal!=="portal_entry"||
        !sides.includes(entryStep.from_side)||!sides.includes(entryStep.to_side)||entryStep.from_side===entryStep.to_side||
        before.input.entry_side!==entryStep.from_side||candidate?.input.entry_side!==entryStep.to_side||
        !batchAperture||batchAperture.id!==windowStep.opening||batchAperture.host!==windowStep.host||!wallSide(windowStep.host)||
        !sameWindow(result.preview?.window,batchAperture)||old.some(w=>w.id===windowStep.opening)||
        next.length!==old.length+1||!next.some(w=>sameWindow(w,batchAperture))||!old.every(w=>next.some(n=>sameWindow(n,w)))||
        meshes.size!==expected.size||[...expected].some(id=>!meshes.has(id)))
        throw Error("This combined preview no longer matches the saved revision.");
    }
    const groupProposal=op.type==="courtyard_window_group_move";
    const glazingProposal=op.type==="courtyard_window_glaze";
    const roofProposal=op.type==="courtyard_room_roof_apply";
    const widthProposal=op.type==="courtyard_window_width";
    const resizeProposal=op.type==="courtyard_court_resize";
    const roomLinkProposal=op.type==="courtyard_room_link_add";
    const linkGraph=roomLinkProposal?courtyardGraph(result.preview):null, roomLink=linkGraph?.room_link;
    if(roomLinkProposal){
      const mesh=proposalMeshes(result.preview), old=project.model;
      const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
      if(result.id!==project.id||result.revision!==project.revision||result.preview?.base_revision!==project.revision||
        !roomLink||old.room_link||roomLink.id!=="portal_room_link"||op.opening!==roomLink.id||roomLink.axis!=="x"||roomLink.base_mm!==0||
        !/^room_divider_(northeast|northwest|southeast|southwest)$/.test(op.host)||op.host!==roomLink.host||
        !Array.isArray(roomLink.nodes)||roomLink.nodes.length!==2||new Set(roomLink.nodes).size!==2||
        !roomLink.nodes.every(id=>old.rooms.some(r=>r.id===id))||!same(op.nodes,roomLink.nodes)||
        !same(op.station_mm,roomLink.station_mm)||!Array.isArray(roomLink.station_mm)||roomLink.station_mm.length!==2||
        !roomLink.station_mm.every(Number.isFinite)||roomLink.station_mm[0]>=roomLink.station_mm[1]||
        !Number.isFinite(op.height_mm)||op.height_mm!==roomLink.height_mm||mesh.size!==1||!mesh.has(op.host)||
        !same(linkGraph.portals.filter(p=>p.id!==roomLink.id),old.portals)||
        !linkGraph.portals.some(p=>p.id===roomLink.id&&same(p,roomLink)))
        throw Error("This room-to-room passage preview no longer matches the saved revision.");
    }
    if(resizeProposal){
      const current=project.model, next=courtyardGraph(result.preview), change=result.preview?.change;
      const old=current.input.dimensions_mm, updated=next?.input?.dimensions_mm, opts=proposalMeshes(result.preview);
      const pair=(row,a,b)=>Array.isArray(row)&&row.length===2&&row.every(Number.isFinite)&&row[0]===a&&row[1]===b;
      if(result.id!==project.id||result.revision!==project.revision||result.preview?.base_revision!==project.revision||
        !project.project_features?.courtyard_court_resize||!updated||!pair(op.from_mm,old.court_length,old.court_depth)||
        !pair(op.to_mm,updated.court_length,updated.court_depth)||!pair(change?.from_mm,...op.from_mm)||!pair(change?.to_mm,...op.to_mm)||
        !Object.keys(old).filter(key=>!["court_length","court_depth"].includes(key)).every(key=>old[key]===updated[key])||
        !opts.size||[...opts.keys()].some(id=>! /^(walk_wall|room_divider|floor|canopy)_(north|east|south|west|northeast|northwest|southeast|southwest)$/.test(id)))
        throw Error("This open court preview no longer matches the saved revision.");
    }
    const screenAdd=op.type==="courtyard_interior_screen_add", screenMove=op.type==="courtyard_interior_passage_move";
    const candidateWindow=windowProposal?courtyardGraph(result.preview)?.windows?.find(w=>w.id===op.opening):null;
    if(entryProposal&&(result.id!==project.id||result.revision!==project.revision||!courtyardGraph(result.preview)||
      result.preview.model.input.entry_side!==op.to_side||project.model.input.entry_side!==op.from_side||
      ![`outside_${op.from_side}`,`outside_${op.to_side}`].every(id=>proposalMeshes(result.preview).has(id))))
      throw Error("This courtyard preview no longer matches the saved revision.");
    if(windowProposal){
      const expected=proposalMeshes(result.preview);
      const keys=["id","host","axis","center_mm","width_mm","height_mm","sill_mm"];
      const saved=project.model.windows||[], proposed=result.preview?.model?.windows||[];
      if(!candidateWindow||result.id!==project.id||result.revision!==project.revision||
        candidateWindow.host!==op.host||!wallSide(op.host)||!keys.every(k=>op.window?.[k]===candidateWindow[k])||
        proposed.length!==saved.length+1||proposed.length>courtyardWindowCapacity()||!saved.every(old=>proposed.some(w=>keys.every(k=>w[k]===old[k])))||
        (multiFacadeWindows()?proposed.filter(w=>w.host===op.host).length>2:saved.some(w=>w.host!==op.host))||
        expected.size!==1||!expected.has(op.host))throw Error("This window preview no longer matches the saved revision.");
    }
    const frameHost=courtFrameProposal?project.model.windows?.find(w=>w.id===op.opening&&w.host===op.host):null;
    if(courtFrameProposal){
      const graph=courtyardGraph(result.preview), parts=proposalMeshes(result.preview);
      if(result.id!==project.id||result.revision!==project.revision||!frameHost||
        !graph?.window_assemblies?.some(f=>f.opening===op.opening&&f.profile===op.profile)||
        op.layer!==`assembly_${op.opening.toLowerCase()}`||parts.size!==1||!parts.has(op.layer))
        throw Error("This timber-grid preview no longer matches the saved revision.");
    }
    const beforePair=groupProposal?courtyardWindowPairs().find(pair=>pair.host===op.host):null;
    const groupAxis=beforePair?.windows[0]?.axis;
    const movedMarks=new Set(beforePair?.windows.map(w=>w.id));
    const groupMovesFrame=groupProposal&&project.model.window_assemblies?.some(f=>movedMarks.has(f.opening));
    const groupMovesGlazing=groupProposal&&project.model.glazing?.some(g=>movedMarks.has(g.opening));
    if(groupProposal){
      const next=courtyardGraph(result.preview)?.windows, all=project.model.windows;
      const after=next?.filter(w=>w.host===op.host), before=beforePair?.windows;
      const frames=(project.model.window_assemblies||[]).filter(f=>movedMarks.has(f.opening)), parts=proposalMeshes(result.preview);
      const glasses=(project.model.glazing||[]).filter(g=>movedMarks.has(g.opening))
        .flatMap(g=>["11","12","13","21","22","23"].map(p=>`glazing_${g.opening.toLowerCase()}_p${p}`));
      const expected=[op.host,...frames.map(f=>`assembly_${f.opening.toLowerCase()}`),...glasses];
      const sameFields=["id","host","axis","width_mm","height_mm","sill_mm"];
      if(result.id!==project.id||result.revision!==project.revision||result.preview?.base_revision!==project.revision||
        ![before,after,op.members].every(rows=>Array.isArray(rows)&&rows.length===2)||
        !Number.isFinite(op.delta_mm)||!op.delta_mm||next.length!==all.length||
        !all.filter(w=>!movedMarks.has(w.id)).every(old=>next.some(w=>sameFields.every(key=>w[key]===old[key])&&w.center_mm===old.center_mm))||
        !before.every(old=>old.host===op.host&&op.members.some(member=>member.opening===old.id&&member.from_mm===old.center_mm&&
          Math.abs(member.to_mm-member.from_mm-op.delta_mm)<1e-6&&after.some(next=>sameFields.every(key=>old[key]===next[key])&&next.center_mm===member.to_mm)))||
        expected.length!==parts.size||!expected.every(id=>parts.has(id)))
        throw Error("This group preview no longer matches the saved revision.");
    }
    const glassHost=glazingProposal?project.model.windows?.find(w=>w.id===op.opening):null;
    const glassRecord=glazingProposal?courtyardGraph(result.preview)?.glazing?.find(g=>g.opening===op.opening):null;
    if(glazingProposal){
      const scope=`glazing_${op.opening?.toLowerCase()}`, meshes=proposalMeshes(result.preview);
      const exactLayers=["11","12","13","21","22","23"].map(p=>`${scope}_p${p}`);
      if(result.id!==project.id||result.revision!==project.revision||!glassHost||!glassRecord||
        project.model.glazing?.length||op.scope!==scope||op.profile!=="inset-clear-pane-6mm-v1"||
        glassRecord.profile!==op.profile||glassRecord.thickness_mm!==6||glassRecord.edge_gap_mm!==2||
        meshes.size!==6||op.layers?.length!==6||!exactLayers.every(id=>meshes.has(id)&&op.layers.includes(id)))
        throw Error("This six-pane preview no longer matches the saved revision.");
    }
    const candidateRoof=roofProposal?courtyardGraph(result.preview)?.room_roof:null;
    let roofWings=[];
    if(roofProposal){
      const ids=ROOF_WINGS.map(side=>"roof_"+side), parts=proposalMeshes(result.preview);
      if(result.id!==project.id||result.revision!==project.revision||result.preview?.base_revision!==project.revision||
        project.model.room_roof||!candidateRoof||candidateRoof.profile!=="room-wing-roof-v1"||op.profile!==candidateRoof.profile||
        op.scope!=="room_roof"||parts.size!==4||op.layers?.length!==4||!ids.every(id=>parts.has(id)&&op.layers.includes(id)))
        throw Error("This four-wing roof preview no longer matches the saved revision.");
      roofWings=roomRoofProjection(result.preview.model);
    }
    const widthBase=widthProposal?project.model.windows?.find(w=>w.id===op.opening):null;
    if(widthProposal){
      const graph=courtyardGraph(result.preview), next=graph?.windows?.find(w=>w.id===op.opening);
      const change=result.preview?.change, parts=proposalMeshes(result.preview);
      const keep=["id","host","axis","center_mm","sill_mm","height_mm"];
      const expected=widthBase?windowWidthLayers(project.model,widthBase):[];
      if(!widthBase||!next||result.id!==project.id||result.revision!==project.revision||result.preview?.base_revision!==project.revision||
        !Number.isFinite(op.to_width_mm)||op.host!==widthBase.host||op.from_width_mm!==widthBase.width_mm||op.to_width_mm!==next.width_mm||
        !keep.every(k=>widthBase[k]===next[k])||change?.center_mm!==next.center_mm||change?.sill_mm!==next.sill_mm||
        graph.windows.length!==project.model.windows.length||
        !project.model.windows.filter(w=>w.id!==op.opening).every(old=>graph.windows.some(w=>keep.every(k=>old[k]===w[k])&&old.width_mm===w.width_mm))||
        expected.length!==parts.size||!expected.every(id=>parts.has(id)))
        throw Error("This width preview no longer matches the saved revision.");
    }
    const previousScreen=project.model.interior_screen, screenGraph=screenAdd||screenMove?courtyardGraph(result.preview):null;
    const proposedScreen=screenGraph?.interior_screen;
    if(screenAdd||screenMove){
      const meshes=proposalMeshes(result.preview);
      const dimensions=["room","id","axis","start_mm","end_mm","centerline_mm","thickness_mm","height_mm"];
      if(result.id!==project.id||result.revision!==project.revision||result.preview?.base_revision!==project.revision||
        !proposedScreen||proposedScreen.id!=="P01"||!screenGraph.rooms?.some(r=>r.id===proposedScreen.room)||
        meshes.size!==1||!meshes.has("partition_p01")||(screenAdd&&previousScreen)||
        (screenMove&&(!previousScreen?.passage||!proposedScreen.passage||
          !dimensions.every(k=>previousScreen[k]===proposedScreen[k])||
          !["id","width_mm","height_mm"].every(k=>previousScreen.passage[k]===proposedScreen.passage[k])||
          previousScreen.passage.station_mm===proposedScreen.passage.station_mm)))
        throw Error("This interior screen preview no longer matches the saved revision.");
    }
    const spanMove=op?.type==="v4_spanning_shift"?spanningShiftReview(result,project):null;
    const centered=["v4_door_center","v4_door_recenter"].includes(op?.type),offset=op?.type==="v4_door_offset";
    const doorPair=op?.type==="v4_door_pair"?v4DoorPairReview(result,project):(centered||offset)?v4DoorPairReview(result,project):null;
    reviewedChat={...result,instruction};
    if(picked)Object.assign(reviewedChat,{selectedDoor:picked,selectedDoorRaw:raw});
    if(op.type==="opening_center_shift"){
      $("opening").value=op.opening;
      $("delta").value=op.delta_mm;
      $("exact-edit-panel").open=!result.preview?.mesh;
    }
    const shiftDirection=groupProposal?(groupAxis==="x"?(op.delta_mm>0?"east":"west"):(op.delta_mm>0?"north":"south")):null;
    $("instruction-preview-text").textContent=ifcCentered?"Center the imported doorway halfway between its saved freestanding partition ends.":
      centered?"Center one doorway halfway between the partition ends.":offset?"Move one interior doorway on its partition.":doorPair?"Move both doorways in one revision.":spanMove?spanMove.title:newPartition?`Add freestanding interior partition ${newPartition.id}.`:
      newAperture?`Cut ${apertureKind} opening ${newAperture.id} in the ${newAperture.wall} exterior wall.`:
      screenAdd?`Add nonstructural screen P01 inside ${courtScreenRoom(screenGraph,proposedScreen)}.`:
      screenMove?`Move passage ${proposedScreen.passage.id} in the ${courtScreenRoom(screenGraph,proposedScreen)} screen.`:
      batchProposal?"Move the entrance, then cut the named window. Both changes will be saved in one revision.":
      roomLinkProposal?`Cut an open passage between ${roomLinkNames(linkGraph,roomLink)}.`:
      resizeProposal?"Resize the open court within the same exterior enclosure.":
      widthProposal?`Resize ${op.opening} on the ${wallSide(op.host)} wall.`:
      roofProposal?"Add four sloped roof wings over the rooms.":
      glazingProposal?`Add six clear glazing panes to ${op.opening}.`:
      groupProposal?`Move both ${wallSide(op.host)}-wall windows ${briefFormat.format(Math.abs(op.delta_mm))} mm ${shiftDirection}.`:
      courtFrameProposal?`Add a timber grid to ${op.opening} on the ${wallSide(op.host)} wall.`:
      windowProposal?`Cut aperture ${op.opening} in the ${wallSide(op.host)} exterior wall.`:
      entryProposal?`Close the ${op.from_side} entrance and open the ${op.to_side} entrance through ${result.preview.entry.room}.`:
      frameProposal?`Add a timber grid to ${op.openings.join(" and ")} on the ${op.wall} wall.`:
      result.summary||`${op.opening} centerline: ${editMmFormat.format(op.from_mm)} → ${editMmFormat.format(op.to_mm)} mm.`;
    $("chat-draft-heading").textContent=`Proposed change · Not saved · Based on revision ${sourceRevision}`;
    $("instruction-preview").hidden=false;
    if(doorPair){
      const list=$("preview-members");
      for(const fact of doorPair){const item=document.createElement("li");item.textContent=fact;list.append(item);}
      list.hidden=false;
      $("chat-save").textContent=centered?"Save centered doorway":offset?"Save doorway move":"Save both moves";
      $("chat-cancel").textContent="Dismiss preview";
    }else if(ifcCentered){
      const list=$("preview-members"), e=result.center_evidence, mm=x=>briefFormat.format(x)+" mm";
      const axis=e.axis==="x"?"east–west (X)":"north–south (Y)";
      for(const fact of [
        op.opening+" on "+op.partition_id+" · along "+axis,
        "Host spans "+mm(e.start_mm)+" to "+mm(e.end_mm)+".",
        "Opening center: "+mm(op.from_mm)+" → "+mm(op.to_mm)+".",
        "Exterior and the other IFC doorway remain unchanged."]){
        const row=document.createElement("li");row.textContent=fact;list.append(row);
      }
      list.hidden=false;$("chat-save").textContent="Save centered doorway";$("chat-cancel").textContent="Dismiss preview";
    }else if(newPartition){
      const list=$("preview-members"), mm=n=>briefFormat.format(n)+" mm";
      const axis=newPartition.axis==="x"?"east–west":"north–south";
      for(const fact of [`Runs ${axis} from ${mm(newPartition.start)} to ${mm(newPartition.end)}; centerline ${mm(newPartition.centerline)} from the local exterior southwest corner on the other axis.`,
        `${mm(newPartition.thickness)} thick × ${mm(newPartition.height)} high. No doorway.`,
        project.policy?.exterior_locked?"Exterior stays locked. Existing geometry stays unchanged.":"Exterior and existing geometry stay unchanged."]){
        const item=document.createElement("li");item.textContent=fact;list.append(item);
      }
      list.hidden=false;
    }else if(newAperture){
      const list=$("preview-members"), mm=n=>briefFormat.format(n)+" mm";
      const direction=["north","south"].includes(newAperture.wall)?"east":"north";
      const vertical=apertureKind==="door"?"Sill: 0 mm at finished floor.":
        `Sill: ${mm(newAperture.base)} above finished floor. Head: ${mm(newAperture.base+newAperture.height)}.`;
      for(const fact of [`Clear opening: ${mm(newAperture.width)} wide × ${mm(newAperture.height)} high.`,
        `Center: ${mm(newAperture.center)} ${direction} from the exterior southwest corner. ${vertical}`,
        apertureKind==="door"?"Concept only, no door leaf or structural design.":
          "Unfilled concept opening only, no frame, leaf, glazing or ventilation assessment."]){
        const item=document.createElement("li");item.textContent=fact;list.append(item);
      }
      list.hidden=false;
    }else if(screenAdd||screenMove){
      const s=proposedScreen, d=s.passage, mm=n=>briefFormat.format(n)+" mm";
      const facts=screenMove?[`Station: ${briefFormat.format(previousScreen.passage.station_mm)} → ${mm(d.station_mm)} ${s.axis==="x"?"east":"north"} from the southwest corner`,
        `Opening stays ${briefFormat.format(d.width_mm)} × ${mm(d.height_mm)}. No door or swing is modeled.`]:
        [`${mm(s.end_mm-s.start_mm)} long × ${mm(s.thickness_mm)} thick × ${mm(s.height_mm)} high`,
         `Axis ${s.axis.toUpperCase()} · ${briefFormat.format(s.start_mm)}–${mm(s.end_mm)} · centreline ${mm(s.centerline_mm)} from southwest`,
         d?`Passage ${d.id}: ${briefFormat.format(d.width_mm)} × ${mm(d.height_mm)} at station ${mm(d.station_mm)}. No door or swing.`:"No passage."];
      for(const fact of facts){const item=document.createElement("li");item.textContent=fact;$("preview-members").append(item);}
      $("preview-members").hidden=false;
    }else if(batchProposal){
      const list=$("preview-members"), mm=n=>briefFormat.format(n)+" mm";
      for(const fact of [`1. Close the ${entryStep.from_side} entrance and open the ${entryStep.to_side} entrance.`,
        `2. Cut ${windowStep.opening} in the ${wallSide(windowStep.host)} wall: ${mm(batchAperture.width_mm)} wide × ${mm(batchAperture.height_mm)} high; sill ${mm(batchAperture.sill_mm)}.`,
        `Window centre: ${mm(batchAperture.center_mm)} ${batchAperture.axis==="x"?"east":"north"} of the southwest corner.`]){
        const item=document.createElement("li");item.textContent=fact;list.append(item);
      }
      list.hidden=false;
      $("chat-save").textContent="Save both changes";
    }else if(roomLinkProposal){
      const list=$("preview-members"), [lo,hi]=roomLink.station_mm, mm=n=>briefFormat.format(n)+" mm";
      for(const fact of [`Clear opening: ${mm(hi-lo)} wide × ${mm(roomLink.height_mm)} high`,
        `Centre: ${mm((lo+hi)/2)} east of the southwest corner`, "No door, frame or swing. Not an egress or compliance check."]){
        const item=document.createElement("li");item.textContent=fact;list.append(item);
      }
      list.hidden=false;
    }else if(resizeProposal){
      const list=$("preview-members"), change=result.preview.change;
      const pair=d=>d.map(n=>briefFormat.format(n)).join(" × ")+" mm";
      const area=n=>new Intl.NumberFormat("en",{maximumFractionDigits:3}).format(n/1000000)+" m²";
      const rooms=Array.isArray(change.rooms)?change.rooms:[];
      for(const fact of [`East–west × north–south: ${pair(op.from_mm)} → ${pair(op.to_mm)}`,
        `Open court area: ${area(change.from_area_mm2)} → ${area(change.to_area_mm2)}`,
        ...rooms.filter(row=>row.from_area_mm2!==row.to_area_mm2).map(row=>{
          const room=result.preview.model.rooms.find(r=>r.id===row.room);
          return `${room?.name||row.room}: ${area(row.from_area_mm2)} → ${area(row.to_area_mm2)}`;
        })]){
        const item=document.createElement("li");item.textContent=fact;list.append(item);
      }
      list.hidden=false;
    }else if(widthProposal){
      const list=$("preview-members"), mm=n=>briefFormat.format(n)+" mm";
      for(const fact of [`Width: ${briefFormat.format(op.from_width_mm)} → ${mm(op.to_width_mm)}`,
        `Fixed centre: ${mm(widthBase.center_mm)} ${widthBase.axis==="x"?"east":"north"} from the southwest corner`,
        `Fixed sill: ${mm(widthBase.sill_mm)} above finished floor · Fixed height: ${mm(widthBase.height_mm)}`]){
        const row=document.createElement("li");row.textContent=fact;list.append(row);
      }
      list.hidden=false;
    }else if(roofProposal){
      const list=$("preview-members"), mm=n=>briefFormat.format(n)+" mm";
      const pitch=n=>new Intl.NumberFormat("en",{maximumFractionDigits:1}).format(n)+"°";
      for(const text of [`${mm(candidateRoof.overhang_mm)} overhang · ${mm(candidateRoof.inner_rise_mm)} inner rise · ${mm(candidateRoof.vertical_thickness_mm)} vertical thickness`,
        "Pitch: "+roofWings.map(w=>w.side[0].toUpperCase()+" "+pitch(w.pitch)).join(" · "),
        "Concept only. No supports, drainage or waterproofing designed."]){
        const row=document.createElement("li");row.textContent=text;list.append(row);
      }
      list.hidden=false;
    }else if(glazingProposal){
      const list=$("preview-members");
      for(const text of [`${glassRecord.thickness_mm} mm thick per pane · ${glassRecord.edge_gap_mm} mm clearance at each edge`,
        "Concept geometry only. No seals, fixings or safety rating."]){
        const row=document.createElement("li");row.textContent=text;list.append(row);
      }
      list.hidden=false;
    }else if(windowProposal){
      const w=candidateWindow, mm=n=>briefFormat.format(n)+" mm", list=$("preview-members");
      for(const fact of [`${mm(w.width_mm)} wide × ${mm(w.height_mm)} high`,`Sill: ${mm(w.sill_mm)} above finished floor`,
        `Centre: ${mm(w.center_mm)} ${w.axis==="x"?"east":"north"} from the southwest corner`]){
        const row=document.createElement("li");row.textContent=fact;list.append(row);
      }
      list.hidden=false;
    }
    if(op.type==="window_group_shift"||groupProposal){
      const list=$("preview-members");
      list.replaceChildren(...op.members.map(member=>{
        const row=document.createElement("li"),mark=document.createElement("b"),distance=document.createElement("span");
        mark.textContent=member.opening;
        distance.textContent=groupProposal?`${briefFormat.format(member.from_mm)} → ${briefFormat.format(member.to_mm)} mm`:
          `${member.from_mm} → ${member.to_mm} mm`;
        row.append(mark,distance);return row;
      }));
      list.hidden=false;
      $("exact-edit-panel").open=false;
    }
    if(frameProposal||courtFrameProposal){
      $("exact-edit-panel").open=false;
      const list=$("preview-members");
      const dims=new Intl.NumberFormat(undefined,{maximumFractionDigits:2});
      list.replaceChildren(...(result.preview?.assemblies||[]).map(item=>{
        const row=document.createElement("li"),mark=document.createElement("b"),size=document.createElement("span");
        mark.textContent=item.opening;
        size.textContent=`6 pane openings · ${dims.format(item.pane_width_mm)} × ${dims.format(item.pane_height_mm)} mm`;
        row.append(mark,size);return row;
      }));
      list.hidden=!list.children.length;
    }
    if(proposalMeshes(result.preview).size){
      $("partition-tools").open=false;
      setSectionOpen(false);
      closeMeasure();
      if(viewerMode==="sheets")switchViewer(entryProposal||windowProposal||groupProposal?"plan":"model");
      if(newPartition||spanMove||doorPair){switchViewer("model");cameraPreset("plan",0,Math.PI/2);}
      if(newAperture){faceAssemblyWall(newAperture.wall);switchViewer("model");}
      if(frameProposal)faceAssemblyWall(op.wall);
      if(courtFrameProposal){focusCourtyardFrame(frameHost);switchViewer("model");}
      if(windowProposal)faceAssemblyWall(wallSide(op.host));
      if(groupProposal)faceAssemblyWall(wallSide(op.host));
      if(glazingProposal){focusCourtyardFrame(glassHost);switchViewer("model");}
      if(roofProposal){cameraPreset("iso",INITIAL_AZIMUTH,.90);switchViewer("model");}
      if(widthProposal){focusCourtyardFrame(widthBase);switchViewer("model");}
      if(resizeProposal)switchViewer("plan");
      if(batchProposal)switchViewer("plan");
      if(roomLinkProposal)switchViewer("plan");
      if(screenAdd||screenMove){cameraPreset("iso",INITIAL_AZIMUTH,.9);switchViewer("plan");}
      const affected=[...proposalMeshes(result.preview).keys()].map(layerLabel);
      $("preview-change").textContent=doorPair?"Top view: teal bars show doorway widths, dots mark centres. Toggle to compare. Walls stay fixed and the exterior stays locked.":
        spanMove?spanMove.detail:newPartition?"Amber shows the one proposed interior partition only.":
        newAperture?"Amber shows the one proposed host wall. Existing openings, floor slab and recorded site approach stay unchanged.":
        screenAdd||screenMove?`Amber shows only the interior screen. The exterior ${project.policy?.exterior_locked?"stays locked and ":""}is unchanged. Concept only, not construction guidance.`:
        batchProposal?"Both changes or neither. Only the affected exterior walls change. Room names, the recorded site approach and existing windows stay as they are. No frame or glazing is added.":
        roomLinkProposal?`Only the shared room divider is cut. The exterior ${project.policy?.exterior_locked?"stays locked and ":""}is unchanged. Covered-walk openings remain unchanged.`:
        resizeProposal?"The court stays open. Rooms and covered walk adjust inside the unchanged exterior enclosure; exterior openings stay fixed.":
        widthProposal?(project.model.glazing?.some(g=>g.opening===op.opening)?
        "The attached timber grid and all six glazing panes resize with the opening.":project.model.window_assemblies?.some(g=>g.opening===op.opening)?
          "The attached timber grid resizes with the opening. No glazing.":"Only the host wall changes; this opening has no frame or glazing."):
        roofProposal?"Amber shows only the room roof. The courtyard stays open and the covered walk keeps its separate canopy.":
        glazingProposal?"Amber shows only the six proposed panes. The wall, aperture and timber grid stay unchanged.":
        groupProposal?`Centres measured ${groupAxis==="x"?"east":"north"} from the southwest corner. ${groupMovesGlazing?"The timber grid and glazing move with the framed window. ":groupMovesFrame?"The timber grid moves with its window. ":""}Both opening sizes stay unchanged.`:
        courtFrameProposal?"Amber shows the new frame only. The aperture stays unchanged; no glazing.":
        windowProposal?(project.model.windows?.length?"Only this wall changes; the existing aperture stays. No frame or glazing for the new aperture.":"Only this wall changes. No frame or glazing."):entryProposal?
        "Only the exterior entrance moves. Room names, uses, and the saved site approach stay unchanged.":
      frameProposal?
        "Amber shows the proposed frames, with no glazing or opening changes.":
        affected.length===1?`Amber shows the proposal for ${affected[0]}. Only this layer changes.`:
          "Amber shows the affected wall and window frames. Other layers stay unchanged.";
      $("preview-change").hidden=false;
      showGeometryProposal(true);
    }
    chatSay((newPartition||newAperture||entryProposal||windowProposal||batchProposal||groupProposal||widthProposal||resizeProposal)&&Array.isArray(result.warnings)?result.warnings.join(" "):"");
    status(op.type==="rules_update"?"Proposed: lock exterior. No change yet. Save to apply.":
      (ifcCentered||centered)?"Preview only. Save the centered doorway or dismiss this preview.":
      offset?"Preview only. Save the doorway move or dismiss this preview.":
      doorPair?"Preview only. Save both moves together or dismiss this preview.":
      spanMove?"Both partitions change together. Preview only until you save.":
      newPartition?`Proposed interior partition ${newPartition.id}. No change yet. Save to apply.`:
      newAperture?`Proposed ${apertureKind} opening ${newAperture.id}. No change yet. Save to apply.`:
      entryProposal?`Proposed entrance: ${op.from_side} → ${op.to_side}. No change yet. Save to apply.`:
      windowProposal?`Proposed aperture ${op.opening}. No change yet. Save to apply.`:
      batchProposal?"Combined entrance and window preview. No change yet. Save both or cancel. ":
      courtFrameProposal?`Proposed timber grid for ${op.opening}. No change yet. Save to apply.`:
      groupProposal?"Two-window move proposed. No change yet. Save to apply.":
      glazingProposal?`Six panes proposed for ${op.opening}. No change yet. Save to apply.`:
      roofProposal?"Four room roof wings proposed. No change yet. Save to apply.":
      widthProposal?`New width proposed for ${op.opening}. No change yet. Save to apply.`:
      resizeProposal?"Open court resize proposed. No change yet. Save to apply.":
      roomLinkProposal?"Room-to-room passage proposed. No change yet. Save to apply.":
      screenAdd||screenMove?"Interior change proposed. No change yet. Save to apply.":
      op.type==="window_group_shift"?`Proposed: ${op.members.length} windows on the ${op.wall} wall. No change yet. Save to apply.`:
      frameProposal?`Timber grid preview for ${op.openings.join(", ")}. No change yet. Save to apply.`:
      `Proposed: ${op.opening} ${editMmFormat.format(op.from_mm)} → ${editMmFormat.format(op.to_mm)} mm. No change yet. Save to apply.`);
  }catch(e){if(requestId===chatProposalSerial){chatSay(e.message,true);status(e.message,true);}}
  finally{
    setBusy(false);
    if(entryClarification?.requestId===requestId)$("entry-clarification-options").querySelector("button")?.focus();
    if(courtOptions?.requestId===requestId)$("court-alternative-options").querySelector("button")?.focus();
    if(roomLinkChoice?.requestId===requestId)$("room-link-choice-station").focus({preventScroll:true});
    if(requestId===chatProposalSerial&&(reviewedChat?.kind==="ifc_partition_center_review"||["door_aperture_add","window_aperture_add","partition_add","v4_spanning_shift","v4_door_pair","v4_door_center","v4_door_offset","v4_door_recenter"].includes(reviewedChat?.operation.type)||courtyardWidthReview()||courtyardScreenReview()||courtyardRoomLinkReview()||courtyardBatchReview())&&window.matchMedia("(max-width: 700px)").matches)
      $("instruction-preview").scrollIntoView({block:"nearest"});
  }
});
function savedChatReceipt(base,saved){
  if(saved.id!==base.id||saved.revision!==base.revision+1||
     project?.id!==saved.id||project.revision!==saved.revision||isHistorical(project))return;
  chatSay(`Saved as revision ${saved.revision}. `);
  if($("compare-tools").hidden)return;
  const button=document.createElement("button");
  button.type="button";
  button.id="chat-compare-save";
  button.textContent=`Compare revisions ${base.revision} → ${saved.revision}`;
  $("chat-status").append(button);
  const current=()=>button.isConnected&&!busy&&!reviewedChat&&!snapshotReview&&!courtyardReview&&
    project?.id===saved.id&&project.revision===saved.revision&&!isHistorical(project);
  button.addEventListener("click",async()=>{
    if(!current()||button.disabled)return;
    button.disabled=true;
    try{
      const ready=await showInspector("history");
      if(!current()||historyPanel.hidden)return;
      if(!ready||Number(compareFrom.value)!==base.revision||Number(compareTo.value)!==saved.revision){
        chatSay("Saved. Check History and select both revisions before comparing.");
        return;
      }
      $("compare-tools").open=true;
      compareFrom.scrollIntoView({block:"nearest"});
      compareFrom.focus({preventScroll:true});
      $("compare-form").requestSubmit();
    }finally{button.disabled=false;}
  });
}
$("chat-save").addEventListener("click",commitReviewedChat);
function paintCourtyardPlan(){
  const entry=showProposedGeometry?courtyardEntryReview():null;
  const window=showProposedGeometry?courtyardWindowReview():null;
  const batch=showProposedGeometry?courtyardBatchReview():null;
  const frame=showProposedGeometry?courtyardFrameReview():null;
  const group=showProposedGeometry?courtyardGroupReview():null;
  const glasses=showProposedGeometry?courtyardGlazingReview():null;
  const roof=showProposedGeometry?courtyardRoofReview():null;
  const width=showProposedGeometry?courtyardWidthReview():null;
  const screen=showProposedGeometry?courtyardScreenReview():null;
  const resize=showProposedGeometry?courtyardResizeReview():null;
  const roomLink=showProposedGeometry?courtyardRoomLinkReview():null;
  const graph=snapshotReview?.model||courtyardReview?.model||entry?.model||window?.model||batch?.model||frame?.model||group?.model||glasses?.model||roof?.model||width?.model||screen?.model||resize?.model||roomLink?.model||courtyardGraph();
  const reference=snapshotReview||courtyardReview?null:underlayReview?.record||project?.underlay||null;
  const target=$("courtyard-plan-view");
  try{renderCourtyardPlan(target,graph,{revision:project?.revision,proposed:Boolean(courtyardReview||snapshotReview||entry||window||frame||group||glasses||roof||width||screen),snapshotPreview:Boolean(snapshotReview),authoringPreview:Boolean(snapshotReview?.authoring),
    formerEntrance:entry||batch?courtyardGraph():null,windowProposal:batch?reviewedChat.operation.steps[1].opening:window?reviewedChat.operation.opening:null,frameProposal:Boolean(frame),
    combinedProposal:Boolean(batch),
    groupWindows:group?reviewedChat.operation.members.map(m=>m.opening):width?[reviewedChat.operation.opening]:[],
    glassProposal:Boolean(glasses),roofProposal:Boolean(roof),widthProposal:Boolean(width),screenProposal:Boolean(screen),
    priorCourt:resize?project.model.court.rect_mm:null,roomLinkProposal:Boolean(roomLink),reference,referencePreview:Boolean(reference&&underlayReview)});}
  catch(err){target.textContent=err.message;}
}
function switchViewer(which,inspectorChange=true,requestedSheet=null){
  const split=savedSplitView();
  const plan=which==="plan", graph=snapshotReview?.model||courtyardReview?.model||courtyardGraph();
  if(plan&&!graph&&!split)which="model";
  if(which==="sheets"&&split)which="plan";
  if(which==="sheets"&&(snapshotReview||courtyardGraph()&&!courtyardHasSheets()))which="plan";
  const sheets=which==="sheets";
  focusedContentsSheet=null;
  viewerMode=which;
  $("solid-view").hidden=which!=="model";
  $("courtyard-plan-view").hidden=which!=="plan"||split;
  $("saved-split-plan").hidden=which!=="plan"||!split;
  $("sheet-view").hidden=!sheets;
  $("workspace-model").setAttribute("aria-pressed",String(which==="model"));
  $("workspace-plan").setAttribute("aria-pressed",String(which==="plan"));
  $("workspace-sheets").setAttribute("aria-pressed",String(sheets));
  $("proposal-badge").hidden=which==="plan"?!(courtyardReview||snapshotReview||underlayReview||(showProposedGeometry&&courtyardPlanReview())):sheets||!showProposedGeometry;
  const showingCopy=which==="plan"&&Boolean(snapshotReview);
  $("revision").hidden=showingCopy;
  document.body.toggleAttribute("data-snapshot-preview",showingCopy);
  if(which==="plan"){
    document.body.dataset.planReady="true";
    if(split){
      $("saved-split-plan-image").src=route("/export/split-plan")+"?revision="+project.revision;
      $("saved-split-plan-title").textContent=(savedSixRoom()?"Six-room plan":savedWestSplit()?"West split plan":"Five-room plan")+" · revision "+project.revision;
      $("saved-split-plan-rooms").textContent=savedSixRoom()?(project.model.rooms||[]).map(room=>room.name).join(" · "):project.model.rooms.slice(-2).map(room=>room.name).join(" and ")+
        " each open onto the "+(savedWestSplit()?"West":"North")+" covered walk.";
    }else paintCourtyardPlan();
  }else{delete document.body.dataset.planReady;}
  if(sheets){
    const current=workspace.dataset.inspector;
    if(current!=="sheets"&&current!=="closed")returnInspector=current;
    closeMeasure();setSectionOpen(false);
    if(inspectorChange)showInspector("sheets");
    if(project)loadSheets(project,requestedSheet);
  }else{
    sheetSeq++;
    sectionDxfLink();
    globalThis.archiComposedSheet?.choose(null);
    singleSheetLink();
    if(inspectorChange&&workspace.dataset.inspector==="sheets")showInspector(returnInspector);
    draw();
  }
  refreshContents();
}
function sheetSize(){
  $("sheet-image").style.width=sheetZoom+"%";
  $("sheet-minus").disabled=sheetZoom<=75;
  $("sheet-plus").disabled=sheetZoom>=225;
  $("sheet-fit").textContent=sheetZoom===100?"Fit":`${sheetZoom}%`;
}
function sectionDxfLink(url=null){
  const link=$("section-dxf-download");
  link.hidden=url===null;
  if(url===null)link.removeAttribute("href");
  else link.href=url;
}
function supportsPlanLayout(model){
  if(!model||typeof model!=="object"||"schema" in model||!Number.isFinite(model.length)||!Number.isFinite(model.depth)||model.window_assemblies?.length||!Array.isArray(model.openings))return false;
  // The paper plan cannot distinguish vertically stacked openings.
  return model.openings.every((a,i,all)=>all.slice(0,i).every(b=>
    a.wall!==b.wall||Math.abs(a.center-b.center)>(a.width+b.width)/2));
}
function singleSheetLink(item=null){
  const link=$("sheet-single-download");
  $("a101-layout").hidden=true;
  $("a101-layout-fallback").hidden=true;
  $("a101-layout-download").removeAttribute("href");
  link.hidden=true;
  link.removeAttribute("href");
  if(!item||!project||viewerMode!=="sheets"||!sheetCatalog.includes(item))return;
  const prefix=orthogonalProject===project.id&&!courtyardGraph(project)?"/drawings/orthogonal/":"/drawings/";
  const path=route(prefix)+item.id, suffix="?revision="+project.revision;
  if(item.preview_url!==path+suffix)return;
  link.textContent="Download "+item.id+" · PDF";
  link.href=path+".pdf"+suffix;
  link.hidden=false;
  if(!Number.isSafeInteger(project.revision)||project.revision<1)return;
  if(item.id==="A101"&&supportsPlanLayout(project.model)){
    $("a101-layout-download").href=path+".dxf"+suffix;
    $("a101-layout").hidden=false;
  }else if(item.id==="A101"||item.id==="C101"){
    const note=$("a101-layout-fallback");
    note.textContent="Layout DXF needs an unframed rectangular plan with separate opening spans. Use the sheet PDF."+
      (project.export_formats?.includes("dxf")?" For 1:1 linework, choose Export → DXF plan.":"");
    note.hidden=false;
  }
}
function selectSheet(item){
  if(!sheetCatalog.includes(item)||viewerMode!=="sheets")return;
  singleSheetLink(item);
  activeSheet=item.id;
  sectionDxfLink(item.id==="A302"?route("/export/dxf-section")+"?revision="+project.revision:null);
  for(const b of $("sheet-list").querySelectorAll("button"))b.setAttribute("aria-current",String(b.dataset.sheet===item.id));
  $("active-sheet-title").textContent=item.id+" · "+item.title;
  $("sheet-load").textContent="Loading this saved sheet…";
  focusedContentsSheet=null;
  const picture=$("sheet-image");
  picture.hidden=true;
  picture.alt=item.title+" from saved revision "+project.revision;
  picture.dataset.revision=project.revision;
  picture.dataset.sheet=item.id;
  picture.src=item.preview_url;
  $("sheet-scroll").scrollTo(0,0);
}
async function loadSheets(view,requestedSheet=null){
  globalThis.archiComposedSheet?.choose(view);
  globalThis.archiA101Redline?.choose(null);
  const serial=++sheetSeq;
  const image=$("sheet-image");
  image.hidden=true;image.removeAttribute("src");
  $("active-sheet-title").textContent="Drawing sheet";
  $("active-sheet-meta").textContent="Saved revision "+view.revision;
  sheetCatalog=[];
  $("sheet-list").replaceChildren();
  refreshContents();
  singleSheetLink();
  $("sheet-download").removeAttribute("href");
  $("sheet-download").hidden=true;
  sectionDxfLink();
  const isCourt=Boolean(courtyardGraph(view));
  const orthogonal=!isCourt&&orthogonalProject===view.id;
  const toggle=$("sheet-orthogonal");
  const frameWithoutSheets=hasFrames(view)&&!view.export_formats?.includes("drawing-set");
  toggle.hidden=isCourt||frameWithoutSheets;
  toggle.setAttribute("aria-pressed",String(orthogonal));
  $("sheet-fit").disabled=frameWithoutSheets;
  if(frameWithoutSheets){
    $("sheets-note").textContent="";
    $("sheet-load").textContent="Sheets don’t include timber grids yet. Use STEP or GLB.";
    $("sheet-minus").disabled=true;$("sheet-plus").disabled=true;
    return;
  }
  $("sheets-note").textContent="Loading saved sheets…";
  $("sheet-load").textContent="Loading saved sheet list…";
  sheetSize();
  try{
    const url=route(orthogonal?"/drawings/orthogonal":"/drawings"),suffix="?revision="+view.revision;
    const download=route(orthogonal?"/export/drawing-set-orthogonal":"/export/drawing-set")+suffix;
    const response=await request(url+suffix);
    if(serial!==sheetSeq||project?.id!==view.id||project?.revision!==view.revision||viewerMode!=="sheets")return;
    if(response.id!==view.id||response.revision!==view.revision||!Array.isArray(response.sheets))
      throw Error("This sheet list does not match the selected revision.");
    const sheetIds=isCourt?["C101","C301","C302","C401","C402","C403","C411","C412","C413","C414"]:["A101","A301","A401","A402",...(orthogonal?["A302"]:[])];
    sheetCatalog=sheetIds.map(id=>response.sheets.find(item=>item?.id===id&&typeof item.title==="string"&&item.title&&item.preview_url===url+"/"+id+suffix)).filter(Boolean);
    if(!sheetCatalog.length)throw Error("No saved drawing sheets found.");
    const required=isCourt?sheetIds.slice(0,4):orthogonal?["A101","A301","A401","A302"]:[];
    if((isCourt||orthogonal)&&(!required.every(id=>sheetCatalog.some(item=>item.id===id))||
      sheetCatalog.length!==response.sheets.length||response.download_url!==download))
      throw Error("The drawing set could not be verified for this saved revision.");
    const count=sheetCatalog.length;
    if(isCourt)$("active-sheet-meta").textContent=`Saved revision ${view.revision} · ${response.paper} at ${response.scale}`;
    $("sheets-note").textContent=`Saved revision ${view.revision} · ${count} sheet${count===1?"":"s"} · ${response.paper} · ${response.scale}`;
    if(response.download_url===download){
      $("sheet-download").href=response.download_url;$("sheet-download").hidden=false;
    }
    for(const sheet of sheetCatalog){
      const row=document.createElement("li"), b=document.createElement("button");
      b.type="button";b.dataset.sheet=sheet.id;b.textContent=sheet.id+" · "+sheet.title;
      b.addEventListener("click",()=>selectSheet(sheet));row.append(b);$("sheet-list").append(row);
    }
    if(!isCourt&&!hasFrames(view)&&sheetCatalog.some(item=>item.id==="A101"))globalThis.archiA101Redline?.choose(view);
    const selected=requestedSheet?sheetCatalog.find(item=>item.id===requestedSheet.id&&
      item.title===requestedSheet.title&&item.preview_url===requestedSheet.preview_url):
      sheetCatalog.find(item=>item.id===activeSheet)||sheetCatalog[0];
    if(!selected)throw Error("This drawing sheet could not be verified for the selected revision.");
    selectSheet(selected);
    if(requestedSheet)focusedContentsSheet={view,serial,url:selected.preview_url};
    refreshContents();
  }catch(error){
    if(serial!==sheetSeq)return;
    $("sheets-note").textContent=error.message;$("sheet-load").textContent=error.message;
  }
}
$("sheet-image").addEventListener("load",()=>{
  const image=$("sheet-image");
  if(viewerMode!=="sheets"||!image.getAttribute("src")||!image.naturalWidth)return;
  image.hidden=false;$("sheet-load").textContent="";
  const sid=image.dataset.sheet;
  if((sid==="C301"||sid==="C302")&&project&&activeSheet===sid&&
    Number.isSafeInteger(project.revision)&&project.revision>0&&image.dataset.revision===String(project.revision)){
    const sheet=sheetCatalog.find(item=>item.id===sid&&item.preview_url===image.getAttribute("src"));
    const expected=route("/drawings/"+sid+"-section-linework.dxf")+"?revision="+project.revision;
    sectionDxfLink(sheet?.section_dxf_url===expected?expected:null);
  }
  const focus=focusedContentsSheet;
  focusedContentsSheet=null;
  if(focus?.view===project&&focus.serial===sheetSeq&&image.getAttribute("src")===focus.url&&
    window.matchMedia("(max-width: 1020px)").matches){
    $("active-sheet-title").scrollIntoView({block:"start"});
  }
});
$("sheet-image").addEventListener("error",()=>{
  const image=$("sheet-image");
  if(viewerMode==="sheets"&&image.getAttribute("src")){
    if(image.dataset.sheet==="C301"||image.dataset.sheet==="C302")sectionDxfLink();
    $("sheet-load").textContent="This sheet preview could not load. The vector PDF download is still available.";
  }
});
$("sheet-orthogonal").addEventListener("click",()=>{
  if(!project||courtyardGraph(project)||viewerMode!=="sheets")return;
  const enabled=orthogonalProject!==project.id;
  orthogonalProject=enabled?project.id:null;
  if(enabled)activeSheet="A302";
  loadSheets(project);
});
$("sheet-minus").addEventListener("click",()=>{sheetZoom=Math.max(75,sheetZoom-25);sheetSize();});
$("sheet-plus").addEventListener("click",()=>{sheetZoom=Math.min(225,sheetZoom+25);sheetSize();});
$("sheet-fit").addEventListener("click",()=>{sheetZoom=100;sheetSize();});
$("workspace-model").addEventListener("click",()=>switchViewer("model"));
$("workspace-sheets").addEventListener("click",()=>{if(project&&!busy)switchViewer("sheets");});
$("workspace-plan").addEventListener("click",()=>{if(!busy)switchViewer("plan");});
$("chat-open-drawings").addEventListener("click",()=>{if(project&&!busy)switchViewer("sheets");});
function contextSay(message,error=false){
  const node=$("context-feedback");
  node.hidden=!message;node.textContent=message;node.dataset.error=String(error);
}
const factScopes=["plot","footprint"];
function showFactSize(scope){
  const prefix="fact-"+scope;
  const active=Boolean($(prefix).value);
  $(prefix+"-fields").hidden=!active;
  for(const key of ["width","depth","unit"]){
    const input=$(prefix+"-"+key);
    input.disabled=!active;
    input.required=active;
  }
}
for(const scope of factScopes){
  $("fact-"+scope).addEventListener("change",()=>showFactSize(scope));
}
const factSentence=$("fact-sentence"), factFeedback=$("fact-feedback");
function factMessage(message){
  factFeedback.hidden=!message;
  factFeedback.textContent=message;
}
factSentence.addEventListener("keydown",event=>{
  if(event.key==="Enter"&&!event.isComposing){event.preventDefault();$("fact-check").click();}
});
factSentence.addEventListener("input",()=>factMessage(""));
$("fact-check").addEventListener("click",async()=>{
  if(busy||!project||isHistorical(project))return;
  const brief=factSentence.value.trim().replace(/[.]$/,""), active=project;
  if(!brief){factMessage("Try “Plot about 80 by 70 ft”.");return;}
  setBusy(true);
  try{
    const review=await send("/api/brief/intake",{brief});
    if(project!==active)return;
    const row=review.facts?.[0], size=row?.value, dims=size?.dimensions;
    if(review.committed!==false||review.facts?.length!==1||!factScopes.includes(row.kind)||
       row.provenance?.text!==brief||review.conflicts.length||Object.keys(review.ambiguities).length||
       dims?.length!==2||dims[0].unit!==dims[1].unit){
      factMessage("Use one plot or footprint size, in a single unit. Nothing filled or saved.");
      return;
    }
    const prefix="fact-"+row.kind;
    $(prefix).value=size.approximate?"approximate":"stated";
    $(prefix+"-width").value=dims[0].number;
    $(prefix+"-depth").value=dims[1].number;
    $(prefix+"-unit").value=dims[0].unit;
    showFactSize(row.kind);
    factSentence.value="";
    factMessage("Check the "+row.kind+" fields below. Nothing saved yet.");
  }catch(error){if(project===active)factMessage(error.message);}
  finally{setBusy(false);}
});
function updateContext(){
  factSentence.value="";
  factMessage("");
  $("saved-snapshot-note").hidden=project?.snapshot_provenance?.basis!=="transferred_unverified";
  $("saved-snapshot-note").textContent="Imported from an Archi copy. Transferred design context is unverified; confirm it before relying on it.";
  const measured=project?.authoring_provenance;
  $("saved-authoring-note").hidden=!authoringProvenance(measured);
  const courtPosition=measuredCourtPosition(project?.model);
  $("saved-authoring-note").textContent=measured?`Built from a tagged courtyard DXF in ${measured.source_unit} (${measured.profile?.endsWith("V2")?"V2 offset":"V1 centred"}). Plan dimensions were measured; heights and other vertical dimensions were explicitly tagged. ${courtPosition?measuredPositionLabel(courtPosition,n=>briefFormat.format(n))+" ":""}This is not a site verification.`:"";
  const review=project?.courtyard_review, savedReview=$("saved-courtyard-review");
  savedReview.hidden=!Array.isArray(review?.choices);
  showShortSummary(savedReview,review);
  const data=project?.design_context||{};
  for(const scope of factScopes){
    const size=data[scope],prefix="fact-"+scope;
    $(prefix).value=size?(size.approximate?"approximate":"stated"):"";
    for(const key of ["width","depth","unit"])$(prefix+"-"+key).value=size?.[key]??"";
    showFactSize(scope);
  }
  $("fact-sizes").querySelector("summary").textContent=factScopes.map(scope=>{
    const size=data[scope];
    return scope[0].toUpperCase()+scope.slice(1)+(size?` ${size.approximate?"≈ ":""}${size.width} × ${size.depth} ${size.unit}`:"");
  }).join(" · ");
  $("context-approach").value=data.approach_side||"";
  $("context-basis").value=data.approach_basis||"unknown";
  $("context-occupants").value=data.occupants??"";
  $("context-measurements").value=data.measurement_basis||"concept";
  const labels={approach:"Approach and road frontage",frontage:"Approach and road frontage",setbacks:"Required setbacks",site_levels:"Surveyed site levels",drainage:"Drainage strategy"};
  const fallback=[...(data.approach_basis==="user_confirmed"?[]:["approach"]),"setbacks","site_levels","drainage"];
  $("context-checks").replaceChildren(...(project?.open_checks||fallback).map(check=>{
    const li=document.createElement("li");
    const id=typeof check==="string"?check:check.id;
    li.textContent=labels[id]||(check.summary||id);
    return li;
  }));
}
$("context-approach").addEventListener("change",()=>{
  const basis=$("context-basis");
  if(!$("context-approach").value)basis.value="unknown";
  else if(basis.value==="unknown"||basis.value==="user_confirmed")basis.value="assumed";
});
$("context-basis").addEventListener("change",()=>{
  if($("context-basis").value==="unknown")$("context-approach").value="";
});
$("context-form").addEventListener("submit",async e=>{
  e.preventDefault();if(busy||!project||isHistorical(project))return;
  if(factSentence.value.trim()){
    $("fact-sizes").open=true;
    factMessage("Check or clear this sentence before saving.");
    factSentence.focus();
    return;
  }
  const people=$("context-occupants").value;
  const context={approach_side:$("context-approach").value||null,approach_basis:$("context-basis").value,
    occupants:people===""?null:Number(people),measurement_basis:$("context-measurements").value};
  clearChatProposal();
  for(const scope of factScopes){
    const prefix="fact-"+scope,status=$(prefix).value;
    if(status)context[scope]={approximate:status==="approximate",width:$(prefix+"-width").value.trim(),
      depth:$(prefix+"-depth").value.trim(),unit:$(prefix+"-unit").value};
    else if(project.design_context?.[scope])context[scope]=null;
  }
  setBusy(true);contextSay("Saving the project brief…");
  try{
    await load(await send(route("/context"),{revision:project.revision,context}));
    contextSay("Saved to this project. Geometry unchanged.");
  }catch(error){contextSay(error.message,true);}finally{setBusy(false);}
});
$("ask-assumptions").addEventListener("click",()=>{
  if(!project||busy||isHistorical(project))return;
  $("instruction").value="What assumptions are we using?";
  $("instruction").focus();
  $("plan-form").requestSubmit();
});
function rulesSay(message,error=false){
  const node=$("rules-status");
  node.hidden=!message;node.textContent=message;node.dataset.error=String(error);
}
function updateRules(){
  const locked=Boolean(project?.policy?.exterior_locked);
  const historical=isHistorical(project);
  const resizeHelp=$("court-resize-help"), authored=project?.source?.kind==="courtyard_dxf";
  const roomLinkHelp=$("court-room-link-help");
  roomLinkHelp.hidden=historical||!project?.project_features?.courtyard_room_link||Boolean(project?.model?.room_link);
  roomLinkHelp.textContent=project?.project_features?.courtyard_room_link_clarification?
    "Name two adjacent rooms as labelled to find their shared divider before entering the passage dimensions. The exterior can stay locked.":
    "For a room-to-room passage, name the sides of two adjacent rooms and give its centre measured east of the southwest corner (station), clear width and height with units. The exterior can stay locked.";
  const canResize=Boolean(project?.project_features?.courtyard_court_resize);
  const offset=measuredCourtPosition(project?.model);
  resizeHelp.hidden=historical||(!offset&&(!authored||(!canResize&&!project?.model?.room_roof)));
  resizeHelp.textContent=offset?"The measured court position is preserved. Court resize and the concept room roof are not available for an offset court.":
    canResize?(locked?"Open court resize: unlock the exterior in Project rules first.":"To resize the open court, give both dimensions with units and directions, e.g. “Resize the open court to 4.8 m east-west by 3.2 m north-south”."):
    "Open court resize is unavailable with a room roof: resizing would also change its inner edge.";
  if(!locked&&project?.project_features?.courtyard_court_alternatives)
    resizeHelp.textContent="To compare two unsaved widths, try “Compare court widths of 4.8 m and 3.9 m east-west, keeping the footprint”.";
  $("rule-lock-chip").hidden=!locked;
  $("rule-lock-action").textContent=locked?"Unlock exterior":"Lock exterior";
  if(courtyardGraph()){
    const side=project.model.input.entry_side==="east"?"south":"east";
    const saved=project.model.windows||[], targets=courtyardFrameTargets();
    const lockedOrPast=locked||historical;
    const tip=canAddCourtyardWindow()&&!lockedOrPast?(saved.length&&multiFacadeWindows()?
      "For another aperture, give a new W mark, a wall with fewer than two windows, and exact station, width, height and sill. ":saved.length?
      `For a second aperture, use a new W mark and a clear station on the ${wallSide(saved[0].host)} wall. Give width, height, and sill with units. `:
      "Try “Add window W01 to the east wall, station 3200 mm, width 1000 mm, height 900 mm, sill 1100 mm”"):"";
    const style=!lockedOrPast&&targets.length?`Try “Apply timber grid to ${targets[0].id}”${targets.length>1?` or name ${targets[1].id}.`:'.'}`:"";
    const pair=courtyardWindowPairs()[0];
    const groupTip=!lockedOrPast&&pair?`Try “Move both windows on the ${pair.side} wall 150 mm ${pair.windows[0].axis==="x"?"east":"north"}”`:"";
    const glaze=!lockedOrPast&&courtyardGlazingTarget()?`Try “Glaze ${courtyardGlazingTarget()}”`:"";
    const roof=!lockedOrPast&&canApplyRoomRoof()?"Try “Apply the concept room roof”":"";
    const passage=project.model.interior_screen?.passage;
    const screenTip=!historical&&canAddCourtScreen()?"For a screen: name the room, axis, start, end, centreline, thickness and height. Use millimetres.":
      !historical&&passage?`To move ${passage.id}, name its new station in mm. You can also use Layers → Interior screen.`:"";
    $("composer-example").textContent=(locked?screenTip:"")||glaze||roof||(tip+style).trim()||groupTip||screenTip||`Try “Move the entrance to the ${side} side”`;
    $("rules-description").textContent=historical?"View rules for this saved revision. Return to latest to change them.":
      locked?"The exterior is locked. Unlock it here before changing openings or adding the room roof.":"Lock the exterior to prevent changes to openings or the room roof.";
    return;
  }
  const interior=project?.model?.partitions?.find(part=>part.doorway);
  $("composer-example").textContent=locked?
    (interior?`Example: Move ${interior.doorway.id} 100 mm ${interior.axis==="x"?"east":"north"}`:
      "Add an interior partition to move its doorway."):
    "Example: Keep the exterior unchanged";
  $("rules-description").textContent=historical?"Project rules for this saved version. Return to latest to change them.":
    locked?"Exterior walls, openings, and slab are protected. You can still change the interior.":
    "Lock the walls, openings, and slab so interior edits can’t change the exterior.";
}
$("rule-lock-action").addEventListener("click",async()=>{
  if(busy||!project||isHistorical(project))return;
  const locked=!Boolean(project.policy?.exterior_locked);
  clearChatProposal();
  setBusy(true);rulesSay("Saving project rule…");
  try{
    const next=await send(route("/rules"),{revision:project.revision,exterior_locked:locked});
    await load(next);
    rulesSay(locked?"Exterior locked. No geometry changed.":"Exterior unlocked. No geometry changed.");
  }catch(e){rulesSay(e.message,true);}
  finally{setBusy(false);}
});
$("preview-toggle").addEventListener("click",()=>{if(!busy&&reviewedChat)showGeometryProposal(!showProposedGeometry);});
$("chat-latest").addEventListener("click",()=>{if(project)openSavedProject(project.id);});
$("chat-cancel").addEventListener("click",()=>{if(busy)return;clearChatProposal();chatSay("Not saved.");});
for(const field of ["instruction","opening","delta"])$(field).addEventListener("input",()=>{
  clearChatProposal();chatSay("");
  if(field==="instruction"){openingPickerSay("");syncOpeningPicker();}
});

// Prompt presets: browser-local text, never a model operation.
const promptPresetKey="archi.prompt-presets.v1";
const starterPresets=Object.freeze([
  Object.freeze({title:"Review design assumptions",prompt:"What assumptions are we using?"}),
  Object.freeze({title:"Request dimensioned drawings",prompt:"Create dimensioned drawings"}),
  Object.freeze({title:"Protect the exterior",prompt:"Keep the exterior unchanged"})
]);
const presetChoice=$("preset-choice"), presetTitle=$("preset-title"), presetRemove=$("preset-remove");
function presetText(value,max){
  if(typeof value!=="string"||/[\p{Cc}\p{Cf}]/u.test(value)||value.length>max||!value.trim())return "";
  return value.trim();
}
function readPromptPresets(storage){
  try{
    const raw=storage.getItem(promptPresetKey);
    if(raw===null)return [];
    if(typeof raw!=="string"||raw.length>20000)return null;
    const rows=JSON.parse(raw);
    if(!Array.isArray(rows)||rows.length>20)return null;
    const names=new Set(starterPresets.map(row=>row.title.toLowerCase()));
    for(const row of rows){
      if(!row||typeof row!=="object"||Array.isArray(row)||Object.keys(row).length!==2||
         !presetText(row.title,40)||!presetText(row.prompt,200)||
         presetText(row.title,40)!==row.title||presetText(row.prompt,200)!==row.prompt)return null;
      const key=row.title.toLowerCase();
      if(names.has(key))return null;
      names.add(key);
    }
    return rows;
  }catch{return null;}
}
function currentPromptPresets(){
  try{return readPromptPresets(window.localStorage);}catch{return null;}
}
function presetSay(message){$("preset-status").textContent=message;}
function listPresets(preferred=presetChoice.value){
  const options=[...starterPresets,...(currentPromptPresets()??[])].map(row=>{
    const option=document.createElement("option");
    option.value=row.title;option.textContent=row.title;return option;
  });
  presetChoice.replaceChildren(...options);
  if(options.some(option=>option.value===preferred))presetChoice.value=preferred;
  presetRemove.hidden=starterPresets.some(row=>row.title===presetChoice.value);
}
function writePromptPresets(rows){
  try{window.localStorage.setItem(promptPresetKey,JSON.stringify(rows));return true;}
  catch{presetSay("Could not store presets in this browser. Nothing changed.");return false;}
}
$("preset-use").addEventListener("click",()=>{
  const composer=$("instruction");
  if(composer.disabled){presetSay("Open an editable current project before inserting a preset.");return;}
  const row=[...starterPresets,...(currentPromptPresets()??[])].find(x=>x.title===presetChoice.value);
  if(!row){listPresets();presetSay("That preset is unavailable. Choose a prompt again.");return;}
  if(composer.value.trim()&&composer.value!==row.prompt){
    presetSay("Your draft is still in chat. Clear it before inserting a different preset.");return;
  }
  composer.value=row.prompt;
  composer.dispatchEvent(new Event("input",{bubbles:true}));
  presetSay("Text inserted. Edit it or choose Preview when ready.");
  composer.focus();
});
$("preset-save").addEventListener("click",()=>{
  const composer=$("instruction"), title=presetText(presetTitle.value,40), prompt=presetText(composer.value,200);
  if(composer.disabled){presetSay("Open an editable current project before saving a preset.");return;}
  if(!title||!prompt){presetSay("Enter a name and one short, single-line instruction in chat.");return;}
  const current=currentPromptPresets();
  if(!current){presetSay("Stored presets are unavailable. Built-in prompts can still be used.");return;}
  if([...starterPresets,...current].some(row=>row.title.toLowerCase()===title.toLowerCase())){
    presetSay("That name is already used. Enter a different name.");return;
  }
  if(current.length===20){presetSay("Up to 20 presets fit here. Remove one before saving another.");return;}
  if(!writePromptPresets([...current,{title,prompt}]))return;
  composer.dispatchEvent(new Event("input",{bubbles:true}));
  presetTitle.value="";listPresets(title);presetSay("Preset saved in this browser. The model is unchanged.");
});
presetRemove.addEventListener("click",()=>{
  const rows=currentPromptPresets(), title=presetChoice.value;
  if(!rows?.some(row=>row.title===title)){
    listPresets();presetSay("That saved preset is unavailable.");return;
  }
  if(!writePromptPresets(rows.filter(row=>row.title!==title)))return;
  listPresets();presetSay("Saved preset removed. The model is unchanged.");
});
presetChoice.addEventListener("change",()=>{presetRemove.hidden=starterPresets.some(row=>row.title===presetChoice.value);});
window.addEventListener("storage",event=>{if(event.key===promptPresetKey||event.key===null)listPresets();});
listPresets();
// End prompt presets.
action("restore-form","Restoring the selected revision…",()=>send(route("/restore"),{revision:Number($("restore-revision").value)}));
const partitionMode=$("partition-mode"), partitionChoice=$("partition-choice"), partitionAxis=$("partition-axis");
const partitionForm=$("partition-add"), partitionChange=$("partition-change");
const partitionStatus=$("partition-status");
const partitionIntro=$("partition-tools").querySelector(".partition-note");
const partitionDefaultIntro=partitionIntro.textContent;
let partitionModeBeforeSpanning=null;
function partitionSay(message,error=false){
  partitionStatus.textContent=message;
  partitionStatus.dataset.error=String(error);
}
function refreshPartitionAxis(){
  const axis=partitionAxis.value.toUpperCase(), across=axis==="X"?"Y":"X";
  $("partition-start-label").textContent="Start "+axis;
  $("partition-end-label").textContent="End "+axis;
  $("partition-center-label").textContent="Centerline "+across;
  $("partition-door-center-label").textContent="Center "+axis;
}
function refreshPartitionDoor(){
  const enabled=$("partition-with-door").checked;
  $("partition-door-fields").hidden=!enabled;
  for(const control of $("partition-door-fields").querySelectorAll("input"))control.disabled=!enabled;
}
function refreshPartitionChoice(){
  const p=(project?.model.partitions||[]).find(p=>p.id===partitionChoice.value);
  $("partition-apply").disabled=!p;
  $("partition-shift-help").textContent=p?.doorway?
    `${p.doorway.id} is at ${p.doorway.center} mm on ${p.axis.toUpperCase()}. Positive increases the coordinate.`:"";
}
function refreshPartitionMode(){
  const authoredParts=project?.model?.partitions||[];
  const spanning=!isHistorical(project)&&authoredParts.some(p=>p.topology==="spanning");
  const tee=spanning&&authoredParts.some(p=>p.topology==="branch");
  for(const option of partitionMode.options){
    option.hidden=option.disabled=spanning&&option.value!=="move";
  }
  if(spanning){
    partitionModeBeforeSpanning??=partitionMode.value||"add";
    partitionMode.value="move";
  }else if(partitionModeBeforeSpanning!==null){
    partitionMode.value=partitionModeBeforeSpanning;
    partitionModeBeforeSpanning=null;
  }
  partitionIntro.textContent=tee?
    "Both authored dividers stay fixed. Choose the doorway to move without changing the exterior.":
    spanning?"The authored divider stays fixed. Move its doorway without changing the exterior.":partitionDefaultIntro;
  const mode=partitionMode.value, isAdd=mode==="add", isMove=mode==="move";
  const list=(project?.model.partitions||[]).filter(p=>!isMove||p.doorway);
  const selected=partitionChoice.value;
  partitionForm.hidden=!isAdd;
  partitionChange.hidden=isAdd;
  $("partition-move-fields").hidden=!isMove;
  $("partition-shift").disabled=!isMove;
  $("partition-remove-note").hidden=mode!=="remove";
  $("partition-apply").textContent=isMove?"Move doorway":"Remove partition";
  partitionChoice.replaceChildren(...(list.length?list.map(p=>new Option(
    tee?`${p.doorway.id} · ${p.topology==="branch"?"Branch":"Main divider"} ${p.id}`:"Partition "+p.id,p.id)):
    [new Option(isMove?"No partitions with doorways":"No partitions","")]));
  if(list.some(p=>p.id===selected))partitionChoice.value=selected;
  refreshPartitionChoice();
}
partitionAxis.addEventListener("change",refreshPartitionAxis);
$("partition-with-door").addEventListener("change",refreshPartitionDoor);
partitionChoice.addEventListener("change",refreshPartitionChoice);
partitionMode.addEventListener("change",()=>{partitionSay("");refreshPartitionMode();});
async function mutatePartition(path,payload,success,onSuccess=()=>{}){
  if(busy||!project||isHistorical(project))return;
  setBusy(true);partitionSay("Checking the geometry…");
  try{
    const next=await send(route(path),{revision:project.revision,...payload});
    await load(next);
    onSuccess();
    partitionSay(success);
  }catch(error){partitionSay(error.message,true);}
  finally{setBusy(false);}
}
partitionForm.addEventListener("submit",e=>{
  e.preventDefault();
  const form=new FormData(partitionForm), num=k=>Number(form.get(k));
  const partition={id:form.get("id").trim().toUpperCase(),axis:form.get("axis"),start:num("start"),end:num("end"),
    centerline:num("centerline"),thickness:num("thickness"),height:num("height")};
  if($("partition-with-door").checked)partition.doorway={id:form.get("door_id").trim().toUpperCase(),center:num("door_center"),width:num("door_width"),height:num("door_height")};
  mutatePartition("/partitions",{partition},"Partition "+partition.id+" added. Exterior unchanged.",()=>{
    partitionForm.reset();refreshPartitionAxis();refreshPartitionDoor();
  });
});
partitionChange.addEventListener("submit",e=>{
  e.preventDefault();
  const id=partitionChoice.value;if(!id)return;
  const root="/partitions/"+encodeURIComponent(id);
  if(partitionMode.value==="move"){
    const shift=$("partition-shift");
    mutatePartition(root+"/doorway",{delta_mm:Number(shift.value)},"Doorway moved. Exterior unchanged.",()=>{shift.value="";});
  }else if(partitionMode.value==="remove"){
    mutatePartition(root+"/remove",{},"Partition "+id+" removed. Earlier revisions are unchanged.");
  }
});
const pickInputs=["picked-first","picked-second","picked-part","picked-door","picked-height","picked-door-height"];
let pickEpoch=0,pickDrawing=null,pickReview=null;
function pickEligible(){return Boolean(project?.source?.dxf_shell_review&&project.policy?.exterior_locked&&!isHistorical(project));}
function pickNote(note="",error=false){
  $("picked-status").textContent=note;
  $("picked-status").dataset.error=String(error);
}
function pickPayload(){
  if(!pickEligible()||!pickDrawing||pickDrawing.file!==$("picked-file").files[0])return null;
  const [a,b,p,d,h,H]=pickInputs.map(k=>$(k).value.trim());
  if(!pickDrawing.ids.has(a)||!pickDrawing.ids.has(b)||a===b||
     !/^P[0-9]{1,4}$/i.test(p)||!/^D[0-9]{1,4}$/i.test(d)||
     !/^[0-9]{4}$/.test(h)||!/^[0-9]{4}$/.test(H))return null;
  return {revision:project.revision,dxf_base64:pickDrawing.encoded,piece_indices:[Number(a),Number(b)],
          partition_id:p.toUpperCase(),door_id:d.toUpperCase(),height_mm:Number(h),door_height_mm:Number(H)};
}
function syncPickedInterior(){
  const ok=pickEligible();
  $("picked-interior").hidden=!ok;
  $("picked-file").disabled=busy||!ok;
  $("picked-inspect").disabled=busy||!ok||!$("picked-file").files[0];
  $("picked-fields").hidden=!pickDrawing;
  for(const id of pickInputs)$(id).disabled=busy||!ok;
  $("picked-review").disabled=busy||!pickPayload();
  $("picked-save").disabled=busy||!ok||!pickReview;
  $("picked-cancel").disabled=busy||!pickReview;
  $("picked-confirm").hidden=!pickReview;
}
function dropPickedReview(){pickEpoch++;pickReview=null;pickNote();syncPickedInterior();}
function resetPickedInterior(){
  pickDrawing=null;
  $("picked-file").value="";
  dropPickedReview();
}
$("picked-file").addEventListener("change",()=>{pickDrawing=null;dropPickedReview();});
for(const id of pickInputs)$(id).addEventListener("input",dropPickedReview);
$("picked-inspect").addEventListener("click",async()=>{
  const file=$("picked-file").files[0];
  if(busy||!file||!pickEligible())return;
  pickDrawing=null;dropPickedReview();
  const serial=pickEpoch,id=project.id,rev=project.revision;
  const live=()=>pickEpoch===serial&&project?.id===id&&project?.revision===rev&&$("picked-file").files[0]===file;
  setBusy(true);pickNote("Inspecting the original linework…");
  try{
    if(file.size>1024*1024)throw Error("Choose one ASCII DXF no larger than 1 MiB.");
    const raw=await file.arrayBuffer(), encoded=await localFileBase64(file);
    if(!live())return;
    const report=await request("/api/dxf-inspection",{method:"POST",headers:{"Content-Type":"application/dxf"},body:raw});
    if(!live())return;
    if(report.kind!=="dxf_linework_evidence"||!Array.isArray(report.whole_mm_rectangles)||!Array.isArray(report.layers))
      throw Error("No supported DXF rectangles were measured.");
    const shell=project.source.dxf_shell_review, ignore=new Set([shell.outer.index,shell.inner.index]);
    const visible=new Set(report.layers.filter(l=>!l.source_off&&!l.source_frozen).map(l=>l.name));
    const pieces=report.whole_mm_rectangles.filter(p=>Number.isInteger(p.index)&&!ignore.has(p.index)&&visible.has(p.layer)&&
                 Array.isArray(p.bounds_mm)&&p.bounds_mm.length===4&&p.bounds_mm.every(Number.isSafeInteger));
    if(pieces.length<2)throw Error("The file needs two visible wall pieces apart from the shell contours.");
    pickDrawing={file,encoded,ids:new Set(pieces.map(p=>String(p.index)))};
    for(const sel of ["picked-first","picked-second"]){
      $(sel).replaceChildren(new Option("Select a visible rectangle",""),...pieces.map(p=>{
        const [x,y,X,Y]=p.bounds_mm,[ox,oy]=shell.outer.bounds_mm;
        return new Option(`#${p.index} · ${p.layer} · X ${x-ox}–${X-ox}, Y ${y-oy}–${Y-oy} mm`,String(p.index));
      }));
    }
    pickNote("Select the two pieces by their local positions. Nothing was saved.");
  }catch(error){if(live())pickNote(error.message,true);}
  finally{setBusy(false);syncPickedInterior();}
});
$("picked-review").addEventListener("click",async()=>{
  const payload=pickPayload();
  if(busy||!payload)return;
  dropPickedReview();
  const serial=pickEpoch,id=project.id;
  const live=()=>pickEpoch===serial&&project?.id===id&&project?.revision===payload.revision;
  setBusy(true);pickNote("Checking the measured gap…");
  try{
    const r=await send(route("/dxf-interior/propose"),payload);
    if(!live())return;
    const p=r.operation?.partition,d=p?.doorway;
    if(r.kind!=="dxf_interior_review"||r.id!==id||r.revision!==payload.revision||r.committed!==false||
       !/^[0-9a-f]{64}$/.test(r.review_token||"")||p?.id!==payload.partition_id||d?.id!==payload.door_id||
       r.preview?.layer_id!==`partition_${p.id.toLowerCase()}`)
      throw Error("Reviewed measurements do not match the selection.");
    pickReview={id,payload,token:r.review_token};
    $("picked-dimensions").textContent=`${p.id} · ${p.axis.toUpperCase()} ${p.start}–${p.end} mm · ${p.thickness} mm thick · ${p.height} mm high. ${d.id} · center ${d.center} mm · ${d.width} × ${d.height} mm clear.`;
    pickNote("Preview only. Exterior and project history are unchanged.");
  }catch(error){if(live())pickNote(error.message,true);}
  finally{setBusy(false);syncPickedInterior();}
});
$("picked-cancel").addEventListener("click",()=>{
  if(busy)return;
  dropPickedReview();
  pickNote("Preview canceled. Nothing was saved.");
  $("picked-review").focus();
});
$("picked-save").addEventListener("click",async()=>{
  const r=pickReview;
  if(busy||!r||!pickEligible()||r.id!==project.id||
     JSON.stringify(r.payload)!==JSON.stringify(pickPayload()))return;
  const serial=pickEpoch;
  setBusy(true);
  try{
    const next=await send(route("/dxf-interior/apply"),{...r.payload,review_token:r.token});
    if(pickEpoch!==serial||project?.id!==r.id)return;
    if(next.id!==r.id||next.revision!==r.payload.revision+1)throw Error("Saved revision no longer matches the review.");
    await load(next);
    pickNote("Partition added. The exterior remains locked.");
  }catch(error){if(pickEpoch===serial)pickNote(error.message,true);}
  finally{setBusy(false);syncPickedInterior();}
});

const measurePanel=$("measure-tools"), measureA=$("measure-first"), measureB=$("measure-second");
const measureStatus=$("measure-status"), measureRun=$("measure-run");
let measureCatalog=[], measureSerial=0;
const measureNumber=new Intl.NumberFormat(undefined,{maximumFractionDigits:4});
function measureSay(message,error=false){
  measureStatus.textContent=message;
  measureStatus.dataset.error=String(error);
  delete measureStatus.dataset.distanceMm;
}
function refreshMeasureChoices(){
  const current=[measureA.value,measureB.value];
  const visible=measureCatalog.filter(v=>visibility.get(v.layer));
  for(const [i,select] of [measureA,measureB].entries()){
    select.replaceChildren(new Option("Choose a vertex",""),...visible.map(v=>new Option(
      layerLabel(v.layer)+" · "+v.world_mm.map(n=>measureNumber.format(n)).join(", ")+" mm",v.id)));
    select.value=visible.some(v=>v.id===current[i])?current[i]:"";
  }
  measureRun.disabled=!measureA.value||!measureB.value||measureA.value===measureB.value;
  if(current.some((id,i)=>id&&id!==[measureA.value,measureB.value][i])){
    measureSerial++;measureSay("A selected point is hidden. Select two visible points again.");
  }
  return visible;
}
function closeMeasure(){
  measureSerial++;measureCatalog=[];measurePanel.hidden=true;
  $("view-measure").setAttribute("aria-expanded","false");
  measureA.value="";measureB.value="";
  measureSay("Select two native CAD vertices.");refreshMeasureChoices();
}
$("view-measure").addEventListener("click",async()=>{
  if(!project||busy)return;
  if(!measurePanel.hidden){closeMeasure();draw();return;}
  setSectionOpen(false);
  measurePanel.hidden=false;$("view-measure").setAttribute("aria-expanded","true");
  measureSay("Finding CAD vertices for this revision…");
  const token=++measureSerial;
  try{
    const data=await request(route("/vertices")+"?revision="+project.revision);
    if(token!==measureSerial)return;
    measureCatalog=data.vertices;
    refreshMeasureChoices();
    measureSay("Select two native CAD vertices. Revision "+data.source_revision+".");
    draw();
  }catch(e){if(token===measureSerial)measureSay(e.message,true);}
});
function changedMeasurement(){
  measureSerial++;
  measureRun.disabled=!measureA.value||!measureB.value||measureA.value===measureB.value;
  measureSay(measureRun.disabled?"Select two distinct native CAD vertices.":"Two vertices selected. Get distance to verify.");
  draw();
}
for(const select of [measureA,measureB])select.addEventListener("change",changedMeasurement);
$("measure-clear").addEventListener("click",()=>{measureA.value="";measureB.value="";changedMeasurement();});
$("measure-form").addEventListener("submit",async e=>{
  e.preventDefault();if(!project||busy||measureRun.disabled)return;
  const token=++measureSerial;
  measureRun.disabled=true;measureSay("Measuring exact model points…");
  try{
    const query=new URLSearchParams({revision:String(project.revision),first_id:measureA.value,second_id:measureB.value});
    const data=await request(route("/measure")+"?"+query);
    if(token!==measureSerial)return;
    const delta=data.delta_mm,f=n=>measureNumber.format(n);
    measureSay(`Distance: ${f(data.distance_mm)} mm · ΔX ${f(delta.x)}, ΔY ${f(delta.y)}, ΔZ ${f(delta.z)} mm · Revision ${data.source_revision}`);
    measureStatus.dataset.distanceMm=data.distance_mm;
  }catch(err){if(token===measureSerial)measureSay(err.message,true);}
  finally{if(token===measureSerial)measureRun.disabled=!measureA.value||!measureB.value||measureA.value===measureB.value;}
});
function projector(){
  const {width:w,height:h}=canvas;
  const m=modelDimensions(project.model),c=Math.cos(azimuth),s=Math.sin(azimuth),v=Math.cos(elevation),t=Math.sin(elevation);
  const scale=frameFocus?Math.min(w/(2.5*frameFocus.width),h/(2.4*frameFocus.height)):
    fitFrameElevation ? .78*Math.min(w/(Math.abs(c)*m.length+Math.abs(s)*m.depth),h/(m.height+m.slab)) :
    .74*Math.min(w,h)/Math.max(Math.hypot(m.length,m.depth),m.height);
  return ([a,b,z])=>{
    const x=a-(frameFocus?.x??m.length/2),y=b-(frameFocus?.y??m.depth/2);z-=frameFocus?.z??m.height/2;
    const flat=x*s+y*c;
    return [w/2+scale*(x*c-y*s),h/2-scale*(z*v+flat*t),flat*v-z*t];
  };
}
function drawMeasure(projectPoint){
  if(measurePanel.hidden)return;
  const picks=[measureA.value,measureB.value];
  const selected=[];
  for(const v of measureCatalog){
    if(!visibility.get(v.layer))continue;
    const [x,y]=projectPoint(v.world_mm);const i=picks.indexOf(v.id);
    ctx.beginPath();ctx.arc(x,y,i<0?3.3:7,0,Math.PI*2);
    ctx.fillStyle=i<0?"#295d50":"#ffbf51";ctx.fill();
    if(i>=0)selected[i]=[x,y];
  }
  if(selected[0]&&selected[1]){
    ctx.beginPath();ctx.moveTo(...selected[0]);ctx.lineTo(...selected[1]);ctx.strokeStyle="#9b5d04";ctx.lineWidth=2.4;ctx.stroke();
  }
}
function pickMeasure(e){
  if(measurePanel.hidden||!project||!measureCatalog.length)return;
  const box=canvas.getBoundingClientRect(),projectPoint=projector();
  const candidates=measureCatalog.filter(v=>visibility.get(v.layer)).map(v=>{
    const [x,y,z]=projectPoint(v.world_mm);
    return {v,z,pixels:Math.hypot(box.left+x/canvas.width*box.width-e.clientX,box.top+y/canvas.height*box.height-e.clientY)};
  }).filter(v=>v.pixels<=15).sort((a,b)=>a.pixels-b.pixels||a.z-b.z);
  if(!candidates.length){measureSay("No CAD vertex nearby. Try a marked point or use the list.");return;}
  const id=candidates[0].v.id;
  if(!measureA.value||measureB.value){measureA.value=id;measureB.value="";}
  else if(id!==measureA.value)measureB.value=id;
  changedMeasurement();
}
function draw(){
  if(!ctx)return;
  const {width:w,height:h}=canvas;
  ctx.clearRect(0,0,w,h);if(!meshes.length)return;
  const projectPoint=projector();
  const faces=[];
  const proposed=showProposedGeometry?proposalMeshes():new Map();
  const savedByLayer=new Map(meshes.map(mesh=>[layerId(mesh),mesh]));
  for(const [id,p] of new Map([...savedByLayer,...proposed])){
    const proposal=proposed.has(id);
    if(!visibility.get(id)&&!proposal)continue;
    const highlight=id===selectedLayer, isGlass=isGlazingLayer(id);
    const q=p.vertices.map(projectPoint);
    for(const i of p.triangles){
      const pts=i.map(j=>q[j]); const [A,B,C]=i.map(j=>p.vertices[j]);
      const U=B.map((v,j)=>v-A[j]),V=C.map((v,j)=>v-A[j]),N=[U[1]*V[2]-U[2]*V[1],U[2]*V[0]-U[0]*V[2],U[0]*V[1]-U[1]*V[0]],length=Math.hypot(...N)||1;
      const light=Math.round(149+39*Math.abs((N[0]*.3+N[1]*.35+N[2]*.68)/length)-(p.name==="slab"?25:0));
      faces.push({pts,depth:pts.reduce((a,b)=>a+b[2],0)/3,isGlass,color:proposal?`rgb(${Math.min(255,light+60)},${light+17},${light-59})`:
        isGlass?(highlight?"rgba(47,163,197,.54)":"rgba(67,175,208,.22)"):
        highlight?`rgb(${light-35},${light-6},${light+28})`:
        isFrameLayer(id)?`rgb(${light+32},${light-20},${light-62})`:
        isRoomRoofLayer(id)?`rgb(${light-35},${light-48},${light-26})`:
        isPartitionLayer(id)?`rgb(${light+39},${light+23},${light+4})`:`rgb(${light-6},${light+4},${light+15})`});
    }
  }
  faces.sort((a,b)=>b.depth-a.depth);
  for(const f of faces){
    ctx.beginPath();f.pts.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.closePath();
    ctx.fillStyle=ctx.strokeStyle=f.color;ctx.lineWidth=.7;ctx.fill();
    if(!f.isGlass)ctx.stroke();
  }
  drawMeasure(projectPoint);
  drawV4DoorPairMarks(projectPoint);
}
let drag=null,dragStart=null,dragged=false;
if(ctx){
  canvas.addEventListener("pointerdown",e=>{if(meshes.length){drag=[e.clientX,e.clientY];dragStart=drag;dragged=false;canvas.setPointerCapture(e.pointerId);}});
  canvas.addEventListener("pointermove",e=>{if(!drag)return;if(Math.hypot(e.clientX-dragStart[0],e.clientY-dragStart[1])>4)dragged=true;if(!dragged)return;manualCamera();azimuth+=(e.clientX-drag[0])*.012;elevation=Math.min(1.4,Math.max(.13,elevation+(e.clientY-drag[1])*.01));drag=[e.clientX,e.clientY];draw();});
  canvas.addEventListener("pointerup",e=>{if(drag&&!dragged)pickMeasure(e);drag=null;dragStart=null;});
  canvas.addEventListener("pointercancel",()=>{drag=null;dragStart=null;});
  canvas.addEventListener("keydown",e=>{if(!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(e.key)||!meshes.length)return;e.preventDefault();manualCamera();azimuth+=e.key==="ArrowLeft"?-.16:e.key==="ArrowRight"?.16:0;elevation=Math.min(1.4,Math.max(.13,elevation+(e.key==="ArrowUp"?.09:e.key==="ArrowDown"?-.09:0)));draw();});
}

// BEGIN saved model view data
const modelViewOrientation=Object.freeze({
  iso:Object.freeze([INITIAL_AZIMUTH,INITIAL_ELEVATION]),plan:Object.freeze([0,Math.PI/2]),front:Object.freeze([0,0])
});
const modelViewPrefix="archi.model-views.v1.";
const maxModelViews=12,maxModelViewLayers=128,maxModelViewBytes=120000;
function modelViewProjectId(id){return typeof id==="string"&&/^[0-9a-f]{32}$/.test(id);}
function modelViewName(value){
  if(typeof value!=="string"||value.length>80)return null;
  const clean=value.trim().normalize("NFC");
  return clean.length>0&&clean.length<=40&&!/[\p{C}\p{Zl}\p{Zp}]/u.test(clean)?clean:null;
}
function modelViewNameKey(name){return name.toLowerCase();}
function modelViewLayerId(id){return typeof id==="string"&&/^[a-z0-9_][a-z0-9_-]{0,79}$/.test(id);}
function modelViewExactKeys(obj,keys){
  return obj!==null&&typeof obj==="object"&&!Array.isArray(obj)&&
    Object.keys(obj).length===keys.length&&keys.every(key=>Object.hasOwn(obj,key));
}
function modelViewLayerMap(rows){
  if(!Array.isArray(rows)||!rows.length||rows.length>maxModelViewLayers)return null;
  const output=new Map();
  for(const entry of rows){
    if(!Array.isArray(entry)||entry.length!==2||!modelViewLayerId(entry[0])||
        typeof entry[1]!=="boolean"||output.has(entry[0]))return null;
    output.set(entry[0],entry[1]);
  }
  return [...output.values()].some(Boolean)?output:null;
}
function modelViewDecode(raw,projectId){
  if(!modelViewProjectId(projectId))return null;
  if(raw===null)return [];
  if(typeof raw!=="string"||raw.length>maxModelViewBytes)return null;
  try{
    const item=JSON.parse(raw);
    if(!modelViewExactKeys(item,["version","project","views"])||item.version!==1||item.project!==projectId||
        !Array.isArray(item.views)||item.views.length>maxModelViews)return null;
    const names=new Set();
    for(const row of item.views){
      if(!modelViewExactKeys(row,["name","camera","layers"])||!modelViewName(row.name)||
          row.name!==modelViewName(row.name)||typeof row.camera!=="string"||!Object.hasOwn(modelViewOrientation,row.camera)||
          !modelViewLayerMap(row.layers))return null;
      const key=modelViewNameKey(row.name);
      if(names.has(key))return null;
      names.add(key);
    }
    return item.views;
  }catch{return null;}
}
function modelViewResolve(layers,currentIds){
  const old=modelViewLayerMap(layers);
  if(!old||!Array.isArray(currentIds)||!currentIds.length||currentIds.length>maxModelViewLayers||
      !currentIds.every(modelViewLayerId)||new Set(currentIds).size!==currentIds.length)return null;
  if(!currentIds.some(id=>old.has(id)))return null;
  const next=new Map(currentIds.map(id=>[id,old.get(id)??true]));
  if(![...next.values()].some(Boolean))return null;
  const current=new Set(currentIds);
  return {next,retired:[...old.keys()].filter(id=>!current.has(id)).length,
    introduced:currentIds.filter(id=>!old.has(id)).length};
}
// END saved model view data
const modelViewPanel=$("model-views"), modelViewChoice=$("model-view-choice"), modelViewTitle=$("model-view-title");
let modelViewOwner=null;
function modelViewSay(message){$("model-view-status").textContent=message;}
function readModelViews(pid){
  if(!modelViewProjectId(pid))return null;
  try{return modelViewDecode(window.localStorage.getItem(modelViewPrefix+pid),pid);}catch{return null;}
}
function writeModelViews(pid,views){
  if(!modelViewProjectId(pid))return false;
  try{
    const raw=JSON.stringify({version:1,project:pid,views});
    if(modelViewDecode(raw,pid)===null)return false;
    if(views.length)window.localStorage.setItem(modelViewPrefix+pid,raw);
    else window.localStorage.removeItem(modelViewPrefix+pid);
    return true;
  }catch{return false;}
}
function fixedModelViewCamera(){
  if(fitFrameElevation||frameFocus)return null;
  for(const [id,[a,e]] of Object.entries(modelViewOrientation)){
    if($("view-"+id).getAttribute("aria-pressed")==="true"&&azimuth===a&&elevation===e)return id;
  }
  return null;
}
function modelViewAvailable(){
  return Boolean(ctx&&project&&modelViewProjectId(project.id)&&layerData.length&&!isHistorical(project));
}
function modelViewCanUse(){
  return modelViewAvailable()&&viewerMode==="model"&&!busy&&!reviewedChat&&!showProposedGeometry&&
    !snapshotReview&&!courtyardReview&&!underlayReview&&!restoreReview&&!pdfWidthReview;
}
function refreshModelViewPanel(preferred=modelViewChoice.value){
  const pid=modelViewAvailable()?project.id:null;
  if(pid!==modelViewOwner){
    modelViewOwner=pid;modelViewPanel.open=false;modelViewTitle.value="";preferred="";modelViewSay("");
  }
  modelViewPanel.hidden=!pid;
  const views=pid?readModelViews(pid):[];
  modelViewChoice.replaceChildren(new Option(views===null?"Saved views unavailable":views.length?"Choose a saved view":"No saved views",""));
  for(const view of views??[])modelViewChoice.add(new Option(view.name,view.name));
  if(views?.some(view=>view.name===preferred))modelViewChoice.value=preferred;
  modelViewChoice.disabled=!views?.length;
  $("model-view-open").disabled=$("model-view-remove").disabled=!modelViewChoice.value;
  $("model-view-save").disabled=views===null;
  if(pid&&modelViewPanel.open&&views===null)modelViewSay("Saved views in this browser could not be read. Nothing changed.");
  refreshContents();
}
modelViewPanel.addEventListener("toggle",()=>{if(modelViewPanel.open)refreshModelViewPanel();});
modelViewChoice.addEventListener("change",()=>refreshModelViewPanel());
$("model-view-save").addEventListener("click",()=>{
  if(!modelViewCanUse()){modelViewSay("Return to the latest saved Model and close any active preview first.");return;}
  const name=modelViewName(modelViewTitle.value), camera=fixedModelViewCamera();
  if(!name){modelViewSay("Enter a view name of up to 40 characters.");return;}
  if(!camera){modelViewSay("Choose Iso, Top or Front before saving. Orbit positions aren’t saved.");return;}
  const layers=layerData.map(({id})=>[id,Boolean(visibility.get(id))]);
  if(!modelViewLayerMap(layers)){modelViewSay("Show at least one supported layer before saving.");return;}
  const pid=project.id,views=readModelViews(pid);
  if(views===null){modelViewSay("Saved views in this browser could not be read. Nothing changed.");return;}
  if(views.some(view=>modelViewNameKey(view.name)===modelViewNameKey(name))){
    modelViewSay("That view name is already used for this project.");return;
  }
  if(views.length===maxModelViews){modelViewSay("This project has 12 saved views. Remove one first.");return;}
  if(!writeModelViews(pid,[...views,{name,camera,layers}])){
    modelViewSay("The browser could not save the view. Nothing changed.");return;
  }
  modelViewTitle.value="";refreshModelViewPanel(name);
  modelViewSay("View saved in this browser. The model is unchanged.");
});
$("model-view-open").addEventListener("click",()=>{
  if(!modelViewCanUse()){modelViewSay("Return to the latest saved Model and close any active preview first.");return;}
  const view=readModelViews(project.id)?.find(row=>row.name===modelViewChoice.value);
  if(!view){refreshModelViewPanel();modelViewSay("That saved view is unavailable.");return;}
  const state=modelViewResolve(view.layers,layerData.map(({id})=>id));
  if(!state){modelViewSay("This view no longer matches the available layers. Nothing changed.");return;}
  visibility=state.next;selectedLayer=null;isolatedLayer=null;preIsolate=null;
  cameraPreset(view.camera,...modelViewOrientation[view.camera]);
  updateLayers();
  modelViewSay("View opened. "+(state.retired||state.introduced?"Current layers were matched by ID; new layers are visible. ":"")+"The model is unchanged.");
});
$("model-view-remove").addEventListener("click",()=>{
  if(!modelViewCanUse()){modelViewSay("Return to the latest saved Model and close any active preview first.");return;}
  const pid=project.id,views=readModelViews(pid),selected=modelViewChoice.value;
  if(!views?.some(row=>row.name===selected)){
    refreshModelViewPanel();modelViewSay("That saved view is unavailable.");return;
  }
  if(!writeModelViews(pid,views.filter(row=>row.name!==selected))){
    modelViewSay("The browser could not remove the view. Nothing changed.");return;
  }
  refreshModelViewPanel("");
  modelViewSay("Saved view removed. The model is unchanged.");
});
window.addEventListener("storage",event=>{
  if(modelViewOwner&&event.key===modelViewPrefix+modelViewOwner)refreshModelViewPanel();
});

const resumeParams=new URL(window.location.href).searchParams;
const resumeProject=resumeParams.get("project"),resumeRevision=resumeParams.get("revision");
// Finish initializing later feature controllers before setBusy touches them.
if(resumeProject&&/^[a-f0-9]{32}$/.test(resumeProject))queueMicrotask(()=>{
  if(resumeRevision===null)openSavedProject(resumeProject);
  else if(resumeParams.getAll("revision").length===1&&/^[1-9][0-9]{0,10}$/.test(resumeRevision))
    openSavedProject(resumeProject,Number(resumeRevision));
  else status("The saved revision link is not valid.",true);
});

/* Exact overhead footprints for the canonical four room-roof wings. */
function roomRoofProjection(graph){
  const roof=graph?.room_roof;
  if(!roof)return [];
  const {overhang_mm:o,inner_rise_mm:rise,vertical_thickness_mm:thickness}=roof;
  const {length:L,depth:D,walk}=graph.input.dimensions_mm;
  const [x1,y1,x2,y2]=graph.court.rect_mm;
  if(roof.profile!=="room-wing-roof-v1"||![o,rise,thickness,L,D,walk].every(v=>Number.isFinite(v)&&v>0))
    throw Error("Unsupported concept room roof projection.");
  const a=-o,b=-o,A=L+o,B=D+o,l=x1-walk,h=y1-walk,r=x2+walk,t=y2+walk;
  const footprints=[[[a,b],[A,b],[r,h],[l,h]],[[A,b],[A,B],[r,t],[r,h]],
    [[A,B],[a,B],[l,t],[r,t]],[[a,B],[a,b],[l,h],[l,t]]];
  const runs=[h-b,A-r,B-t,l-a];
  if(!runs.every(run=>run>0))throw Error("Invalid room roof boundary.");
  return ROOF_WINGS.map((side,i)=>({side,points:footprints[i],pitch:Math.atan(rise/runs[i])*180/Math.PI}));
}

/* Render the validated courtyard-ring-v1 graph in a common world-mm viewport. */
function renderCourtyardPlan(target, graph, {revision, proposed=false, formerEntrance=null,windowProposal=null,frameProposal=false,groupWindows=[],glassProposal=false,roofProposal=false,widthProposal=false,screenProposal=false,snapshotPreview=false,authoringPreview=false,priorCourt=null,roomLinkProposal=false,combinedProposal=false,reference=null,referencePreview=false}={}) {
  const doc=target.ownerDocument, ns='http://www.w3.org/2000/svg';
  const make=(tag,text)=>{const n=doc.createElement(tag);if(text)n.textContent=text;return n;};
  const svg=(tag,attrs,text)=>{const n=doc.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);if(text)n.textContent=text;return n;};
  if(graph?.schema!=='courtyard-ring-v1'||graph.units!=='mm')throw Error('No supported courtyard plan.');
  const dims=graph.input.dimensions_mm, {length:L,depth:D}=dims;
  if(![L,D].every(x=>Number.isFinite(x)&&x>0))throw Error('Invalid plan dimensions.');
  const rect=r=>Array.isArray(r)&&r.length===4&&r.every(Number.isFinite)&&r[0]<r[2]&&r[1]<r[3]&&r[0]>=0&&r[1]>=0&&r[2]<=L&&r[3]<=D;
  if(!rect(graph.court.rect_mm)||![...graph.rooms,...graph.walls,...graph.circulation.bands,...graph.panels].every(s=>rect(s.rect_mm)))throw Error('Invalid courtyard bounds.');
  const roomRoof=roomRoofProjection(graph);
  const pad=Math.max(Math.max(L,D)*.1,(graph.room_roof?.overhang_mm||0)*2), size=pad*.23, format=(n)=>new Intl.NumberFormat('en',{maximumFractionDigits:3}).format(n);
  const label=referencePreview?`Proposed Plan reference · based on revision ${revision} · not saved`:
    authoringPreview?"Measured DXF preview · not yet a project":snapshotPreview?"Archi copy preview · not yet a project":
    priorCourt?`Proposed open court resize · based on revision ${revision} · not saved`:
    roomLinkProposal?`Proposed room-to-room passage · based on revision ${revision} · not saved`:
    screenProposal?`Proposed interior screen change · based on revision ${revision} · not saved`:
    widthProposal?`Proposed aperture width · based on revision ${revision} · not saved`:
    roofProposal?`Proposed room roof · based on revision ${revision} · not saved`:
    glassProposal?`Proposed glazing · based on revision ${revision} · not saved`:
    groupWindows.length?`Proposed two-window move · based on revision ${revision} · not saved`:
    frameProposal?`Proposed timber grid · based on revision ${revision} · not saved`:
    combinedProposal?`Proposed entrance and window · based on revision ${revision} · not saved`:
    windowProposal?`Proposed window aperture · based on revision ${revision} · not saved`:
    formerEntrance?`Proposed entrance move · based on revision ${revision} · not saved`:
    proposed?'Proposed courtyard plan (not saved)':`Courtyard plan · saved revision ${revision}`;
  const heading=make('h2',label);
  const plan=svg('svg',{viewBox:`${-pad} ${-pad} ${L+2*pad} ${D+2*pad}`,
    role:'img','aria-label':label+'. North up. Refer to the plan legend and room list below.'});
  plan.style.cssText='display:block;width:100%;max-height:68vh;background:#fbfaf6;';
  const rr=(r,attrs)=>svg('rect',{x:r[0],y:D-r[3],width:r[2]-r[0],height:r[3]-r[1],...attrs});
  const path=(x,y,xx,yy,attrs)=>svg('line',{x1:x,y1:D-y,x2:xx,y2:D-yy,...attrs});
  const text=(x,y,str,attrs={})=>svg('text',{x,y:D-y,'font-size':size,'text-anchor':'middle','dominant-baseline':'central',fill:'#192c28',...attrs},str);
  const center=r=>[(r[0]+r[2])/2,(r[1]+r[3])/2];
  const draw=(group,r,attrs)=>group.append(rr(r,attrs));
  const panels=svg('g',{}), court=svg('g',{}), canopy=svg('g',{}), ink=svg('g',{}), annotation=svg('g',{});
  plan.append(panels,court,canopy,ink,annotation);
  let referenceToggleLabel=null,referenceNote=null;
  if(reference){
    if(!validateUnderlay(reference))throw Error("Could not draw the saved Plan reference.");
    const colour="#97446e";
    const outline=svg('polygon',{points:reference.points_mm.map(([x,y])=>`${x},${D-y}`).join(' '),
      fill:'none',stroke:colour,'stroke-width':2.4,'stroke-dasharray':'8 5','vector-effect':'non-scaling-stroke',
      'pointer-events':'none','data-plan-reference':'','data-reference-preview':String(referencePreview)});
    annotation.append(outline);
    const toggle=make('input');
    toggle.type='checkbox';toggle.dataset.planReferenceToggle="";
    toggle.checked=target.querySelector('input[data-plan-reference-toggle]')?.checked??true;
    outline.style.display=toggle.checked?'':'none';
    toggle.addEventListener('change',()=>{outline.style.display=toggle.checked?'':'none';});
    referenceToggleLabel=make('label');
    referenceToggleLabel.append(toggle,doc.createTextNode(referencePreview?' Show proposed reference outline':' Show saved reference outline'));
    const [x1,y1,x2,y2]=reference.bounds_mm;
    const clipped=x1<-pad||y1<-pad||x2>L+pad||y2>D+pad;
    referenceNote=make('p',`Dashed magenta: ${referencePreview?"proposed":"saved"} reference only, not wall geometry. Source units: ${reference.source_unit}; 1 source unit = ${format(reference.mm_per_source_unit)} mm. ${reference.transform.rotation_deg}° counterclockwise; offset (${coordinateList(reference.transform.translation_mm)}) mm east/north.`+
      (clipped?" Part lies outside this view. The view remains fitted to the model.":""));
  }
  let roofToggleLabel=null;
  if(roomRoof.length){
    const projections=svg('g',{'data-plan-roof-projection':''});
    for(const wing of roomRoof){
      projections.append(svg('polygon',{points:wing.points.map(([x,y])=>`${x},${D-y}`).join(' '),
        fill:'none',stroke:roofProposal?'#ac570f':'#785284','stroke-width':size/9,
        'stroke-dasharray':`${size*.65} ${size*.33}`,'data-plan-roof-wing':wing.side}));
    }
    plan.insertBefore(projections,ink);
    const roofToggle=make('input');
    roofToggle.type='checkbox';roofToggle.dataset.roomRoofToggle="";
    roofToggle.checked=target.querySelector('input[data-room-roof-toggle]')?.checked??true;
    projections.style.display=roofToggle.checked?'':'none';
    roofToggle.addEventListener('change',()=>{projections.style.display=roofToggle.checked?'':'none';});
    roofToggleLabel=make('label');
    roofToggleLabel.append(roofToggle,doc.createTextNode(' Show room roof projection'));
  }
  for(const floor of graph.panels.filter(p=>p.id.startsWith('floor_')))draw(panels,floor.rect_mm,{fill:'#eee9dd'});
  for(const band of graph.circulation.bands)draw(panels,band.rect_mm,{fill:'#e4ecf3'});
  for(const room of graph.rooms)draw(panels,room.rect_mm,{fill:'#faf0dc'});
  draw(court,graph.court.rect_mm,{fill:priorCourt?'#fff2d8':'#eff5e9',stroke:priorCourt?'#ac570f':'#4c6257','stroke-width':size/14,
    ...(priorCourt?{'data-proposed-court':''}:{'stroke-dasharray':`${size*.33} ${size*.25}`})});
  if(priorCourt)draw(annotation,priorCourt,{fill:'none',stroke:'#6c597d','stroke-width':size/12,'pointer-events':'none','stroke-dasharray':`${size*.45} ${size*.3}`,'data-prior-court':''});
  for(const panel of graph.panels.filter(p=>p.id.startsWith('canopy_')))draw(canopy,panel.rect_mm,{fill:'none',stroke:'#3e5f8d','stroke-width':size/10,'stroke-dasharray':`${size*.42} ${size*.31}`});
  const portals=new Map(graph.portals.map(p=>[p.host,p]));
  const wallColor={fill:'#2b3330'};
  const windows=new Map(), windowNotes=[], roomLinkNotes=[];
  for(const w of graph.windows||[]){
    if(!windows.has(w.host))windows.set(w.host,[]);
    windows.get(w.host).push(w);
  }
  const frames=new Map((graph.window_assemblies||[]).map(f=>[f.opening,f]));
  const glazing=new Map((graph.glazing||[]).map(g=>[g.opening,g]));
  function entryMark(wall,portal,side,caption,closed=false){
    const i=portal.axis==='x'?0:1, [lo,hi]=portal.station_mm, r=[...wall];
    r[i]=lo;r[i+2]=hi;
    const [x,y]=center(r);
    const [dx,dy]={north:[0,1],east:[1,0],south:[0,-1],west:[-1,0]}[side];
    const id=closed?'former-entrance':'current-entrance';
    const overlappingWindow=combinedProposal&&closed&&graph.windows?.some(w=>w.id===windowProposal&&w.host===portal.host&&
      w.center_mm+w.width_mm/2>lo&&w.center_mm-w.width_mm/2<hi);
    if(formerEntrance)draw(annotation,r,{'data-entry-detail':id,fill:closed?(overlappingWindow?'none':'#a94a19'):'#d6f0e6',
      stroke:closed?'#a94a19':'#155b49','stroke-width':size/10,
      'stroke-dasharray':closed?`${size/4} ${size/7}`:'none'});
    const offset=overlappingWindow?.70:.36;
    annotation.append(text(x+dx*pad*offset,y+dy*pad*offset,caption,{'data-plan-entry':id,'data-side':side,
      'font-weight':700,'font-size':formerEntrance?size*.72:size,fill:closed?'#893300':'#155b49'}));
  }
  for(const wall of graph.walls){
    const r=wall.rect_mm,p=portals.get(wall.id), hosted=windows.get(wall.id)||[];
    const {materials,marks}=windowPlanWall(wall,p,hosted);
    for(const piece of materials)draw(ink,piece,{...wallColor,'data-plan-wall':wall.id});
    if(p?.nodes.includes('outdoors'))entryMark(r,p,graph.input.entry_side,formerEntrance?'NEW ENTRY':'ENTRY');
    if(p?.id==="portal_room_link"){
      const [lo,hi]=p.station_mm, i=p.axis==="x"?0:1, gap=[...r];
      gap[i]=lo;gap[i+2]=hi;
      const colour=roomLinkProposal?"#aa4c18":"#155b49";
      const inCut=p.base_mm<1000&&1000<p.base_mm+p.height_mm;
      draw(annotation,gap,{fill:"none",stroke:colour,"stroke-width":size/9,"pointer-events":"none",
        "stroke-dasharray":inCut?"none":`${size*.30} ${size*.22}`,"data-plan-room-link":p.id,
        "data-plan-room-link-mode":inCut?"cut":"projected"});
      const [cx,cy]=center(gap);
      annotation.append(text(cx,cy+size*.85,"PASSAGE",{"font-weight":700,"font-size":size*.62,fill:colour}));
      roomLinkNotes.push(make('p',`Passage between ${roomLinkNames(graph,p)}: ${format(hi-lo)} × ${format(p.height_mm)} mm clear. ${inCut?"Actual opening at the plan cut.":"Projected outline; material remains at the plan cut."} No door or swing.`));
    }
    for(const [idx,mark] of marks.entries()){
      const w=hosted[idx];
      const side=wallSide(w.host), [x,y]=center(mark.footprint), [dx,dy]={north:[0,1],east:[1,0],south:[0,-1],west:[-1,0]}[side];
      const physical=mark.kind==="cut", isProposal=mark.id===windowProposal||groupWindows.includes(mark.id);
      const color=isProposal?"#9a3c08":physical?"#155b49":"#385a82";
      draw(annotation,mark.footprint,{fill:'none',stroke:color,'stroke-width':size/10,
        'stroke-dasharray':physical?'none':`${size*.30} ${size*.22}`,
        'data-plan-window':mark.id,'data-window-host':w.host,'data-plan-window-mode':mark.kind,
        'data-plan-window-proposed':String(isProposal)});
      const stagger=idx>0&&Math.abs(w.center_mm-hosted[idx-1].center_mm)<size*2.5 ? .62 : .38;
      annotation.append(text(x+dx*pad*stagger,y+dy*pad*stagger,`${mark.id}${physical?'':'*'}`,
        {'font-weight':700,'font-size':size*.78,fill:color}));
      const frame=frames.get(mark.id);
      const mode=physical?(frame?"wall opening at cut":"clear opening at cut"):mark.kind==="projected-above"?"* above cut, projected; wall is solid at cut":"* below cut, projected; wall is solid at cut";
      windowNotes.push(make('p',`${mark.id}, ${side} wall: ${mode} · ${format(w.width_mm)} × ${format(w.height_mm)} mm · sill ${format(w.sill_mm)} mm above finished floor.`));
      if(frame){
        const pieces=timberGridAtPlanCut(r,w,frame);
        for(const piece of pieces)draw(annotation,piece,{fill:frameProposal||groupWindows.includes(mark.id)?'#ac570f':'#6e4428',
          'data-plan-frame':mark.id});
        const glass=glazing.get(mark.id);
        windowNotes.push(make('p',`Timber grid ${mark.id}: ${pieces.length?"solid frame material shown where the cut intersects it":"outside the plan cut; see Model or the exterior elevation"}.${glass?"":" No glazing."}`));
        if(glass){
          const panes=glazingAtPlanCut(r,w,frame,glass);
          for(const piece of panes)draw(annotation,piece,{fill:glassProposal||groupWindows.includes(mark.id)?"#b96b11":"#2597ae",
            stroke:glassProposal||groupWindows.includes(mark.id)?"#b96b11":"#2597ae","stroke-width":"1","vector-effect":"non-scaling-stroke",
            "data-plan-glass":mark.id});
          windowNotes.push(make('p',`Glazing ${mark.id}: ${panes.length?`${panes.length} of six panes intersect the plan cut`:"no panes intersect this cut; see Model or the exterior elevation"}.`));
        }
      }
    }
  }
  if(formerEntrance){
    const prior=formerEntrance.portals.find(p=>p.id==='portal_entry');
    const wall=graph.walls.find(w=>w.id===prior?.host);
    if(prior&&wall)entryMark(wall.rect_mm,prior,formerEntrance.input.entry_side,combinedProposal?'OLD ENTRY':'CLOSE ENTRY',true);
  }
  const screen=graph.interior_screen, screenNotes=[];
  if(screen){
    const h=screen.thickness_mm/2, alongX=screen.axis==="x", at=screen.centerline_mm, colour=screenProposal?"#aa4c18":"#685587";
    const rectInAxis=(a,b)=>alongX?[a,at-h,b,at+h]:[at-h,a,at+h,b];
    const below=screen.height_mm<1000, passage=screen.passage, gap=!below&&passage?.height_mm>1000;
    const run=gap?[[screen.start_mm,passage.station_mm-passage.width_mm/2],[passage.station_mm+passage.width_mm/2,screen.end_mm]]:
      [[screen.start_mm,screen.end_mm]];
    for(const [a,b] of run)draw(ink,rectInAxis(a,b),{fill:below?"none":colour,stroke:colour,"stroke-width":size/13,
      "stroke-dasharray":below?`${size*.3} ${size*.25}`:"none","data-plan-screen":"P01",
      "data-screen-mode":below?"projected-below":"cut"});
    const mid=(screen.start_mm+screen.end_mm)/2;
    annotation.append(text(alongX?mid:at+size*.75,alongX?at+size*.75:mid,"P01",{'font-size':size*.76,'font-weight':700,fill:colour}));
    if(gap){
      const d=passage.station_mm;
      annotation.append(text(alongX?d:at-size*.75,alongX?at-size*.75:d,passage.id,
        {'font-size':size*.7,'font-weight':700,fill:colour,"data-plan-screen-passage":passage.id}));
    }
    screenNotes.push(make('p',`P01, ${courtScreenRoom(graph,screen)}: ${below?"screen projected below the plan cut":"nonstructural screen cut shown"}. `+
      (passage?`${passage.id} ${gap?"is an open passage at the cut":"does not open at this cut"}. No door or swing is modeled.`:"No passage.")));
  }
  const rooms=make('ul');
  for(const [idx,room] of graph.rooms.entries()){
    const r=room.rect_mm, [x,y]=center(r), n=idx+1;
    const str=`${n} ${room.name}`;
    const short=str.length*size*.62<=r[2]-r[0]-size*.4?str:String(n);
    annotation.append(text(x,y,short,{'font-weight':650}));
    rooms.append(make('li',`${str} (${room.id.replace('room_','')}) · ${format((r[2]-r[0])/1000)} × ${format((r[3]-r[1])/1000)} m clear · ${format(room.area_mm2/1e6)} m²`));
  }
  annotation.append(text(...center(graph.court.rect_mm),'C',{'font-weight':700}));
  annotation.append(text(L+pad*.47,D+pad*.56,'N',{'font-weight':700}));
  annotation.append(path(L+pad*.47,D+pad*.03,L+pad*.47,D+pad*.38,{stroke:'#192c28','stroke-width':size/10}));
  annotation.append(svg('polygon',{points:`${L+pad*.47},${-pad*.42} ${L+pad*.4},${-pad*.25} ${L+pad*.54},${-pad*.25}`,fill:'#192c28'}));
  const bar=L>=8000?2000:1000, y=-pad*.55;
  annotation.append(path(0,y,bar,y,{stroke:'#192c28','stroke-width':size/8}),text(bar+size*2,y,`${bar/1000} m`));
  const toggle=make('input');toggle.type='checkbox';
  toggle.checked=target.querySelector('input[type=checkbox]')?.checked??true;
  canopy.style.display=toggle.checked?'':'none';
  const toggleLabel=make('label');toggleLabel.append(toggle,doc.createTextNode(' Show canopy projection'));
  toggle.addEventListener('change',()=>{canopy.style.display=toggle.checked?'':'none';});
  const [a,b,c,d]=graph.court.rect_mm;
  const summary=make('p',`C: open-to-sky courtyard · ${format((c-a)/1000)} × ${format((d-b)/1000)} m clear · no floor slab. Covered walk: ${format(graph.circulation.clear_width_mm/1000)} m clear. Exterior entrance: ${graph.input.entry_side}.`);
  const position=measuredCourtPosition(graph);
  let positionDetails=null;
  if(position){
    positionDetails=make('details');
    positionDetails.dataset.measuredCourtDetails="";
    const title=make('summary','Measured court and passage positions');
    const positions=make('ul');
    for(const portal of graph.portals){
      if(portal.id==="portal_room_link")continue;
      const room=graph.rooms.find(r=>portal.nodes.includes(r.id));
      const [lo,hi]=portal.station_mm;
      const label=portal.id==="portal_entry"?"Exterior entrance":`${room?.name||portal.id} to covered walk`;
      positions.append(make('li',`${label}: centre ${format((lo+hi)/2)} mm ${portal.axis==="x"?"east":"north"}, clear width ${format(hi-lo)} mm.`));
    }
    positionDetails.append(title,make('p',measuredPositionLabel(position,format)),
      make('p','Opening stations are measured from the footprint’s southwest corner along the host wall.'),positions);
  }
  const legend=make('p','Plan cut: 1,000 mm above finished floor. Wall gaps show exact clear openings, not door swings. Dashed blue outlines show walk canopy projections. The Plan shows the entire layout; the Layers panel controls the Model view.');
  const roofNote=roomRoof.length?make('p',`${roofProposal?"Amber":"Purple"} dashes show the four room roof wings above the cut. The walk canopy is separate and the courtyard remains open to the sky. Concept geometry only.`):null;
  target.replaceChildren(heading,toggleLabel,...(roofToggleLabel?[roofToggleLabel]:[]),...(referenceToggleLabel?[referenceToggleLabel]:[]),
    plan,legend,...(priorCourt?[make('p','Amber shows the proposed open court. Purple dashes show the saved edge. The exterior enclosure is unchanged.')]:[]),
    ...(roofNote?[roofNote]:[]),...(referenceNote?[referenceNote]:[]),...screenNotes,...roomLinkNotes,...windowNotes,summary,...(positionDetails?[positionDetails]:[]),rooms);
  return plan;
}

// Cross-section of the canonical three-column, two-row frame at the Plan datum.
function glazingAtPlanCut(wall, aperture, frame, glass, cut=1000){
  const {side_gap:s,head_sill_gap:h,reveal:r,depth:d,perimeter:b,mullion:m,transom:t}=frame;
  const {axis,center_mm:c,width_mm:width,height_mm:height,sill_mm:sill}=aperture;
  const {thickness_mm:thickness,edge_gap_mm:gap}=glass;
  const W=width-2*s,H=height-2*h,z=sill+h,u=c-W/2, pw=(W-2*b-2*m)/3, ph=(H-2*b-t)/2;
  if(glass.profile!=="inset-clear-pane-6mm-v1"||thickness!==6||gap!==2||pw<=2*gap||ph<=2*gap)
    throw Error("Unsupported glazing plan detail.");
  const starts=[z+b,z+b+ph+t];
  if(!starts.some(at=>at+gap<cut&&cut<at+ph-gap))return [];
  const j=axis==="x"?1:0, side=wallSide(aperture.host);
  const n=(side==="north"||side==="east"?wall[j+2]-r-d:wall[j]+r)+(d-thickness)/2;
  return [0,1,2].map(i=>{
    const a=u+b+i*(pw+m)+gap,A=a+pw-2*gap;
    return j===1?[a,n,A,n+thickness]:[n,a,n+thickness,A];
  });
}

function timberGridAtPlanCut(wall, aperture, frame, cut=1000){
  const {side_gap:s,head_sill_gap:h,reveal:r,depth:d,perimeter:b,mullion:m,transom:t}=frame;
  const {axis,center_mm:c,width_mm:width,height_mm:height,sill_mm:sill}=aperture;
  const W=width-2*s,H=height-2*h,z=sill+h,u=c-W/2, pane=(W-2*b-2*m)/3, row=(H-2*b-t)/2;
  if(frame.profile!=="timber-grid-3x2-v1"||![s,h,r,d,b,m,t,pane,row].every(v=>Number.isFinite(v)&&v>0))
    throw Error("Unsupported timber grid plan detail.");
  if(cut<=z||cut>=z+H)return [];
  const inPane=(z+b<cut&&cut<z+b+row)||(z+b+row+t<cut&&cut<z+H-b);
  const j=axis==="x"?1:0;
  const side=wallSide(aperture.host);
  const n=side==="north"||side==="east"?wall[j+2]-r-d:wall[j]+r;
  const runs=inPane?[[u,u+b],[u+b+pane,u+b+pane+m],[u+b+2*pane+m,u+b+2*pane+2*m],[u+W-b,u+W]]:[[u,u+W]];
  return runs.map(([a,A])=>j===1?[a,n,A,n+d]:[n,a,n+d,A]);
}

// Project the actual world-mm footprint of one CAD wall at a fixed height.
function windowPlanWall(wall, portal, apertures, cutMm=1000) {
  const r=wall?.rect_mm;
  if(!Array.isArray(r)||r.length!==4||!r.every(Number.isFinite)||!(r[0]<r[2]&&r[1]<r[3]))
    throw Error('Invalid courtyard wall bounds.');
  if(!Number.isFinite(cutMm))throw Error('Invalid plan cut height.');
  const cuts=[], marks=[];
  let axis=null;
  function bound(host, direction, station, bottom, height){
    const span=direction==='x'?0:direction==='y'?1:null;
    const nativeAxis=/^outside_(north|south)$/.test(wall.id)?0:/^outside_(east|west)$/.test(wall.id)?1:null;
    if(host!==wall.id||span===null||(axis!==null&&axis!==span)||(nativeAxis!==null&&nativeAxis!==span)||
      !Array.isArray(station)||station.length!==2||!station.every(Number.isFinite)||
      !(r[span]<station[0]&&station[0]<station[1]&&station[1]<r[span+2])||
      !Number.isFinite(bottom)||!Number.isFinite(height)||!(height>0))
      throw Error('Invalid hosted courtyard aperture.');
    axis=span;const top=bottom+height;
    if(Math.abs(cutMm-bottom)<=1e-6||Math.abs(cutMm-top)<=1e-6)throw Error('The plan plane meets an aperture edge.');
    return bottom<cutMm&&cutMm<top;
  }
  if(portal&&bound(portal.host,portal.axis,portal.station_mm,portal.base_mm,portal.height_mm))cuts.push(portal.station_mm);
  for(const aperture of apertures){
    const {id,host,axis:direction,center_mm:c,width_mm:w,height_mm:h,sill_mm:b}=aperture;
    const span=[c-w/2,c+w/2];
    const physical=bound(host,direction,span,b,h);
    const footprint=[...r];footprint[axis]=span[0];footprint[axis+2]=span[1];
    if(physical)cuts.push(span);
    marks.push({id,footprint,kind:physical?'cut':(cutMm<b?'projected-above':'projected-below'),
      center_mm:c,width_mm:w,height_mm:h,sill_mm:b});
  }
  if(!cuts.length)return {materials:[[...r]],marks};
  cuts.sort((a,b)=>a[0]-b[0]);
  const materials=[];
  let end=r[axis];
  for(const [lo,hi] of cuts){
    if(lo<=end)throw Error('Overlapping courtyard wall openings.');
    const piece=[...r];piece[axis]=end;piece[axis+2]=lo;materials.push(piece);end=hi;
  }
  const tail=[...r];tail[axis]=end;materials.push(tail);
  return {materials,marks};
}

// One sentence, one typed review. Existing native apply endpoints own mutation.
const nc=$("north-chat"), ncForm=$("north-chat-form"), ncInput=$("north-chat-input"),
  ncPreview=$("north-chat-preview"), ncReview=$("north-chat-review"), ncTools=$("north-chat-tools");
const ncPanels=[dividerEdit,northDoorPanel], ncAnchor=document.createComment("North measured tools");
dividerEdit.before(ncAnchor);
let ncSerial=0,ncPending=false,ncQuestion=null,ncApproval=null,ncWall=null;
const ncCompoundActions=$("north-compound-actions"),ncCompoundPrepare=$("north-compound-prepare"),
      ncCompoundApply=$("north-compound-apply");
let ncCompoundDraft=null;
function syncCompoundActions(){
  const state=ncCompoundDraft,enabled=!!state&&ncCurrent(state.active,state.serial)&&
    state.active.project_features?.north_compound_save===true;
  ncCompoundActions.hidden=!enabled;
  ncCompoundPrepare.hidden=!!state?.packet;
  ncCompoundApply.hidden=!state?.packet;
  ncCompoundPrepare.disabled=ncCompoundApply.disabled=!enabled||ncPending||busy;
}

const ncWallButton=$("north-chat-wall"),ncWallPicker=$("north-chat-wall-picker"),ncWallLabel=$("north-chat-wall-selection");
const northWallId="room_divider_north_split",northWallRoomIds=["room_north_west","room_north_east"];
const northWallReference=/\bthis\s+(?:wall|divider|partition)\b/i;
const northWidthRequest=/^(?:(?:can|could|would) +you +)?(?:please +)?make\b/i;
const northWallGrammar=/^(?:(?:can|could|would) +you +)?(?:please +)?(?:move|shift) +this +(?:wall|divider|partition) +(?:by +)?([0-9]{1,5}) *(mm|cm|m) +(?:to +the +)?(east|west)[.?]?$/i;
function northWallTarget(doc){
  if(doc?.project_features?.north_divider_review!==true||!northChatEligible(doc)||doc.policy?.exterior_locked!==true)return null;
  const model=doc.model, walls=model.walls.filter(w=>w.id===northWallId);
  const matching=northWallRoomIds.map(id=>model.rooms.filter(r=>r.id===id));
  if(walls.length!==1||matching.some(rows=>rows.length!==1))return null;
  const rooms=matching.map(rows=>rows[0]);
  const [w,e]=rooms, rect=walls[0].rect_mm;
  if(!Array.isArray(rect)||rect.length!==4||!rect.every(Number.isSafeInteger))return null;
  const [x,y,X,Y]=rect;
  if(!(x<X&&y<Y&&w.rect_mm[2]===x&&e.rect_mm[0]===X&&
    rooms.every(room=>room.rect_mm[1]===y&&room.rect_mm[3]===Y&&typeof room.name==="string"&&
      room.name.length<=32&&room.name.trim()===room.name&&room.name&&!/["\x00-\x1f]/.test(room.name))))return null;
  const names=rooms.map(room=>room.name);
  if(names[0].toLowerCase()===names[1].toLowerCase())return null;
  return {project:doc,id:northWallId,rooms:names,rect:rect.join(","),revision:doc.revision};
}
function exactNorthWall(active,selected){
  const target=northWallTarget(active);
  return !!selected&&!!target&&selected.project===active&&selected.id===target.id&&selected.revision===target.revision&&
    selected.rect===target.rect&&selected.rooms.every((name,i)=>name===target.rooms[i]);
}
function selectedNorthWall(raw,active,selection){
  if(!northWallReference.test(raw))return null;
  if(!exactNorthWall(active,selection))throw Error("Select the North divider in this saved revision before asking to move this wall.");
  const match=raw.length<=240&&!/[\r\n\t]/.test(raw)?northWallGrammar.exec(raw.trim()):null;
  const amount=match?Number(match[1])*({mm:1,cm:10,m:1000}[match[2].toLowerCase()]):0;
  if(!match||!Number.isSafeInteger(amount)||amount<1||amount>30000)
    throw Error("Use one exact east/west offset, like Move this wall 50 mm west.");
  const direction=match[3].toLowerCase(),[west,east]=selection.rooms;
  return {selection,raw,delta:direction==="east"?amount:-amount,
    instruction:'Shift the divider between "'+west+'" and "'+east+'" by '+amount+' mm '+direction+'.'};
}
ncWallButton.addEventListener("click",()=>{
  if(busy||nc.hidden||ncTools.open||ncPending)return;
  const selected=exactNorthWall(project,ncWall),target=northWallTarget(project);
  if(!target)return;
  resetNorthChat();ncWall=selected?null:target;syncNorthChat();
});
function northChatEligible(doc){
  return savedNorthSplit(doc)&&!isHistorical(doc)&&(doc.project_features?.north_revision_compare===true||
    doc.project_features?.north_edit_chat===true&&
    (doc.project_features.north_divider_review===true||doc.project_features.north_walk_door_review===true));
}
function ncSay(s){$("north-chat-status").textContent=s;}
function ncRevoke(q){if(q)discardDividerQuestion(q);}
function resetNorthChat(){
  ncSerial++;ncPending=false;ncApproval=null;ncCompoundDraft=null;syncCompoundActions();ncRevoke(ncQuestion);ncQuestion=null;
  ncReview.replaceChildren();ncReview.hidden=true;ncSay("");
}
function loadNorthChat(doc){
  resetNorthChat();ncWall=null;ncInput.value="";ncTools.open=false;
  nc.hidden=ncTools.hidden=!northChatEligible(doc);
  if(nc.hidden)ncAnchor.after(...ncPanels);
  else{
    ncTools.append(...ncPanels);
    const names=doc.model.rooms.slice(-2).map(r=>r.name);
    const help=[];
    if(doc.project_features.north_divider_review)help.push('Make the "'+names[0]+'" 200 mm wider.',
      'Shift the divider between "'+names[0]+'" and "'+names[1]+'" 90 mm west.');
    if(doc.project_features.north_walk_door_review)help.push('Move the North walk doorway for "'+names[0]+'" 10 cm east.');
    if(doc.project_features.north_compound_review)help.push('Make the "'+names[0]+'" 200 mm wider and center its doorway.');
    if(doc.project_features.north_revision_compare)help.push("What changed since revision 3?");
    ncInput.placeholder=help[0]||"Enter one exact change";
    const instruction=doc.project_features.north_edit_chat?
      "Use exact saved room names. Preview a measured edit, compare revisions, or review a width increase and centered doorway together without saving. Typing a new request discards the unsaved preview or pending question. ":
      "Compare two saved North revisions. No edits are available. ";
    $("north-chat-guide").textContent=instruction+help.join(" Try also: ");
  }
  syncNorthChat();
}
function syncNorthChat(){
  const blocked=busy||nc.hidden||ncTools.open;
  const supported=!nc.hidden&&northWallTarget(project),selected=!!supported&&exactNorthWall(project,ncWall);
  ncWallPicker.hidden=!supported;
  ncWallButton.disabled=blocked||ncPending||!supported;
  ncWallButton.setAttribute("aria-pressed",String(selected));
  ncWallLabel.textContent=selected?
    "Selected interior divider: "+ncWall.rooms.join(" / ")+" · R"+ncWall.revision+". Try “move this wall 50 mm west”." :"";
  ncInput.disabled=blocked;
  ncPreview.disabled=blocked||ncPending;
  for(const field of ncReview.querySelectorAll("button,input"))field.disabled=blocked||ncPending;
  syncCompoundActions();
}
function ncCurrent(active,serial){return active===project&&serial===ncSerial&&!nc.hidden&&!ncTools.open;}
ncTools.addEventListener("toggle",()=>{
  if(nc.hidden)return;
  resetNorthChat();ncWall=null;
  if(!ncTools.open){resetDivider(true);resetNorthDoor(true);syncDividerEdit();syncNorthDoor();}
  else ncSay("Close Measured tools to use the chat composer.");
  syncNorthChat();
});
ncInput.addEventListener("input",()=>{resetNorthChat();syncNorthChat();});
window.addEventListener("pagehide",()=>{
  if(!ncQuestion)return;
  const {active,token}=ncQuestion;ncQuestion=null;
  fetch(dividerRoute(active.id),{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({cancel_clarification:token}),keepalive:true}).catch(()=>{});
});
const ncCancel=()=>{resetNorthChat();ncSay("Discarded. Nothing was saved.");syncNorthChat();ncInput.focus();};
async function ncSave(p){
  if(busy||ncPending||ncApproval!==p||!ncCurrent(p.active,p.serial))return;
  if(p.wallEdit&&(!exactNorthWall(p.active,ncWall)||ncWall!==p.wallEdit.selection||ncInput.value!==p.wallEdit.raw)){
    resetNorthChat();ncSay("The selected divider changed. Preview it again before saving.");return;
  }
  const isDoor=p.kind==="door";
  ncApproval=null;ncReview.replaceChildren();ncReview.hidden=true;
  setBusy(true);ncSay("Saving this measured change…");
  try{
    const next=await send(route(isDoor?"/five-room-door/apply":"/five-room-divider/apply"),p.body);
    if(!savedNorthSplit(next)||next.id!==p.active.id||next.revision!==p.active.revision+1||
       !Object.entries(p.body.operation).every(([k,v])=>next.operation?.[k]===v))
      throw Error("The result could not be verified.");
    await load(next);ncSay("Saved as revision "+next.revision+". Earlier revisions remain in History.");
  }catch(e){resetNorthChat();ncSay(e.message+" Reopen the project to check its latest revision before trying again.");}
  finally{setBusy(false);}
}
function ncWidthMatches(review,active,goal){
  const op=review.operation, ids=northWallRoomIds;
  const valid=room=>Array.isArray(room.rect_mm)&&room.rect_mm.length===4&&
    room.rect_mm.every(Number.isSafeInteger)&&room.rect_mm[0]<room.rect_mm[2]&&
    room.rect_mm[1]<room.rect_mm[3]&&room.area_mm2===((room.rect_mm[2]-room.rect_mm[0])*(room.rect_mm[3]-room.rect_mm[1]));
  const span=room=>room.rect_mm[2]-room.rect_mm[0];
  if(!goal||typeof goal!=="object"||!ids.includes(goal.room_id)||review.changed_layers?.length!==1||
    review.changed_layers[0]!==northWallId||
    ![review.prior_rooms,review.rooms].every(rows=>Array.isArray(rows)&&rows.length===2&&
      rows.every((r,i)=>r?.id===ids[i]&&valid(r))))return false;
  for(const [i,id] of ids.entries()){
    const source=active.model.rooms.find(r=>r.id===id);
    const prior=review.prior_rooms[i], next=review.rooms[i];
    const rule=i===0?[0,0,op.delta_mm,0]:[op.delta_mm,0,0,0];
    if(!source||source.name!==prior.name||source.name!==next.name||
      !prior.rect_mm.every((v,k)=>source.rect_mm[k]===v&&next.rect_mm[k]===v+rule[k]))return false;
  }
  const i=ids.indexOf(goal.room_id),prior=review.prior_rooms[i],next=review.rooms[i];
  return goal.room_name===prior.name && goal.from_mm===span(prior)&&goal.to_mm===span(next);
}
function ncRender(review,kind,active,serial,wallEdit=null,widthGoal=null){
  if(review?.kind==="unsupported"){ncSay(review.reason);return;}
  const op=review?.operation;
  if(!op||review.committed!==false||review.project_id!==active.id||review.base_revision!==active.revision||
     op.base_revision!==active.revision||!Number.isSafeInteger(op.delta_mm)||op.delta_mm===0||
     !/^[0-9a-f]{64}$/.test(review.review_token))throw Error("The review does not match this revision.");
  const isDoor=kind==="door";
  if(isDoor ? (op.type!==northDoorType||!northDoorPort(active,op.opening)||!exactNorthDoorReview(review,active,op))
      : (op.type!=="courtyard_north_divider_move"||review.kind!=="five_room_divider_preview"))
    throw Error("The review does not match this edit type.");
  if(wallEdit&&(isDoor||ncWall!==wallEdit.selection||ncInput.value!==wallEdit.raw||
    !exactNorthWall(active,ncWall)||op.delta_mm!==wallEdit.delta||
    review.changed_layers?.length!==1||review.changed_layers[0]!==northWallId||
    ![review.rooms,review.prior_rooms].every(rows=>Array.isArray(rows)&&rows.length===2&&
      rows.every((room,i)=>room.id===northWallRoomIds[i]&&room.name===ncWall.rooms[i]&&Number.isSafeInteger(room.area_mm2)))))
    throw Error("The native review does not match the selected divider and its two rooms.");
  if(widthGoal&&(isDoor||wallEdit||!ncWidthMatches(review,active,widthGoal)))
    throw Error("The native review does not match this measured room width.");
  const p={active,serial,kind,wallEdit,body:{operation:op,review_token:review.review_token}};
  const targetLabel=wallEdit?"Selected interior divider: "+wallEdit.selection.rooms.join(" / ")+" · R"+active.revision:
    widthGoal?"Clear width target: "+widthGoal.room_name+" · "+new Intl.NumberFormat().format(widthGoal.to_mm)+" mm east–west":null;
  (isDoor?showNorthDoor:showDividerProposal)(review,p,{target:ncReview,targetLabel,widthGoal,save:()=>ncSave(p),cancel:ncCancel});
  ncApproval=p;ncSay("Preview ready. Nothing was saved.");
}
function ncCompound(r,active){
  const keys=(o,list)=>!!o&&typeof o==="object"&&!Array.isArray(o)&&
    Object.keys(o).sort().join(",")===[...list].sort().join(",");
  const whole=v=>Number.isSafeInteger(v)&&Math.abs(v)<=30000;
  const pair=p=>Array.isArray(p)&&p.length===2&&p.every(whole)&&p[0]<p[1];
  const ids=northWallRoomIds,portalIds=["portal_north_west","portal_north_east"];
  if(!active.project_features?.north_compound_review||
    !keys(r,["rooms","divider","door","recorded","source_sha256"])||!/^[a-f0-9]{64}$/.test(r.source_sha256)||
    !keys(r.divider,["id","delta_mm"])||r.divider.id!==northWallId||
    !whole(r.divider.delta_mm)||!r.divider.delta_mm||
    !keys(r.door,["id","room_id","host","before_station_mm","after_station_mm","before_center_mm","after_center_mm","delta_mm"])||
    !keys(r.recorded,["exterior_unchanged","court_unchanged","other_walk_door_unchanged"])||
    !Object.values(r.recorded).every(x=>x===true)||
    !Array.isArray(r.rooms)||r.rooms.length!==2)throw Error("The two-step review did not verify against this saved revision.");
  const delta=r.divider.delta_mm,door=r.door,i=ids.indexOf(door.room_id);
  const sourceDoor=northDoorPort(active,door.id);
  if(i<0||door.id!==portalIds[i]||door.host!=="walk_wall_north"||!sourceDoor||
    sourceDoor.nodes?.[0]!==door.room_id||sourceDoor.nodes?.[1]!=="walk_north"||
    !pair(door.before_station_mm)||!pair(door.after_station_mm)||
    !door.before_station_mm.every((v,k)=>v===sourceDoor.station_mm[k])||
    ![door.before_center_mm,door.after_center_mm,door.delta_mm].every(whole)||!door.delta_mm||
    door.after_center_mm-door.before_center_mm!==door.delta_mm||
    door.before_station_mm[0]+door.before_station_mm[1]!==2*door.before_center_mm||
    door.after_station_mm[0]+door.after_station_mm[1]!==2*door.after_center_mm||
    !door.after_station_mm.every((v,k)=>v-door.before_station_mm[k]===door.delta_mm))
    throw Error("The doorway centers and opening stations do not agree.");
  for(const [k,id] of ids.entries()){
    const from=active.model.rooms.find(x=>x.id===id), row=r.rooms[k], faces=from?.rect_mm;
    if(!keys(row,["id","name","from_mm","to_mm","from_area_mm2","to_area_mm2"])||
      row.id!==id||from?.name!==row.name||!Array.isArray(faces)||faces.length!==4||!faces.every(whole)||
      ![row.from_mm,row.to_mm].every(v=>whole(v)&&v>0)||row.from_mm!==faces[2]-faces[0]||
      row.to_mm-row.from_mm!==(k?-delta:delta)||row.from_area_mm2!==from.area_mm2||
      row.to_area_mm2!==row.to_mm*(faces[3]-faces[1])||
      (k===i&&(row.to_mm<=row.from_mm||2*door.after_center_mm!==faces[0]+faces[2]+delta)))
      throw Error("The two room widths do not match the proposed divider and doorway center.");
  }
  const format=new Intl.NumberFormat(undefined,{maximumFractionDigits:6});
  const mm=v=>format.format(v)+" mm";
  const move=v=>mm(Math.abs(v))+" "+(v>0?"east":"west");
  const node=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el;};
  const list=document.createElement("ol"), first=document.createElement("li"),second=document.createElement("li");
  first.append(node("strong","Widen "+r.rooms[i].name),node("p","Shared divider: "+move(delta)+"."));
  for(const row of r.rooms)first.append(node("p",row.name+" · "+mm(row.from_mm)+" → "+mm(row.to_mm)+
    " clear east–west · "+format.format(row.from_area_mm2/1000000)+" → "+
    format.format(row.to_area_mm2/1000000)+" m²"));
  second.append(node("strong","Center its North walk doorway"),node("p","Move "+move(door.delta_mm)+
    " · center "+mm(door.before_center_mm)+" → "+mm(door.after_center_mm)+"."),
    node("p","New opening stations: "+door.after_station_mm.map(mm).join(" to ")+"."));
  list.append(first,second);
  const plan=node("a","View saved R"+active.revision+" plan");
  plan.href="/api/projects/"+active.id+"/export/split-plan?revision="+active.revision;
  plan.target="_blank";plan.rel="noopener";
  ncApproval=null;
  ncReview.replaceChildren(node("strong","Two-step review · no edits saved"),list,
    node("p","Exterior, open court and other North walk doorway remain unchanged in this preview."),
    plan,node("p",active.project_features?.north_compound_save?
      "Read-only review. Use Review both for Save to prepare a single revision.":
      "Read-only review. These steps cannot be saved together here."));
  ncReview.hidden=false;ncSay("Both proposed steps verified. No edits saved.");
}
ncCompoundPrepare.addEventListener("click",async ()=>{
  const state=ncCompoundDraft;
  if(!state||state.packet||busy||ncPending||!ncCurrent(state.active,state.serial))return;
  ncPending=true;syncNorthChat();ncSay("Preparing one exact revision for both verified changes…");
  try{
    const approval=await send(route("/north-compound/prepare"),{
      base_revision:state.active.revision,instruction:state.instruction});
    if(ncCompoundDraft!==state||!ncCurrent(state.active,state.serial))return;
    const op=approval?.operation,review=state.review;
    const target=review.rooms.find(r=>r.id===review.door.room_id);
    if(!target||approval?.kind!=="north_compound_save_preview"||approval.committed!==false||
      approval.project_id!==state.active.id||approval.base_revision!==state.active.revision||
      !/^[a-f0-9]{64}$/.test(approval.review_token)||JSON.stringify(approval.review)!==JSON.stringify(review)||
      !op||Object.keys(op).sort().join(",")!=="base_revision,room,target_width_mm,type"||
      op.type!=="courtyard_north_compound_width_center"||op.base_revision!==state.active.revision||
      op.room!==review.door.room_id||op.target_width_mm!==target.to_mm)
      throw Error("The compound approval no longer matches the original two-step review.");
    state.packet={operation:op,review_token:approval.review_token};
    ncSay("Ready to save both changes as one revision. Nothing has been saved yet.");
  }catch(e){if(ncCompoundDraft===state&&ncCurrent(state.active,state.serial))ncSay(e.message);}
  finally{if(ncCompoundDraft===state&&ncCurrent(state.active,state.serial)){ncPending=false;syncNorthChat();}}
});
ncCompoundApply.addEventListener("click",async ()=>{
  const state=ncCompoundDraft;
  if(!state?.packet||busy||ncPending||!ncCurrent(state.active,state.serial))return;
  ncCompoundDraft=null;setBusy(true);syncNorthChat();
  ncSay("Saving both changes as one revision…");
  try{
    const saved=await send(route("/north-compound/apply"),state.packet);
    const expected=state.packet.operation, door=state.review.door, portal=northDoorPort(saved,door.id);
    if(!savedNorthSplit(saved)||saved.id!==state.active.id||saved.revision!==state.active.revision+1||
      !Object.entries(expected).every(([key,v])=>saved.operation?.[key]===v)||
      !portal||!door.after_station_mm.every((v,i)=>portal.station_mm?.[i]===v))
      throw Error("The combined save result could not be verified.");
    await load(saved);
    ncSay("Saved both changes as revision "+saved.revision+". Earlier revisions remain in History.");
  }catch(e){resetNorthChat();ncSay(e.message+" Reopen the project to verify its latest revision before retrying.");}
  finally{setBusy(false);}
});
function ncCompare(r,active){
  const id=active.id,from=r?.from_revision,to=r?.to_revision;
  const validNumber=v=>typeof v==="number"&&Number.isFinite(v);
  const validPair=p=>Array.isArray(p)&&p.length===2&&p.every(validNumber)&&p[0]<p[1];
  const roomIds=northWallRoomIds,doorIds=["portal_north_west","portal_north_east"];
  const measured=entry=>Number.isFinite(entry?.clear_width_mm)&&entry.clear_width_mm>0&&
    Number.isFinite(entry?.area_mm2)&&entry.area_mm2>0;
  if(!r||!Number.isSafeInteger(from)||!Number.isSafeInteger(to)||from<3||from>=to||to>active.revision||
    !Array.isArray(r.rooms)||r.rooms.length!==2||!Array.isArray(r.doors)||r.doors.length!==2||
    r.rooms.some((x,i)=>x?.id!==roomIds[i]||x?.name!==active.model.rooms.find(room=>room.id===x.id)?.name||
      !measured(x.before)||!measured(x.after))||
    r.doors.some((d,i)=>d?.id!==doorIds[i]||d?.room_id!==roomIds[i]||d?.room_name!==r.rooms[i].name||
      !validPair(d.before_station_mm)||!validPair(d.after_station_mm)||d.delta_mm!==d.after_station_mm[0]-d.before_station_mm[0]||
      d.delta_mm!==d.after_station_mm[1]-d.before_station_mm[1])||
    r.divider?.id!==northWallId||![r.divider.from_center_mm,r.divider.to_center_mm,r.divider.delta_mm].every(validNumber)||
    r.divider.delta_mm!==r.divider.to_center_mm-r.divider.from_center_mm||
    typeof r.recorded?.exterior_matches!=="boolean"||typeof r.recorded?.court_matches!=="boolean"||
    !Array.isArray(r.links)||r.links.length!==2||r.links.some((x,i)=>{
      const n=[from,to][i];
      return x?.revision!==n||x.open_url!=="/?project="+id+"&revision="+n||
        x.plan_url!=="/api/projects/"+id+"/export/split-plan?revision="+n;
    }))throw Error("The comparison does not match two verified saved North revisions.");
  if(!r.rooms.every((x,i)=>x.after.clear_width_mm-x.before.clear_width_mm===(i?r.divider.delta_mm*-1:r.divider.delta_mm)))
    throw Error("The room widths and divider movement do not agree.");
  const node=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el;};
  const fmt=new Intl.NumberFormat(undefined,{maximumFractionDigits:6});
  const mm=v=>fmt.format(v)+" mm";
  const change=d=>d===0?"unchanged":mm(Math.abs(d))+" "+(d>0?"east":"west");
  const list=document.createElement("ul");
  for(const x of r.rooms)list.append(node("li",x.name+" · "+mm(x.before.clear_width_mm)+" → "+mm(x.after.clear_width_mm)+
    " clear east–west · "+fmt.format(x.before.area_mm2/1000000)+" → "+fmt.format(x.after.area_mm2/1000000)+" m²"));
  list.append(node("li","Shared divider: "+change(r.divider.delta_mm)+" · center "+mm(r.divider.from_center_mm)+" → "+mm(r.divider.to_center_mm)));
  for(const d of r.doors)list.append(node("li",d.room_name+" walk doorway: "+change(d.delta_mm)+" · opening stations "+
    d.before_station_mm.map(mm).join(" to ")+" → "+d.after_station_mm.map(mm).join(" to ")));
  const links=document.createElement("ul");
  for(const link of r.links){
    const row=document.createElement("li");
    const open=node("a","Open R"+link.revision),plan=node("a","View R"+link.revision+" plan");
    open.href=link.open_url;plan.href=link.plan_url;plan.target="_blank";plan.rel="noopener";
    row.append(open," · ",plan);links.append(row);
  }
  ncApproval=null;
  ncReview.replaceChildren(node("strong","Saved changes · R"+from+" → R"+to),list,
    node("p","Recorded exterior "+(r.recorded.exterior_matches?"matches":"differs")+
      "; recorded open court "+(r.recorded.court_matches?"matches":"differs")+"."),
    links,node("p","Saved snapshots only. No change was made."));
  ncReview.hidden=false;
  ncSay("Comparison ready. Nothing was saved.");
}
function ncClarify(review,active,serial){
  if(review?.kind!=="clarification"||review.committed!==false||review.project_id!==active.id||
     review.revision!==active.revision||!Array.isArray(review.required))throw Error("The question no longer matches this revision.");
  const part=review.required[0];
  if(review.required.length!==1||!["unit","direction"].includes(part)||!/^[0-9a-f]{48}$/.test(review.clarification_token)){
    ncSay("Include the distance, its unit and east or west in your sentence. Nothing was saved.");return;
  }
  const question={active,token:review.clarification_token};
  ncQuestion=question;
  const f=document.createElement("form"), label=document.createElement("label"), input=document.createElement("input");
  label.textContent=part==="unit"?"What unit did you mean?":"East or west?";
  input.id="north-chat-answer";label.htmlFor=input.id;input.required=true;input.maxLength=24;input.autocomplete="off";
  const go=document.createElement("button"), cancel=document.createElement("button");
  go.type="submit";go.textContent="Preview divider move";cancel.type="button";cancel.textContent="Cancel";
  cancel.addEventListener("click",ncCancel);
  f.append(label,input,go,cancel);ncReview.replaceChildren(f);ncReview.hidden=false;
  ncSay("One detail is missing. Nothing was saved.");
  f.addEventListener("submit",async event=>{
    event.preventDefault();
    if(busy||ncPending||ncQuestion!==question||!ncCurrent(active,serial))return;
    ncQuestion=null;ncPending=true;syncNorthChat();
    ncReview.replaceChildren();ncReview.hidden=true;
    try{
      const answer=await send(dividerRoute(active.id),{clarification_token:question.token,answer:input.value});
      if(ncCurrent(active,serial))ncRender(answer,"divider",active,serial);
    }catch(e){if(ncCurrent(active,serial))ncSay(e.message);}
    finally{if(ncCurrent(active,serial)){ncPending=false;syncNorthChat();}}
  });
  queueMicrotask(()=>{if(ncQuestion===question)input.focus();});
}
ncForm.addEventListener("submit",async event=>{
  event.preventDefault();
  if(busy||ncPending||nc.hidden||ncTools.open)return;
  const raw=ncInput.value;
  if(!raw.trim())return;
  resetNorthChat();
  const asksWidth=northWidthRequest.test(raw.trim().replace(/ +/g," "));
  let wallEdit;
  try{wallEdit=asksWidth?null:selectedNorthWall(raw,project,ncWall);}
  catch(e){ncSay(e.message);syncNorthChat();return;}
  const instruction=wallEdit?.instruction||raw.trim();
  ncPending=true;syncNorthChat();
  const active=project,serial=ncSerial;
  const help="Checking the named change against this saved revision…";ncSay(help);
  try{
    const packet=await send(route("/north-edit-chat/propose"),{base_revision:active.revision,instruction});
    const result=packet?.result;
    if(!ncCurrent(active,serial)||(wallEdit&&(ncWall!==wallEdit.selection||ncInput.value!==wallEdit.raw))){
      if(packet?.kind==="north_chat_clarification"&&packet.edit_kind==="divider"&&
         result?.project_id===active.id&&/^[0-9a-f]{48}$/.test(result.clarification_token))ncRevoke({active,token:result.clarification_token});
      return;
    }
    if(packet?.committed!==false||packet.project_id!==active.id||packet.base_revision!==active.revision)
      throw Error("This result does not match the active revision.");
    if(packet.kind==="north_chat_no_action"){ncSay(packet.reason||"No supported edit was identified.");return;}
    if(packet.kind==="north_chat_compare"){ncCompare(result,active);return;}
    if(packet.kind==="north_chat_compound_review"){
      ncCompound(result,active);
      if(active.project_features?.north_compound_save)ncCompoundDraft={active,serial,instruction,review:result,packet:null};
      return;
    }
    if(packet.kind==="north_chat_clarification"&&packet.edit_kind==="divider"){
      if(wallEdit){
        if(/^[0-9a-f]{48}$/.test(result?.clarification_token))ncRevoke({active,token:result.clarification_token});
        throw Error("The selected divider review needs an explicit distance and direction.");
      }
      ncClarify(result,active,serial);return;
    }
    if(packet.kind==="north_chat_preview"&&["door","divider"].includes(packet.edit_kind)){
      if(asksWidth!==Boolean(packet.width_goal))throw Error("The response did not verify the requested width.");
      ncRender(result,packet.edit_kind,active,serial,wallEdit,packet.width_goal);return;
    }
    throw Error("No supported measured review was returned.");
  }catch(e){if(ncCurrent(active,serial))ncSay(e.message);}
  finally{if(ncCurrent(active,serial)){ncPending=false;syncNorthChat();}}
});

// Presentation raster: only the selected revision's saved triangle mesh, never the viewport.
function presentationParts(source,active,current,filter){
  if(!source||source.id!==active?.id||source.revision!==active.revision||source.parts!==current)
    throw Error("Select a saved revision before exporting.");
  const parts=filter?current.filter(p=>filter.has(layerId(p))):current;
  if(!parts.length)throw Error("Show a layer or choose Entire model.");
  return parts;
}
function rasterPresentation(parts,angle,tone,w,h){
  const yaw=({se:-1,sw:1,ne:-3,nw:3,above:0})[angle]*Math.PI/4;
  const c=Math.cos(yaw),s=Math.sin(yaw),pitch=angle==="above"?Math.PI/2:.62;
  const v=Math.cos(pitch),t=Math.sin(pitch);
  let left=Infinity,right=-Infinity,low=Infinity,high=-Infinity;
  const projected=parts.map(part=>part.vertices.map(([x,y,z])=>{
    const flat=x*s+y*c,px=x*c-y*s,py=-z*v-flat*t;
    left=Math.min(left,px);right=Math.max(right,px);
    low=Math.min(low,py);high=Math.max(high,py);
    return [px,py,flat*v-z*t];
  }));
  const scale=.86*Math.min(w/(right-left),h/(high-low));
  if(!Number.isFinite(scale)||scale<=0)throw Error("Unable to frame saved geometry.");
  for(const vertices of projected)for(const p of vertices){
    p[0]=(p[0]-(left+right)/2)*scale+w/2;
    p[1]=(p[1]-(low+high)/2)*scale+h/2;
  }
  const pixels=new Uint8ClampedArray(w*h*4),depth=new Float64Array(w*h).fill(Infinity);
  const warm=tone==="warm",paper=warm?[250,246,237]:[244,246,247];
  for(let i=0;i<w*h;i++){
    pixels[i*4]=paper[0];pixels[i*4+1]=paper[1];pixels[i*4+2]=paper[2];pixels[i*4+3]=255;
  }
  let painted=false;
  parts.forEach((part,k)=>{
    const id=layerId(part),verts=projected[k];
    const material=isGlazingLayer(id)?[115,159,170]:isFrameLayer(id)?[136,94,66]:
      isRoomRoofLayer(id)||id.includes("canopy")?(warm?[197,132,95]:[139,157,165]):
      id.includes("slab")?(warm?[190,172,150]:[167,178,182]):warm?[242,212,172]:[231,233,234];
    for(const tri of part.triangles){
      const [a,b,d]=tri.map(j=>verts[j]);
      const bx=b[0]-a[0],by=b[1]-a[1],dx=d[0]-a[0],dy=d[1]-a[1],det=bx*dy-by*dx;
      if(Math.abs(det)<1e-9)continue;
      const [A,B,C]=tri.map(j=>part.vertices[j]);
      const u=B.map((n,j)=>n-A[j]),r=C.map((n,j)=>n-A[j]);
      const nx=u[1]*r[2]-u[2]*r[1],ny=u[2]*r[0]-u[0]*r[2],nz=u[0]*r[1]-u[1]*r[0];
      const factor=.59+.41*Math.abs(.48*nx-.23*ny+.84*nz)/Math.hypot(nx,ny,nz);
      const color=material.map(n=>Math.round(n*factor));
      const x0=Math.floor(Math.min(a[0],b[0],d[0])),x1=Math.ceil(Math.max(a[0],b[0],d[0]));
      const y0=Math.floor(Math.min(a[1],b[1],d[1])),y1=Math.ceil(Math.max(a[1],b[1],d[1]));
      for(let y=y0;y<y1;y++)for(let x=x0;x<x1;x++){
        const X=x+.5-a[0],Y=y+.5-a[1],m=(X*dy-Y*dx)/det,n=(Y*bx-X*by)/det;
        if(m< -1e-8||n< -1e-8||m+n>1.00000001)continue;
        const z=a[2]+m*(b[2]-a[2])+n*(d[2]-a[2]),i=y*w+x;
        if(z>=depth[i])continue;
        depth[i]=z;painted=true;
        pixels[i*4]=color[0];pixels[i*4+1]=color[1];pixels[i*4+2]=color[2];
      }
    }
  });
  if(!painted)throw Error("Try a different view for these layers.");
  return pixels;
}
// End presentation raster
let presentationSource=null,presentationStamp=null;
const presentation=$("presentation"),presentationPreview=$("presentation-preview");
const presentationAngle=$("presentation-angle"),presentationTone=$("presentation-tone");
const presentationSave=$("presentation-save"),presentationNote=$("presentation-note");
const presentationBound=Boolean(presentation&&presentationPreview&&presentationAngle&&presentationTone&&presentationSave&&presentationNote);
function presentationSettings(){
  const scoped=!savedSplitView()&&exportScope.value==="visible";
  const filter=scoped?new Set(shownLayers()):null;
  const parts=presentationParts(presentationSource,project,meshes,filter);
  const angle=presentationAngle.value,tone=presentationTone.value;
  const stamp=JSON.stringify([project.id,project.revision,angle,tone,filter?[...filter]:null]);
  return {stamp,angle,tone,parts,scoped};
}
function refreshPresentation(){
  if(!presentationBound)return;
  presentation.hidden=!presentationSource;
  presentationSave.disabled=true;
  presentationPreview.hidden=true;
  presentationStamp=null;
  if(!presentation.open||!presentationSource)return;
  try{
    const {stamp,angle,tone,parts,scoped}=presentationSettings();
    if(typeof presentationPreview.getContext!=="function"||typeof presentationPreview.toDataURL!=="function"||
       typeof ImageData!=="function"||!presentationPreview.getContext("2d"))
      throw Error("PNG preview unavailable here. Use the saved geometry exports instead.");
    const w=1920,h=1200;
    const pixels=rasterPresentation(parts,angle,tone,w,h);
    presentationPreview.width=w;presentationPreview.height=h;
    presentationPreview.getContext("2d").putImageData(new ImageData(pixels,w,h),0,0);
    presentationPreview.hidden=false;
    presentationNote.textContent="Revision "+project.revision+" · "+(scoped?"Visible layers":"Entire model");
    presentationStamp=stamp;presentationSave.disabled=false;
  }catch(err){presentationNote.textContent=err.message;}
}
if(presentationBound){
  presentation.addEventListener("toggle",refreshPresentation);
  presentationAngle.addEventListener("change",refreshPresentation);
  presentationTone.addEventListener("change",refreshPresentation);
  presentationSave.addEventListener("click",()=>{
    try{
      const {stamp,angle,tone,scoped}=presentationSettings();
      if(!presentation.open||stamp!==presentationStamp||busy){
        presentationNote.textContent="Wait for the revision to load and reopen the preview.";return;
      }
      const link=document.createElement("a");
      link.download="archi-"+String(project.id).replace(/[^A-Za-z0-9_-]/g,"_")+"-r"+project.revision+
        "-"+angle+"-"+tone+(scoped?"-visible":"-all")+".png";
      link.href=presentationPreview.toDataURL("image/png");
      if(!link.href.startsWith("data:image/png;base64,"))throw Error("PNG export unavailable.");
      link.click();
    }catch(err){presentationNote.textContent=err.message;}
  });
}
