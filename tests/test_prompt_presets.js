"use strict";
const assert=require("node:assert/strict"), fs=require("node:fs"), vm=require("node:vm");
const {test}=require("node:test");
const src=fs.readFileSync(__dirname+"/../archi/static/ui.js","utf8");
const fragment=src.slice(src.indexOf("// Prompt presets:"),src.indexOf("// End prompt presets."));
const KEY="archi.prompt-presets.v1";
function setup(raw=null){
  let data=raw,writes=0,blocked=false;
  const events={},nodes=new Map();
  const node=id=>{
    if(!nodes.has(id))nodes.set(id,{
      value:"",options:[],disabled:false,events:{},focus(){},
      addEventListener(name,fn){this.events[name]=fn;},
      dispatchEvent(e){this.events[e.type]?.(e);},
      replaceChildren(...options){this.options=options;this.value=options[0]?.value??"";}
    });
    return nodes.get(id);
  };
  const storage={getItem(k){assert.equal(k,KEY);return data;},
    setItem(k,v){assert.equal(k,KEY);if(blocked)throw Error("quota");writes++;data=v;}};
  const env=vm.createContext({$:node,document:{createElement(){return {}}},
    window:{localStorage:storage,addEventListener:(n,f)=>events[n]=f},
    Event:class {constructor(type){this.type=type}},
    fetch(){throw Error("preset fired a request");}
  });
  vm.runInContext(fragment,env);
  return {node,events,writeCount:()=>writes,raw:()=>data,block:()=>{blocked=true;},
          click:id=>node(id).events.click(),names:()=>node("preset-choice").options.map(x=>x.textContent)};
}
test("prompt preset writes only bounded named text, and insert invalidates just like typing",()=>{
  const h=setup();let inputs=0;
  h.node("instruction").addEventListener("input",()=>inputs++);
  h.node("preset-title").value="<img src=x onerror=fail()>";
  h.node("instruction").value="Move doorway D65 180 mm east";
  h.click("preset-save");
  assert.equal(inputs,1);assert.equal(h.writeCount(),1);
  assert.deepEqual(JSON.parse(h.raw()),[{title:"<img src=x onerror=fail()>",prompt:"Move doorway D65 180 mm east"}]);
  assert.ok(h.names().includes("<img src=x onerror=fail()>"));
  h.click("preset-use");
  assert.equal(inputs,2);assert.equal(h.node("instruction").value,"Move doorway D65 180 mm east");
  h.node("instruction").value="Different unsent text";
  h.click("preset-use");
  assert.equal(inputs,2);assert.equal(h.node("instruction").value,"Different unsent text");
  h.click("preset-remove");assert.equal(h.writeCount(),2);assert.deepEqual(JSON.parse(h.raw()),[]);
});
test("prompt presets keep built-ins and refuse corrupt, out-of-scope, and unavailable storage",()=>{
  for(const bad of ["{", "null", JSON.stringify([{title:"Review design assumptions",prompt:"x"}]),
                    JSON.stringify([{title:"X",prompt:"multi\nline"}])," ".repeat(20001)]){
    const h=setup(bad);
    assert.equal(h.names().length,3);
    h.node("preset-title").value="New";
    h.node("instruction").value="Move doorway D65 100 mm east";
    h.click("preset-save");assert.equal(h.writeCount(),0);assert.equal(h.raw(),bad);
    h.node("instruction").value="";
    h.click("preset-use");assert.equal(h.node("instruction").value,"What assumptions are we using?");
  }
  const h=setup();
  h.node("instruction").disabled=true;
  h.click("preset-use");assert.equal(h.node("instruction").value,"");
  h.node("instruction").disabled=false;h.node("instruction").value="Test prompt";
  for(const title of ["","review design assumptions","a".repeat(41),"hidden\u200Econtrol"]){
    h.node("preset-title").value=title;h.click("preset-save");assert.equal(h.writeCount(),0);
  }
  h.node("preset-title").value="Quota test";h.block();h.click("preset-save");assert.equal(h.writeCount(),0);
  assert.match(h.node("preset-status").textContent,/Could not store/);
  const full=setup(JSON.stringify(Array.from({length:20},(_,i)=>({title:"Row "+i,prompt:"Prompt"}))));
  full.node("preset-title").value="Over limit";full.node("instruction").value="Prompt";
  full.click("preset-save");assert.equal(full.writeCount(),0);
  assert.match(full.node("preset-status").textContent,/20 presets/);
});
