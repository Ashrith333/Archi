"use strict";
const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const {join}=require("node:path");
const source=fs.readFileSync(join(__dirname,"..","archi","measured_l_v2_browser.js"),"utf8");
const id="a".repeat(32);
function setup(){
  const elements=new Map();
  const el=k=>{if(!elements.has(k))elements.set(k,{hidden:true,textContent:""});return elements.get(k);};
  const context=vm.createContext({el,projectId:id,moveOptions:null,optionsEpoch:0});
  vm.runInContext(source.slice(source.indexOf("function measuredOptionTargets("),source.indexOf("function controls()")),context);
  return {...context,el,context};
}
const base={revision:2,exterior_locked:true,partition:{axis:"x",centerline_mm:4990}};
test("two explicit P01 positions accept exact integers on one correct axis",()=>{
  const {measuredOptionTargets:parse}=setup();
  const x=parse("Compare P01 at Y 5070 mm or Y 5150 mm",base);
  assert.equal(JSON.stringify(x),'{"revision":2,"normal_axis":"y","centerlines_mm":[5070,5150]}');
  assert.equal(parse("Compare P01 at X 5070 mm and X 5150 mm?",{...base,partition:{axis:"y",centerline_mm:4990}}).normal_axis,"x");
});
test("options parser refuses wrong axis, geometry heuristics, fractional, duplicate, no-op or ambiguity",()=>{
  const {measuredOptionTargets:parse}=setup();
  for(const s of ["Compare P01 at X 5070 mm or X 5150 mm","Compare P01 at Y 5070 mm or X 5150 mm",
    "Compare P01 at Y 5070.1 mm or Y 5150 mm","Compare P01 at Y 5 m or Y 5150 mm",
    "Compare P01 at Y 4990 mm or Y 5150 mm","Compare P01 at Y 5070 mm or Y 5070 mm",
    "Compare P01 at Y 5070 mm or Y 5150 mm and move the best one","Compare the partition nearby",
    "Compare P01 at Y 0 mm or Y 5150 mm"])assert.throws(()=>parse(s,base));
  assert.throws(()=>parse("Compare P01 at Y 5070 mm or Y 5150 mm",{...base,revision:3}));
});
test("exact option receipt is project/revision/order-bound, fallback never enables choice",()=>{
  const {showMoveOptions:show,measuredOptionTargets:parse,clearMoveOptions:clear,el,context}=setup();
  const payload=parse("Compare P01 at Y 5070 mm or Y 5150 mm",base);
  const r={kind:"measured_l_move_options",id,revision:2,revision_sha256:"b".repeat(64),partition:"P01",
    normal_axis:"y",current_centerline_mm:4990,exterior_locked:true,committed:false,
    options:[5070,5150].map(centerline_mm=>({centerline_mm,delta_mm:centerline_mm-4990,
      bounds_mm:[820,5000,0,4470,5200,2485],added_mm3:900,removed_mm3:900}))};
  for(const bad of [{...r,id:"c".repeat(32)},{...r,revision:3},{...r,ticket:{}},{...r,options:[...r.options].reverse()}]){
    assert.throws(()=>show(bad,payload,base));assert.equal(context.moveOptions,null);
  }
  show(r,payload,base);
  assert.equal(el("move-options-result").hidden,false);
  assert.match(el("move-option-b").textContent,/5150 mm/);
  clear();
  assert.equal(context.moveOptions,null);assert.equal(el("move-options-result").hidden,true);
});
