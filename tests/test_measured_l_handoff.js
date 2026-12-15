"use strict";
const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const {join}=require("node:path"),{webcrypto,createHash}=require("node:crypto");
const source=fs.readFileSync(join(__dirname,"..","archi","static","ui.js"),"utf8");
function setup(crypto=webcrypto){
  const dom={};
  const $=name=>dom[name]??={hidden:true,textContent:"",dataset:{},setAttribute(){},replaceChildren(){}};
  const copied=[];
  const ctx=vm.createContext({crypto,$,inspectionSerial:0,clearDxfShell(){},dxfInspectionSource(){return null;},
    navigator:{clipboard:{async writeText(value){copied.push(value);}}}});
  vm.runInContext(source.slice(source.indexOf("function clearDxfInspection(){"),source.indexOf("function renderDxfInspection(data){")),ctx);
  return {...ctx,$,copied};
}
const outer=[[-640,235],[9550,235],[9550,4145],[6010,4145],[6010,7415],[-640,7415]];
const inner=[[-460,7235],[5830,7235],[5830,3965],[9370,3965],[9370,415],[-460,415]];
const pair=(a=outer,b=inner)=>({layers:[{source_off:false,source_frozen:false}],
  primitives:[a,b].map(points=>({kind:"LWPOLYLINE",closed:true,points}))});
test("preview tolerates reversed paths, axes, starts and ordering",()=>{
  const {looksLikeMeasuredLPair:looks}=setup();
  for(const x of [1,-1])for(const y of [1,-1])for(const swap of [true,false]){
    const transform=p=>p.map(([a,b])=>swap?[b*y,a*x]:[a*x,b*y]);
    assert.equal(looks(pair(transform([...inner.slice(3),...inner.slice(0,3)]),transform(outer).reverse())),true);
  }
});
test("ignore rectangles, open, hidden, duplicates, diagonal, fractional, crossed, nonuniform and extra linework",()=>{
  const {looksLikeMeasuredLPair:looks}=setup();
  for(const bad of [pair(outer.slice(0,4)),pair(outer,outer),pair(outer,inner.map(([x,y])=>[x+1,y])),
      pair(outer,inner.map(([x,y])=>[x+.001,y])),pair([outer[0],outer[2],outer[1],...outer.slice(3)]),
      pair(outer,inner.map(([x,y])=>[x===5830?5800:x,y]))])assert.equal(looks(bad),false);
  for(const change of [p=>p.primitives[0].closed=false,p=>p.layers[0].source_off=true,
      p=>p.layers[0].source_frozen=true,p=>p.primitives.push(p.primitives[1]),p=>p.primitives[1].kind="LINE"]){
    const bad=pair();change(bad);assert.equal(looks(bad),false);
  }
});
test("hash entirely locally, never publish a stale result, clear on change, refuse continuation without digest",async()=>{
  const file=new Blob(["synthetic bytes"]);
  const {showMeasuredLHint:show,clearDxfInspection:clear,$,copied}=setup();
  await show(pair(),file,()=>false);
  assert.equal($("measured-l-hint").hidden,true);
  await show(pair(),file,()=>true);
  const digest=createHash("sha256").update("synthetic bytes").digest("hex").match(/.{8}/g).join(" ");
  assert.equal($("measured-l-fingerprint").textContent,"File SHA-256: "+digest);
  assert.equal($("measured-l-hint").hidden,false);
  assert.equal($("measured-l-instructions").hidden,false);
  assert.equal($("measured-l-copy").disabled,false);
  await $("measured-l-copy").onclick();
  assert.deepEqual(copied,[digest.replaceAll(" ","")]);
  clear();
  assert.equal($("measured-l-copy").onclick,null);
  assert.equal($("measured-l-fingerprint").textContent,"");
  assert.equal($("measured-l-hint").hidden,true);
  const no=setup(null);
  await no.showMeasuredLHint(pair(),file,()=>true);
  assert.equal(no.$("measured-l-instructions").hidden,true);
});
test("archive compares the same local fingerprint without preselecting contours",async()=>{
  const script=fs.readFileSync(join(__dirname,"..","archi","measured_l_v2_browser.js"),"utf8");
  const dom={},el=name=>dom[name]??={replaceChildren(){this.options=[];},append(v){this.options.push(v);}};
  const file=new Blob(["synthetic bytes"]);
  el("dxf-file").files=[file];
  let task;
  const digest=createHash("sha256").update("synthetic bytes").digest("hex");
  const context=vm.createContext({el,project:null,draftShell:null,inspectedFile:null,inspectedDigest:null,inspectedMatch:null,
    run:(message,action)=>task=action(),say(){},Option:class{constructor(label,value){this.value=value;}},btoa,
    call:async(route,data)=>{
      assert.equal(route,"/inspect-dxf");
      assert.equal(data.dxf_base64,btoa("synthetic bytes"));
      return {dxf_version:"R2018",source_length_unit:"cm",source_sha256:digest,
          contours:[outer,inner].map((points_mm,i)=>({points_mm,index:i+1,layer:"test"}))};
    }});
  vm.runInContext(script.slice(script.indexOf("function clearDxfInspection(){"),script.indexOf('el("dxf-form").onsubmit')),context);
  el("dxf-inspect").onclick();await task;
  assert.equal(context.inspectedDigest,digest);
  assert.ok(el("dxf-status").textContent.endsWith("File SHA-256: "+digest.match(/.{8}/g).join(" ")));
  for(const id of ["dxf-outer","dxf-inner"])assert.equal(el(id).options[0].value,"");
  el("dxf-file").onchange();
  assert.equal(el("dxf-status").textContent,"");
  assert.equal(context.inspectedDigest,null);
  el("dxf-match-main").checked=true;
  el("dxf-match-main").onchange();
  el("dxf-expected").value=digest.match(/.{8}/g).join(" ").toUpperCase();
  el("dxf-inspect").onclick();await task;
  assert.equal(context.inspectedMatch,digest);
  assert.match(el("dxf-status").textContent,/Original file matched/);
  el("dxf-expected").oninput();
  assert.equal(el("dxf-form").hidden,true);
  el("dxf-expected").value="0".repeat(64);
  el("dxf-inspect").onclick();
  await assert.rejects(task,/same original DXF/);
  assert.equal(el("dxf-form").hidden,true);
  assert.equal(context.inspectedMatch,null);
});
