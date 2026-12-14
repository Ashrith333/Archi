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

