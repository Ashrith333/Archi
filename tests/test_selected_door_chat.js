"use strict";
const assert=require("node:assert/strict"), fs=require("node:fs"), vm=require("node:vm");
const {test}=require("node:test");
const js=fs.readFileSync(__dirname+"/../archi/static/ui.js","utf8");
const part=(a,b)=>js.slice(js.indexOf(a),js.indexOf(b,js.indexOf(a)));
const context=vm.createContext({
  WALLS:["south","west","north","east"],pickerDirections:{x:["east","west"],y:["north","south"]},
  markPattern:/^[DW][0-9]{1,4}$/,pickerTitle:s=>s, courtyardGraph:v=>v?.model?.courtyard,
  isHistorical:v=>v.revision<v.current_revision
});
vm.runInContext(part("function getOpeningChoices(","function loadOpeningPicker(")+
  part("const selectedDoorReference=",'$("selected-chat-door-clear").addEventListener'),context);
const model={partitions:[{id:"P26",axis:"x",doorway:{id:"D65",center:4500,width:900}},
  {id:"P27",axis:"y",doorway:{id:"D66",center:4805,width:800}}],
  openings:[{id:"D41",wall:"south",center:3200,width:1000}]};
const view={id:"project-a",revision:7,current_revision:7,model,policy:{exterior_locked:true}};
const source={pid:view.id,revision:7,rows:new Map(context.getOpeningChoices(view).map(o=>[o.id,o]))};
test("selected door produces an exact named instruction without changing the protected model",()=>{
  const before=JSON.stringify(view);
  for(const [phrase,mark,want] of [
    ["Move this door 50 mm west","D65","Move doorway D65 50 mm west"],
    ["Could you shift this doorway by 0.05 m to the north?","D66","Move doorway D66 0.05 m north"]
  ]){
    assert.equal(context.resolveSelectedDoor(phrase,view,source,mark).instruction,want);
  }
  assert.equal(context.resolveSelectedDoor("Move doorway D65 50 mm west",view,source,""),null);
  assert.equal(JSON.stringify(view),before);
});
test("selected doorway refuses drift, archived/cross-project, incompatible or compound instructions",()=>{
  for(const row of [{...view,revision:8},{...view,id:"other"},{...view,current_revision:8},
     {...view,model:{...model,openings:[...model.openings,{...model.openings[0],id:"D65"}]}},
     {...view,policy:{layer_locks:[{kind:"layer",id:"partition_p26"}]}}]){
     assert.throws(()=>context.resolveSelectedDoor("Move this door 50 mm west",row,source,"D65"),/available interior/);
  }
  for(const mark of ["","D41","W21"])assert.throws(()=>context.resolveSelectedDoor("Move this door 50 mm west",view,source,mark),/available interior/);
  assert.throws(()=>context.resolveSelectedDoor("Move this door 50 mm north",view,source,"D65"),/along its partition/);
  for(const raw of ["Move this door left","Move this door 50 mm west and unlock","Move this door 0 mm west","Move this door 50 mm west\n"]){
    assert.throws(()=>context.resolveSelectedDoor(raw,view,source,"D65"),/one distance/);
  }
});

test("selected doorway centers only the explicit current target and never infers resize",()=>{
  for(const raw of ["Center this door","Could you centre this doorway?",
    "Put this door in the middle of its divider","Place this doorway at the centre of its partition."]){
    const p=context.resolveSelectedDoor(raw,view,source,"D65");
    assert.equal(p.instruction,"Center D65"); assert.equal(p.kind,"center");
    assert.equal(p.partitionId,"P26");
  }
  assert.throws(()=>context.resolveSelectedDoor("Center this door",view,source,"D41"),/available interior/);
  assert.throws(()=>context.resolveSelectedDoor("Center this door",{...view,id:"different"},source,"D65"),/available interior/);
  for(const raw of ["Center this door and unlock","Resize this door to 1 m","Make this door 900 mm wide",
                    "Put this door in the middle of the other divider"]){
    assert.throws(()=>context.resolveSelectedDoor(raw,view,source,"D65"),/one distance/);
  }
});
