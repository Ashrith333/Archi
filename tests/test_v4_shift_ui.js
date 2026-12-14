const fs=require("node:fs"),vm=require("node:vm"),test=require("node:test"),assert=require("node:assert/strict");
const ui=fs.readFileSync(require("node:path").join(__dirname,"..","archi","static","ui.js"),"utf8");
const helper=ui.slice(ui.indexOf("function proposalMeshes("),ui.indexOf("function faceAssemblyWall("));
const s={layerId:m=>m.layer||m.name,editMmFormat:new Intl.NumberFormat("en",{useGrouping:false})};
vm.runInNewContext(helper,s);
function fixture(){
  const o={type:"v4_spanning_shift",origin:"chat",partition_id:"P26",branch_id:"P27",opening:"D65",
    branch_opening:"D66",shift_axis:"y",delta_mm:250,from_mm:3000,to_mm:3250,
    branch_endpoint:"start",branch_from_mm:3060,branch_to_mm:3310};
  const view={id:"fixture",revision:4,policy:{exterior_locked:true},model:{partitions:[
    {id:"P26",axis:"x",centerline:3000,topology:"spanning",doorway:{id:"D65"}},
    {id:"P27",axis:"y",host:"P26",topology:"branch",start:3060,end:6300,doorway:{id:"D66"}}]}};
  const meshes=["partition_p26","partition_p27"].map(layer=>({layer,vertices:[[0,0,0],[0,1,0],[1,0,0]],triangles:[[0,1,2]]}));
  const result={id:view.id,revision:4,committed:false,proposal_token:"a".repeat(64),operation:o,
    preview:{units:"mm",base_revision:4,meshes}};
  return {o,result,view,meshes,read:()=>s.spanningShiftReview(result,view)};
}
test("whole-partition preview describes the wall, not a doorway station or window frames",()=>{
  const {title,detail}=fixture().read();
  assert.equal(title,"Move P26 250 mm north with doorway D65.");
  assert.equal(detail,"P27 shortens by 250 mm to stay connected. Doorway D66 stays in place. The exterior stays locked and unchanged.");
});
test("direction and branch length adapt to the active host and contact end",()=>{
  for(const axis of ["x","y"])for(const edge of ["start","end"])for(const delta of [-50,50]){
    const h=fixture(),[a,b]=h.view.model.partitions;
    b.axis=axis;a.axis=axis==="x"?"y":"x";
    if(edge==="end")b.end=2940;
    Object.assign(h.o,{shift_axis:axis,delta_mm:delta,to_mm:3000+delta,branch_endpoint:edge,
      branch_from_mm:b[edge],branch_to_mm:b[edge]+delta});
    const {title,detail}=h.read();
    assert.ok(title.includes(axis==="x"?(delta>0?"east":"west"):(delta>0?"north":"south")));
    assert.ok(detail.includes((edge==="start"?-delta:delta)>0?"lengthens":"shortens"));
  }
});
test("mismatched, stale, incomplete or locked-off previews cannot offer a Save",()=>{
  for(const mutate of [h=>h.result.id="b",h=>h.view.revision++,h=>h.result.committed=true,h=>h.result.proposal_token="",
    h=>h.view.policy.exterior_locked=false,h=>h.o.origin="old",h=>h.o.branch_id="P26",h=>h.o.opening="D66",
    h=>h.o.branch_opening="D65",h=>h.o.shift_axis="x",h=>h.o.delta_mm=0,h=>h.o.to_mm++,h=>h.o.branch_to_mm++,
    h=>h.o.branch_endpoint="end",h=>h.view.model.partitions[1].host="P29",h=>h.result.preview.base_revision++,
    h=>h.result.preview.units="cm",h=>h.meshes.pop(),h=>h.meshes[1].layer="partition_p26",h=>h.meshes[0].triangles=[]]){
    const h=fixture();mutate(h);assert.throws(h.read,/preview does not match/);
  }
  assert.ok(ui.indexOf('op?.type==="v4_spanning_shift"?spanningShiftReview(result,project)')<ui.indexOf('reviewedChat={...result,instruction}'));
});


