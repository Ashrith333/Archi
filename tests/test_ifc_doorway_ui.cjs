const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const {test}=require('node:test');
const {runInNewContext}=require('node:vm');

const source=readFileSync(join(__dirname,'../archi/static/ifc-inspection.js'),'utf8');
function page(initialReport){
  const elements=new Map();
  function element(){
    return {
      hidden:false,disabled:false,textContent:"",children:[],on:{},
      addEventListener(type,handler){this.on[type]=handler;},
      append(child){this.children.push(child);},
      replaceChildren(){this.children=[];}
    };
  }
  function get(id){
    if(!elements.has(id))elements.set(id,element());
    return elements.get(id);
  }
  const file=get("pdf-file"), requests=[];
  file.files=[{name:"test.ifc",size:8}];
  const report={kind:"ifc_inspection",committed:false,schema:"IFC4",
    profile_match:true,storeys:[],totals:{walls:0,slabs:0,doors:0,windows:0},
    unresolved:{walls:0,slabs:0,doors:0,windows:0},source_unit:"mm",opening_elements:0};
  const api={ok:true,json:()=>Promise.resolve(report)};
  if(initialReport!==undefined)report.doorway_geometry=initialReport;
  runInNewContext(source,{
    document:{getElementById:get,createElement:element}, AbortController,
    MutationObserver:class {observe(){}}, queueMicrotask,
    fetch:async(url,opts)=>{requests.push([url,opts.method,opts.body]);return api;}
  });
  return {get,file,requests,api,report,check:()=>get("inspect-ifc-button").on.click()};
}

test('doorway results distinguish geometry from unresolved cases and reset for a new file',async()=>{
  const block="0123456789ABCDEFGHIJKL";
  const p=page({rows:[
    {mark:"D1",status:"verified",width_mm:932,height_mm:2134,thickness_mm:213},
    {mark:"D2",status:"host_mismatch",reason:"Offset opening"},
    {mark:"d3",status:"obstructed",blocking_guids:[block,"<img>"]},
    {mark:"D4",status:"unresolved",reason:"Unsupported geometry"},
    {mark:"D5",status:"verified",width_mm:null,height_mm:2134,thickness_mm:213}
  ]});
  await p.check();
  assert.equal(p.get("inspect-ifc-doorways").hidden,false);
  assert.match(p.get("inspect-ifc-doorway-scope").textContent,/Does not check access, egress, or construction compliance/);
  const rows=p.get("inspect-ifc-doorway-rows").children.map(x=>x.textContent);
  assert.equal(rows.length,5);
  assert.match(rows[0],/^D1 · Through-opening confirmed.*932 × 2[,. ]?134 × 213 mm/);
  assert.match(rows[1],/^D2 · Does not pass through.*Offset opening/);
  assert.match(rows[2],/^d3 · Overlaps another modeled element.*0123456789ABCDEFGHIJKL$/);
  assert.match(rows[3],/^D4 · Not verified.*Unsupported geometry/);
  assert.match(rows[4],/^D5 · Not verified.*valid opening dimensions/);
  assert.deepEqual(p.requests,[["/api/ifc-inspection","POST",p.file.files[0]]]);
  p.file.on.change();
  assert.equal(p.get("inspect-ifc-doorways").hidden,true);
  assert.equal(p.get("inspect-ifc-doorway-rows").children.length,0);
  assert.equal(p.get("inspect-ifc-doorway-note").textContent,"");
});

test('missing and empty evidence preserves previous behavior; output is bounded',async()=>{
  const p=page();
  for(const value of [undefined,{rows:[]}]){
    p.report.doorway_geometry=value;
    await p.check();
    assert.equal(p.get("inspect-ifc-doorways").hidden,true);
  }
  p.report.doorway_geometry={rows:[],reason:"Too many doorway candidates."};
  await p.check();
  assert.equal(p.get("inspect-ifc-doorways").hidden,false);
  assert.equal(p.get("inspect-ifc-doorway-note").textContent,"Too many doorway candidates.");
  p.report.doorway_geometry={rows:Array.from({length:65},()=>({
    mark:"<img>",status:"toString",reason:"x".repeat(400)}))};
  await p.check();
  const rows=p.get("inspect-ifc-doorway-rows").children;
  assert.equal(rows.length,64);
  assert.equal(rows[0].textContent,"Doorway · Not verified. "+"x".repeat(240));
  assert.match(p.get("inspect-ifc-doorway-note").textContent,/first 64/);
  p.api.ok=false;
  await p.check();
  assert.equal(p.get("inspect-ifc-doorways").hidden,true);
  assert.equal(p.get("inspect-ifc-doorway-rows").children.length,0);
});
