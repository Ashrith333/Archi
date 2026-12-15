"use strict";
const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const {join}=require("node:path");
const source=fs.readFileSync(join(__dirname,"..","archi","measured_l_v2_browser.js"),"utf8");
const id="a".repeat(32);
function setup(){
  const elements=new Map();
  const el=k=>{if(!elements.has(k))elements.set(k,{hidden:true,textContent:"",attrs:{},
    setAttribute(k,v){this.attrs[k]=v;},removeAttribute(k){delete this.attrs[k];}});return elements.get(k);};
  const context=vm.createContext({el,projectId:id,moveOptions:null,optionsEpoch:0});
  vm.runInContext(source.slice(source.indexOf("function measuredOptionTargets("),source.indexOf("function controls()")),context);
  return {...context,el,context};
}
const base={revision:2,exterior_locked:true,source_origin_mm:[-640,235],
  measurements:{units:"mm",outer_closed:true,inner_closed:true,thickness:180,
    outer:[[-640,235],[9550,235],[9550,4145],[6010,4145],[6010,7415],[-640,7415]],
    inner:[[-460,7235],[5830,7235],[5830,3965],[9370,3965],[9370,415],[-460,415]]},
  change:{bounds_mm:[820,4929.5,0,4470,5050.5,2485]},
  partition:{axis:"x",start_mm:820,end_mm:4470,centerline_mm:4990,thickness_mm:121,height_mm:2485}};
const xBox=c=>[820,c-60.5,0,4470,c+60.5,2485];
const options=[5070,5150].map(centerline_mm=>({centerline_mm,bounds_mm:xBox(centerline_mm)}));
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
      bounds_mm:xBox(centerline_mm),added_mm3:900,removed_mm3:900}))};
  for(const bad of [{...r,id:"c".repeat(32)},{...r,revision:3},{...r,ticket:{}},{...r,options:[...r.options].reverse()}]){
    assert.throws(()=>show(bad,payload,base));assert.equal(context.moveOptions,null);
  }
  show(r,payload,base);
  assert.equal(el("move-options-result").hidden,false);
  assert.match(el("move-option-b").textContent,/5150 mm/);
  assert.equal(el("move-option-a-plot").attrs.viewBox,el("move-option-b-plot").attrs.viewBox);
  assert.equal(el("move-option-a-shell").attrs.d,el("move-option-b-shell").attrs.d);
  assert.equal(el("move-option-a-saved").attrs.d,el("move-option-b-saved").attrs.d);
  assert.notEqual(el("move-option-a-target").attrs.d,el("move-option-b-target").attrs.d);
  clear();
  assert.equal(context.moveOptions,null);assert.equal(el("move-options-result").hidden,true);
  for(const key of ["a","b"]){
    assert.equal(el("move-option-"+key+"-plot").attrs.viewBox,undefined);
    assert.equal(el("move-option-"+key+"-target").attrs.d,undefined);
  }
});

test("A and B use the same model coordinates and preserve odd half-mm edges",()=>{
  const {measuredOptionsPlan:plan}=setup();
  const r=plan(base,options);
  assert.deepEqual([r.w,r.d,r.wall],[10190,7180,180]);
  assert.equal(r.viewBox,"-509.5 -7689.5 11209 8199");
  assert.match(r.outline,/^M0 0 L10190 0 L10190 -3910 L6650 -3910/);
  assert.equal(r.saved,"M820 -4929.5 L4470 -4929.5 L4470 -5050.5 L820 -5050.5 Z");
  assert.equal(r.paths[0],"M820 -5009.5 L4470 -5009.5 L4470 -5130.5 L820 -5130.5 Z");
  assert.equal(r.paths[1],"M820 -5089.5 L4470 -5089.5 L4470 -5210.5 L820 -5210.5 Z");
  for(const i of [0,1]){
    const drift=structuredClone(options);drift[i].bounds_mm[4]+=.001;
    assert.throws(()=>plan(base,drift),/Neither option/);
  }
  assert.throws(()=>plan({...base,source_origin_mm:[-500,235]},options));
});

test("reflected/reversed contour and Y-wall are projected without a second orientation change",()=>{
  const {measuredOptionsPlan:plan}=setup();
  const rotated=structuredClone(base);
  const reflect=loop=>loop.map(([x,y])=>[-y,x]).reverse();
  for(const k of ["outer","inner"])rotated.measurements[k]=reflect(base.measurements[k]);
  rotated.source_origin_mm=[-7415,-640];
  rotated.partition={...base.partition,axis:"y",centerline_mm:2190};
  const yBox=c=>[c-60.5,820,0,c+60.5,4470,2485];
  rotated.change={bounds_mm:yBox(2190)};
  const r=plan(rotated,[2170,2110].map(centerline_mm=>({centerline_mm,bounds_mm:yBox(centerline_mm)})));
  assert.deepEqual([r.w,r.d],[7180,10190]);
  assert.equal(r.paths[0],"M2109.5 -820 L2230.5 -820 L2230.5 -4470 L2109.5 -4470 Z");
  assert.equal(r.paths[1],"M2049.5 -820 L2170.5 -820 L2170.5 -4470 L2049.5 -4470 Z");
  assert.match(r.outline,/^M0 0 L0 -6650 L3270 -6650/);
});