function pairFixture(){
  const h=fixture(),{view,result}=h;
  view.revision=result.revision=result.preview.base_revision=5;
  view.model.partitions[0].centerline=3250;
  view.model.partitions[1].centerline=6250;
  view.model.partitions[0].doorway.width=900;
  view.model.partitions[1].doorway.width=800;
  view.model.partitions[0].doorway.center=3655;
  view.model.partitions[1].doorway.center=4750;
  result.preview.changes=[{},{}];
  const steps=[{opening:"D65",partition_id:"P26",axis:"x",delta_mm:100,from_mm:3655,to_mm:3755},
    {opening:"D66",partition_id:"P27",axis:"y",delta_mm:150,from_mm:4750,to_mm:4900}];
  const o=result.operation={type:"v4_door_pair",origin:"chat",schema:1,base_revision:5,
    base_sha256:"b".repeat(64),request_sha256:"c".repeat(64),steps};
  return {...h,o,steps,read:()=>s.v4DoorPairReview(result,view)};
}
test("door pair shows both ordered stations and preserves submitted direction",()=>{
  const h=pairFixture();
  assert.deepEqual([...h.read()],["1. D65 on P26: 100 mm east · X 3655 → 3755 mm","2. D66 on P27: 150 mm north · Y 4750 → 4900 mm"]);
  h.meshes.reverse();h.steps.reverse();
  for(const step of h.steps){step.delta_mm*=-1;step.to_mm=step.from_mm+step.delta_mm;}
  assert.deepEqual([...h.read()],["1. D66 on P27: 150 mm south · Y 4750 → 4600 mm","2. D65 on P26: 100 mm west · X 3655 → 3555 mm"]);
});
test("door pair rejects partial, stale, mismatched or reordered data before save is enabled",()=>{
  for(const mutate of [h=>h.result.id="other",h=>h.view.revision++,h=>h.result.committed=true,h=>h.result.proposal_token="",
    h=>h.view.policy.exterior_locked=false,h=>h.o.origin="old",h=>h.o.request_sha256="",h=>h.o.base_revision--,
    h=>h.steps.pop(),h=>h.steps[1].opening="D65",h=>h.steps[0].axis="y",h=>h.steps[1].from_mm++,
    h=>h.steps[0].to_mm++,h=>h.steps[1].delta_mm=0,h=>h.result.preview.changes.pop(),
    h=>h.result.preview.units="cm",h=>h.meshes.reverse(),h=>h.meshes.pop(),h=>h.meshes[0].triangles=[]]){
    const h=pairFixture();mutate(h);assert.throws(h.read,/doorway pair does not match/);
  }
  const index=ui.indexOf('op?.type==="v4_door_pair"?v4DoorPairReview(result,project)');
  assert.ok(index>=0&&index<ui.indexOf('reviewedChat={...result,instruction}'));
});

test("door markers preserve both jamb spans, follow the toggle and never survive a revision switch",()=>{
  const h=pairFixture(),marks=flag=>JSON.parse(JSON.stringify(s.v4DoorPairMarks(h.result,h.view,flag)));
  h.read();
  assert.deepEqual(marks(false),[
    {layer:"partition_p26",a:[3205,3250,0],b:[4105,3250,0],mid:[3655,3250,0]},
    {layer:"partition_p27",a:[6250,4350,0],b:[6250,5150,0],mid:[6250,4750,0]}]);
  assert.deepEqual(marks(true),[
    {layer:"partition_p26",a:[3305,3250,0],b:[4205,3250,0],mid:[3755,3250,0]},
    {layer:"partition_p27",a:[6250,4500,0],b:[6250,5300,0],mid:[6250,4900,0]}]);
  h.view.revision++;
  assert.deepEqual(marks(true),[]);
});

test("single midpoint review checks exact host, station, CAD layer and R6 parent",()=>{
  function centered(){
    const h=pairFixture();
    h.o.type="v4_door_center";
    h.view.operation={type:"v4_door_pair"};
    h.o.base_revision=h.view.revision=h.result.revision=h.result.preview.base_revision=6;
    const p=h.view.model.partitions[1];
    p.doorway.center=4900;p.start=3310;p.end=6300;
    h.steps.shift();h.meshes.shift();
    Object.assign(h.steps[0],{from_mm:4900,to_mm:4805,delta_mm:-95});
    h.result.preview.changes=[{layer:"partition_p27",status:"modified"}];
    return h;
  }
  const h=centered();
  assert.deepEqual([...h.read()],["1. D66 on P27: 95 mm south · Y 4900 → 4805 mm"]);
  assert.deepEqual([...s.v4DoorPairMarks(h.result,h.view,true)[0].mid],[6250,4805,0]);
  for(const edit of [x=>x.view.model.partitions[1].start++,x=>x.view.operation.type="restore",
      x=>x.result.preview.changes[0].layer="partition_p26",x=>x.steps.push(x.steps[0])]){
    const x=centered();edit(x);assert.throws(x.read,/midpoint/);
  }
});

test("one offset or recenter resolves against the active post-brief host",()=>{
  function repeated(){
    const x=pairFixture();
    x.o.type="v4_door_offset";
    x.view.operation={type:"design_context_update"};
    x.view.revision=x.o.base_revision=x.result.revision=x.result.preview.base_revision=8;
    x.steps.shift();x.meshes.shift();
    const branch=x.view.model.partitions[1];
    branch.start=3310;branch.end=6300;branch.doorway.center=4900;
    Object.assign(x.steps[0],{from_mm:4900,to_mm:4975,delta_mm:75});
    x.result.preview.changes=[{layer:"partition_p27",status:"modified"}];
    return x;
  }
  const x=repeated();
  assert.deepEqual([...x.read()],["1. D66 on P27: 75 mm north · Y 4900 → 4975 mm"]);
  assert.deepEqual([...s.v4DoorPairMarks(x.result,x.view,true)[0].mid],[6250,4975,0]);
  x.o.type="v4_door_recenter";assert.throws(x.read,/midpoint/);
  Object.assign(x.steps[0],{to_mm:4805,delta_mm:-95});
  assert.deepEqual([...x.read()],["1. D66 on P27: 95 mm south · Y 4900 → 4805 mm"]);
  for(const edit of [v=>v.view.revision++,v=>v.view.operation.type="restore",v=>v.view.policy.exterior_locked=false,
      v=>v.result.preview.changes[0].layer="partition_p26",v=>v.steps[0].opening="D65",v=>v.steps[0].axis="x",
      v=>v.view.revision=v.o.base_revision=v.result.revision=v.result.preview.base_revision=15]){
    const v=repeated();edit(v);assert.throws(v.read,/doorway move/);
  }
});
