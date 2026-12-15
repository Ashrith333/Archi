"use strict";
const assert=require("node:assert/strict"), test=require("node:test"), fs=require("node:fs"), vm=require("node:vm");
const js=fs.readFileSync(require("node:path").join(__dirname,"..","archi","static","ui.js"),"utf8");
const start=js.indexOf("// BEGIN saved model view data"),end=js.indexOf("// END saved model view data");
assert(start>=0&&end>start);
const scope={INITIAL_AZIMUTH:-0.64,INITIAL_ELEVATION:0.61};
vm.runInNewContext(js.slice(start,end)+
  'globalThis.api={modelViewDecode,modelViewName,modelViewResolve,modelViewLayerMap,modelViewOrientation};',scope);
const api=scope.api, a="a".repeat(32),b="b".repeat(32);
const layers=[["north",false],["east",true],["partition_p26",true]];
const row={name:"Interior plan",camera:"plan",layers};
const encode=(views,project=a)=>JSON.stringify({version:1,project,views});
const decoded=(rows,pid=a)=>api.modelViewDecode(encode(rows),pid);
const normalized=thing=>JSON.parse(JSON.stringify(thing));
test("local model view codec accepts only the four bounded, project-bound data components",()=>{
  assert.deepEqual(normalized(decoded([row])),[row]);
  assert.deepEqual(normalized(api.modelViewDecode(null,a)),[]);
  assert.equal(decoded([row],b),null);
  assert.deepEqual(normalized(api.modelViewDecode(encode([row],b),b)),[row]);
  assert.equal(api.modelViewDecode(encode([row]),"wrong"),null);
  for(const camera of ["constructor","__proto__","oriented",["plan"],{},3,null])
    assert.equal(decoded([{...row,camera}]),null);
  assert.equal(decoded([{...row,revision:1}]),null);
});
test("names are trimmed and normalized, duplicate or malformed data is rejected as a whole",()=>{
  assert.equal(api.modelViewName("  cafe\u0301  "),"café");
  for(const name of [" ","line\nbreak","☀".repeat(41),"dir\u202econtrol","a\u2028b"])
    assert.equal(api.modelViewName(name),null);
  assert.equal(decoded([row,{...row,name:"INTERIOR PLAN"}]),null);
  assert.equal(decoded([{...row,name:" Interior plan " }]),null);
  assert.equal(decoded(Array.from({length:13},(_,i)=>({...row,name:"View "+i}))),null);
  assert.equal(api.modelViewDecode('{"version":2}',a),null);
  assert.equal(api.modelViewDecode(" ".repeat(120001),a),null);
});
test("exact saved layer IDs are restored, with new layers visible and stale IDs ignored",()=>{
  const outcome=api.modelViewResolve(layers,["north","east","extra","slab"]);
  assert.deepEqual(normalized([...outcome.next]),[["north",false],["east",true],["extra",true],["slab",true]]);
  assert.equal(outcome.retired,1);assert.equal(outcome.introduced,2);
  assert.equal(api.modelViewResolve(layers,["north"]),null);
  assert.equal(api.modelViewResolve(layers,["new_slab"]),null);
  assert.equal(api.modelViewResolve(layers,["north","north"]),null);
  for(const invalid of [[["bad id",true]],[["north","false"]],[["north",true],["north",false]],[["north",false]],[]])
    assert.equal(api.modelViewLayerMap(invalid),null);
});
