const test=require("node:test"), assert=require("node:assert/strict"), fs=require("node:fs"), vm=require("node:vm");
const ui=fs.readFileSync(require("node:path").join(__dirname,"..","archi","static","ui.js"),"utf8");
const start=ui.indexOf("let lockedLayoutEpoch="),end=ui.indexOf("function setBusy(",start);
assert(start>=0&&end>start);
const source=ui.slice(start,end);
const args={entry:"D01",first:"Living",second:"Studio",first_depth:3200,second_depth:3650,
  thickness:150,door_width:960,door_height:2150,path_width:900,path_height:2100};
const a=["Living","Studio"],b=["Studio","Living"];
const option=entry_order=>({entry_order,room_rects_xywh_mm:{Living:[0,0,8000,3200],Studio:[0,0,8000,3650]},
  clear_prism_xyzXYZ_mm:[3750,0,0,4650,7200,2100],outlines:[]});
function harness(){
  const nodes={};const downloads=[],calls=[];
  function node(tag){
    return {children:[],isConnected:true,tag,addEventListener(k,fn){this[k]=fn;},setAttribute(k,v){this[k]=v;},
      append(...children){this.children.push(...children);},replaceChildren(){this.children=[];},remove(){},
      click(){if(tag==="a")downloads.push(this.download);}};
  }
  const fields={...args},cap={fingerprint:"f".repeat(64)},project={id:"A",revision:2,project_features:{locked_layout_preview:cap},
    model:{length:8400,depth:7400,thickness:200,openings:[{id:"D01",wall:"south"}]}};
  const result={id:"A",revision:2,fingerprint:cap.fingerprint,entry:"D01",kind:"locked-two-room-preview",
    native_verified:true,committed:false,cut_z_mm:1000,options:[option(b)],refused:[{entry_order:a,reason:"blocked"}]};
  const headers={"Content-Type":"application/step","Content-Disposition":'attachment; filename="archi-locked-layout-r2-preview.step"'};
  const response={status:200,headers:{get:k=>headers[k]},blob:async()=>({size:2048})};
  const s={project,busy:false,isHistorical:p=>p.historical,$:k=>nodes[k]??=node(k),FormData:()=>null,
    route:r=>"/api/projects/"+s.project.id+r,send:async()=>result,document:{createElement:node,createElementNS:(ns,t)=>node(t),body:node("body")},
    setTimeout:fn=>fn(),URL:{createObjectURL:()=>"blob:test",revokeObjectURL:()=>{}},
    fetch:async(url,opts)=>{calls.push([url,opts.method,JSON.parse(opts.body)]);return response;}};
  s.FormData=function(){return Object.entries(fields).map(([k,v])=>[k,String(v)]);};
  const form=s.$("locked-layout-form");form.elements={entry:{value:"D01"}};
  vm.runInNewContext(source,s);
  return {s,result,form,fields,headers,calls,response,downloads,run:()=>form.submit({preventDefault(){}}),
    buttons:()=>s.$("layout-options").children.flatMap(c=>c.children.filter(n=>n.tag==="button")),
    message:()=>s.$("layout-status").textContent};
}
test("only approved order gets a control; pinned exact STEP body, no duplicate",async()=>{
  const h=harness();await h.run();assert.equal(h.buttons().length,1);
  const [button]=h.buttons();assert.equal(button.textContent,"Download preview STEP");
  h.result.options[0].entry_order=a;
  await Promise.all([button.click(),button.click()]);
  assert.deepEqual(h.calls,[["/api/projects/A/locked-layout-preview/step","POST",
    {...args,revision:2,fingerprint:"f".repeat(64),entry_order:b}]]);
  assert.deepEqual(h.downloads,["archi-locked-layout-r2-preview-option-1.step"]);
  assert.match(h.message(),/No changes saved/);assert.equal(button.disabled,false);
});
test("two permitted orders select independently",async()=>{
  const h=harness();h.result.options.push(option(a));h.result.refused=[];await h.run();
  assert.equal(h.buttons().length,2);await h.buttons()[1].click();
  assert.deepEqual(h.calls[0][2].entry_order,a);
  assert.deepEqual(h.downloads,["archi-locked-layout-r2-preview-option-2.step"]);
});
test("mixed approval, mismatched identity, stale or disabled source have no export",async()=>{
  for(const bad of [{native_verified:false},{committed:true},{entry:"D02"},{id:"B"},{revision:1},
    {fingerprint:"x"},{options:[option(a)]},{options:[option(["Living","Bad"])]},{kind:"wrong"},{cut_z_mm:400}]){
    const h=harness();Object.assign(h.result,bad);await h.run();assert.equal(h.buttons().length,0);
  }
  for(const mutate of [h=>h.s.project.historical=true,h=>delete h.s.project.project_features.locked_layout_preview]){
    const h=harness();mutate(h);await h.run();assert.equal(h.buttons().length,0);
  }
});
test("an edit, stale card, different fingerprint or project cannot fetch",async()=>{
  for(const mutate of [h=>h.form.input(),h=>h.fields.thickness++,h=>h.s.project={...h.s.project},
    h=>h.s.project.id="changed",h=>h.s.project.revision++,h=>h.s.project.project_features.locked_layout_preview.fingerprint="other"]){
    const h=harness();await h.run();const [old]=h.buttons();mutate(h);await old.click();assert.equal(h.calls.length,0);
  }
});
test("late STEP after field changes or superseding compare cannot download or alter status",async()=>{
  for(const failure of [true,false]){
    const h=harness();await h.run();
    let release;h.response.blob=()=>new Promise((ok,no)=>{release=()=>failure?no(Error("fault")):ok({size:5});});
    const job=h.buttons()[0].click();await new Promise(setImmediate);h.form.input();await h.run();
    const msg=h.message();release();await job;
    assert.deepEqual(h.downloads,[]);assert.equal(h.message(),msg);assert.equal(h.buttons().length,1);
  }
});
test("HTTP error, bad response, empty file or interrupted read retires all cards",async()=>{
  for(const change of [h=>h.response.status=404,h=>h.response.status=422,h=>h.headers["Content-Type"]="text/html",
    h=>delete h.headers["Content-Disposition"],h=>h.response.blob=()=>({size:0}),h=>h.response.blob=()=>{throw Error("lost")} ]){
    const h=harness();await h.run();change(h);await h.buttons()[0].click();
    assert.deepEqual(h.downloads,[]);assert.equal(h.buttons().length,0);assert.match(h.message(),/compare again/);
  }
});
