"use strict";
(() => {
  const field = suffix => document.getElementById("north-checklist" + (suffix ? "-" + suffix : ""));
  const panel=field(""), selected=field("selected"), baseline=field("baseline"), limit=field("limit");
  const note=field("status"), display=field("result"), run=field("run");
  const file=field("file"), starter=field("starter"), save=field("save");
  const labels={
    recorded_exterior_lock:"Recorded exterior lock",
    recorded_exterior_court_match:"Recorded exterior and court match baseline",
    min_north_room_width:"Minimum clear east–west width in both North rooms",
    min_north_walk_opening_span:"Minimum geometric span of both North walk openings",
  };
  const rules={
    recorded_exterior_lock:{toggle:field("rule-lock")},
    recorded_exterior_court_match:{toggle:field("rule-match")},
    min_north_room_width:{toggle:field("rule-width"),value:field("width"),group:field("width-group")},
    min_north_walk_opening_span:{toggle:field("rule-span"),value:field("span"),group:field("span-group")},
  };
  const schema="archi-studio-review";
  const starterChecks=[
    {id:"recorded_exterior_lock"},{id:"recorded_exterior_court_match"},
    {id:"min_north_room_width",minimum_mm:7800},{id:"min_north_walk_opening_span",minimum_mm:930},
  ];
  // Preserve portable check order when importing; newly enabled checks append.
  let order=[];
  const wholeMM=raw=>/^[1-9][0-9]{0,4}$/.test(raw)&&Number(raw)<=30000;
  function formTemplate(){
    if(!order.length)return "";
    const checks=[];
    for(const id of order){
      const rule=rules[id],raw=rule.value?.value;
      if(!rule.value){checks.push({id});continue;}
      if(!wholeMM(raw))return "";
      checks.push({id,minimum_mm:Number(raw)});
    }
    return JSON.stringify({schema,version:1,checks});
  }
  function showThresholds(){
    let any=false;
    for(const rule of Object.values(rules)){
      if(!rule.value)continue;
      const active=rule.toggle.checked;
      rule.group.hidden=!active;rule.value.disabled=!active;
      if(!active)rule.value.value="";
      any||=active;
    }
    limit.hidden=!any;
  }
  function setChecks(checks){
    order=checks.map(c=>c.id);
    for(const [id,rule] of Object.entries(rules)){
      const check=checks.find(c=>c.id===id);
      rule.toggle.checked=!!check;
      if(rule.value)rule.value.value=check?String(check.minimum_mm):"";
    }
    showThresholds();
  }
  const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
  const pin=value=>typeof value==="string"&&/^[a-f0-9]{64}$/.test(value);
  const mm=value=>typeof value==="number"&&Number.isFinite(value)&&value>=0&&value<=30000;
  let view=null, collection=null, stamp=0, pending=false;
  let discoveryStamp=0, discovering=false;
  const waiting="Checking saved North revisions…";
  const say=text=>{note.textContent=text;};
  function node(tag,text){const el=document.createElement(tag);el.textContent=text;return el;}
  function update(){
    const valid=!!formTemplate();
    for(const rule of Object.values(rules)){
      if(rule.value)rule.value.setAttribute("aria-invalid",String(rule.toggle.checked&&!!rule.value.value&&!wholeMM(rule.value.value)));
    }
    run.disabled=pending||!collection||!valid;
    save.disabled=pending||!valid;
    file.disabled=starter.disabled=pending;
  }
  async function json(url,body){
    const options=body===undefined?{cache:"no-store"}:{method:"POST",cache:"no-store",
      headers:{"Content-Type":"application/json"},body:JSON.stringify(body)};
    const response=await fetch(url,options);
    const data=await response.json();
    if(!response.ok)throw Error(typeof data?.error==="string"?data.error:"Checklist request did not complete.");
    return data;
  }
  function eligible(v){
    return v?.profile==="saved-north-split"&&/^[a-f0-9]{32}$/.test(v.id||"")&&Number.isSafeInteger(v.revision);
  }
  function owns(t,e){return view===t&&stamp===e&&panel.open&&!panel.hidden;}
  function ownsDiscovery(t,e){return view===t&&discoveryStamp===e&&panel.open&&!panel.hidden;}
  function invalidateDiscovery(){discoveryStamp++;discovering=false;}
  function options(){
    const value=baseline.value;
    baseline.replaceChildren(new Option("None · recorded change will be Unknown",""));
    for(const row of collection?.revisions||[]){
      if(row.revision<Number(selected.value))baseline.add(new Option("R"+row.revision,String(row.revision)));
    }
    if([...baseline.options].some(o=>o.value===value))baseline.value=value;
  }
  async function load(){
    if(!view||!panel.open||panel.hidden||collection||discovering)return;
    const t=view,e=++discoveryStamp;
    discovering=true;
    say(waiting);
    try{
      const rows=await json("/api/projects/"+t.id+"/north-checklist");
      if(!ownsDiscovery(t,e))return;
      if(rows.project_id!==t.id||!Array.isArray(rows.revisions)||!rows.revisions.length||rows.revisions.length>4096||
        !Number.isSafeInteger(rows.current_revision)||rows.revisions.some((r,i)=>!r||r.revision!==rows.current_revision-i||
          r.revision<3||!pin(r.pin))||!rows.revisions.some(r=>r.revision===t.revision))
        throw Error("The checklist did not receive matching saved North revisions.");
      collection=rows;
      selected.replaceChildren(...rows.revisions.map(r=>new Option("R"+r.revision,String(r.revision))));
      selected.value=String(t.revision);
      baseline.value="";
      options();if(note.textContent===waiting)say("");update();
    }catch(error){if(ownsDiscovery(t,e))say(error.message);}
    finally{if(ownsDiscovery(t,e))discovering=false;}
  }
  panel.addEventListener("toggle",()=>{
    if(panel.open)load();
    else {invalidateDiscovery();stamp++;pending=false;update();}
  });
  function changed(){stamp++;pending=false;display.replaceChildren();say("");update();}
  selected.addEventListener("change",()=>{options();changed();});
  baseline.addEventListener("change",changed);
  for(const [id,rule] of Object.entries(rules)){
    rule.toggle.addEventListener("change",()=>{
      order=order.filter(k=>k!==id);
      if(rule.toggle.checked)order.push(id);
      showThresholds();changed();
    });
    rule.value?.addEventListener("input",changed);
  }
  starter.addEventListener("click",()=>{
    setChecks(starterChecks);changed();say("Starter checklist loaded. Change any owner minimum before running.");
  });
  async function checked(raw){
    const valid=await json("/api/north-checklist/template",{template_json:raw});
    if(!pin(valid.template_fingerprint)||valid.template?.schema!==schema||
      valid.template.version!==1||!Array.isArray(valid.template.checks)||!valid.template.checks.length||
      valid.template.checks.length>4||valid.template.checks.some(c=>!own(labels,c?.id)))
      throw Error("The validated checklist was not recognized.");
    return valid;
  }
  file.addEventListener("change",async ()=>{
    const item=file.files?.[0];
    if(!item)return;
    const t=view,e=++stamp;pending=true;update();display.replaceChildren();say("Checking the file…");
    try{
      if(item.size>3000)throw Error("Use a checklist JSON file no larger than 3,000 bytes.");
      const valid=await checked(await item.text());
      if(owns(t,e)){setChecks(valid.template.checks);say("Checklist imported. Choose saved revisions and run it.");}
    }catch(error){if(owns(t,e))say(error.message);}
    finally{file.value="";if(owns(t,e)){pending=false;update();}}
  });
  save.addEventListener("click",async ()=>{
    const t=view,e=++stamp,raw=formTemplate();pending=true;update();
    try{
      const valid=await checked(raw);
      if(!owns(t,e)||formTemplate()!==raw)return;
      const url=URL.createObjectURL(new Blob([JSON.stringify(valid.template,null,2)+"\n"],{type:"application/json"}));
      const a=document.createElement("a");a.href=url;a.download="archi-studio-review.json";
      document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
      say("Portable checklist downloaded. It contains no project identifiers or results.");
    }catch(error){if(owns(t,e))say(error.message);}
    finally{if(owns(t,e)){pending=false;update();}}
  });
  function result(data,t,chosen,base,template){
    const same=(a,b)=>a===null&&b===null||!!a&&!!b&&a.revision===b.revision&&a.pin===b.pin;
    if(data.project_id!==t.id||!same(data.selected,chosen)||!same(data.baseline,base)||
      data.template_fingerprint!==template.template_fingerprint||
      data.plan_url!=="/api/projects/"+t.id+"/export/split-plan?revision="+chosen.revision||
      !Array.isArray(data.results)||data.results.length!==template.template.checks.length)
      throw Error("The checklist result does not match the selected saved snapshots.");
    const list=document.createElement("ol");
    const fmt=new Intl.NumberFormat(undefined,{maximumFractionDigits:6});
    for(const [i,row] of data.results.entries()){
      const check=template.template.checks[i], key=check.id;
      if(row?.id!==key||!["pass","fail","unknown"].includes(row.status))throw Error("The checklist result could not be verified.");
      const detail=row.measure;
      let text;
      if(key==="recorded_exterior_lock"){
        if(typeof detail?.exterior_locked!=="boolean"||row.status!==(detail.exterior_locked?"pass":"fail"))
          throw Error("The recorded lock result could not be verified.");
        text=detail.exterior_locked?"Exterior lock is recorded.":"Exterior lock is not recorded.";
      }else if(key==="recorded_exterior_court_match"){
        if(!base){
          if(row.status!=="unknown"||detail!==null)throw Error("A baseline was missing and cannot be inferred.");
          text="No baseline selected.";
        }else{
          if(typeof detail?.exterior_matches!=="boolean"||typeof detail?.court_matches!=="boolean"||
            row.status!==(detail.exterior_matches&&detail.court_matches?"pass":"fail"))
            throw Error("The recorded baseline comparison could not be verified.");
          text="Exterior "+(detail.exterior_matches?"matches":"differs")+"; open court "+(detail.court_matches?"matches":"differs")+".";
        }
      }else{
        const marks=key==="min_north_room_width"?["room_north_west","room_north_east"]:["portal_north_west","portal_north_east"];
        if(row.minimum_mm!==check.minimum_mm||!Array.isArray(detail)||detail.length!==2||
          detail.some((m,j)=>m?.id!==marks[j]||!mm(m.mm)||typeof m.name!=="string"||!m.name)||
          row.status!==(detail.every(m=>m.mm>=row.minimum_mm)?"pass":"fail"))
          throw Error("The saved measures and owner threshold could not be verified.");
        text=detail.map(m=>m.name+" "+fmt.format(m.mm)+" mm").join("; ")+". Owner minimum "+fmt.format(row.minimum_mm)+" mm.";
      }
      const item=document.createElement("li");
      item.append(node("strong",row.status[0].toUpperCase()+row.status.slice(1)+" · "+labels[key]),node("p",text));list.append(item);
    }
    const link=node("a","View pinned R"+chosen.revision+" plan");
    link.href=data.plan_url;link.target="_blank";link.rel="noopener";
    display.replaceChildren(node("strong","Saved R"+chosen.revision+(base?" · baseline R"+base.revision:" · no baseline")),list,link);
  }
  run.addEventListener("click",async ()=>{
    if(pending||!collection)return;
    const t=view,e=++stamp,raw=formTemplate();
    const ref=value=>collection.revisions.find(r=>r.revision===Number(value));
    const chosen=ref(selected.value),base=baseline.value?ref(baseline.value):null;
    if(!chosen||(baseline.value&&!base)){say("Choose valid saved revisions.");return;}
    pending=true;update();display.replaceChildren();say("Running against the selected saved revision…");
    try{
      const template=await checked(raw);
      if(!owns(t,e)||formTemplate()!==raw)return;
      const data=await json("/api/projects/"+t.id+"/north-checklist",{selected:chosen,baseline:base,
        template_json:raw,template_fingerprint:template.template_fingerprint});
      if(owns(t,e)){result(data,t,chosen,base,template);say("Checklist complete. No model change was made.");}
    }catch(error){if(owns(t,e))say(error.message);}
    finally{if(owns(t,e)){pending=false;update();}}
  });
  globalThis.archiNorthChecklist={show(t){
    if(view!==t){
      if(view?.id!==t?.id){setChecks([]);file.value="";}
      view=t;collection=null;invalidateDiscovery();changed();
      selected.replaceChildren();baseline.replaceChildren();
    }
    panel.hidden=!eligible(t);
    if(!panel.hidden&&panel.open)load();
  }};
})();
