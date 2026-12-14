const fs=require("node:fs"),vm=require("node:vm"),test=require("node:test"),assert=require("node:assert/strict");
const js=fs.readFileSync(require("node:path").join(__dirname,"..","archi","static","ui.js"),"utf8");
function slice(start,end){
  const a=js.indexOf(start),b=js.indexOf(end,a);
  assert(a>=0&&b>a,start);
  return js.slice(a,b);
}
function make(){
  const nodes={};
  const s={project:{id:"a",revision:9},reviewedChat:{id:"a",revision:9,instruction:"Move D31 100 mm east",
    proposal_token:"synthetic",operation:{type:"opening_center_shift"}},busy:false,busyEpoch:0,
    chatRecovery:null,chatProposalSerial:4,snapshotReview:null,posts:[],gets:[],saved:{id:"a",revision:10},
    $:id=>nodes[id]??={hidden:true,dataset:{},removeAttribute(){},addEventListener(k,f){this[k]=f;}},
    isHistorical:p=>p.archived,route:p=>p,status:m=>s.feedback=m,
    setBusy:v=>{if(v&&!s.busy)s.busyEpoch++;s.busy=v;},
    clearChatProposal:()=>{s.reviewedChat=null;s.chatProposalSerial++;},
    savedChatReceipt:(b,p)=>s.receipt=[b.revision,p.revision],
    clearChatCompareAnswer(){},clearCompare(){},
    request:async url=>{s.gets.push(url);return s.mesh();},
    mesh:()=>[],response:()=>({status:201,json:async()=>s.saved}),
    fetch:async(url,options)=>{s.posts.push([url,options.method,JSON.parse(options.body)]);return s.response();},
  };
  vm.runInNewContext([
    slice("function chatSay(","async function refreshChat("),
    slice("function action(","function resetResolution("),
    slice("async function load(","  bindCorridor(data);")+"clearChatProposal();chatSay('');}",
    slice("function chatNeedsReload()", '$("plan-form").addEventListener("submit"'),
    slice('$("chat-save").addEventListener("click"', 'function paintCourtyardPlan('),
  ].join("\n"),s);
  s.submit=()=>s.$("edit-form").submit({preventDefault(){}});
  s.save=()=>s.$("chat-save").click();
  s.message=()=>s.$("chat-status").textContent;
  return s;
}
async function blocked(s){
  assert.equal(s.busy,false);assert.equal(s.reviewedChat,null);
  assert.equal(s.chatNeedsReload(),true);
  assert.equal(s.$("chat-latest").hidden,false);
  const msg=s.message();s.chatSay("");assert.equal(s.message(),msg);
  await s.save();await s.submit();assert.equal(s.posts.length,1);
}
for(const mode of ["save","submit"]){
  test(mode+": apply once, mesh fails, recovery reads only",async()=>{
    const s=make();s.mesh=()=>{throw Error("private")};
    await Promise.all([s[mode](),s.save(),s.submit()]);
    assert.equal(s.message(),"Saved as revision 10. Preview didn’t load. Load latest.");
    assert.equal(s.receipt,undefined);assert.equal(s.project.revision,9);
    await blocked(s);
    s.mesh=()=>[];await s.load(s.saved);
    assert.equal(s.chatNeedsReload(),false);assert.equal(s.project.revision,10);
    assert.equal(s.posts.length,1);assert.equal(s.gets.length,2);
  });
  test(mode+": exact adjacent receipt",async()=>{
    const s=make();await s[mode]();assert.deepEqual(s.receipt,[9,10]);
    assert.deepEqual(s.posts,[["/chat/apply","POST",{revision:9,instruction:"Move D31 100 mm east",proposal_token:"synthetic"}]]);
    assert.deepEqual(s.gets,["/api/projects/a/export/mesh?revision=10"]);
  });
}
test("lost, malformed, wrong id, nonadjacent and non-201 never infer save",async()=>{
  for(const reply of [()=>{throw Error("disconnect")},()=>({status:201,json(){throw Error("broken")}}),
    ...[[201,"b",10],[201,"a",11],[201,"a","10"],[200,"a",10],[500,"a",10]].map(([status,id,revision])=>()=>({status,json:()=>({id,revision})}))]){
    const s=make();s.response=reply;await s.save();
    assert.match(s.message(),/^Save outcome unverified/);assert.deepEqual(s.gets,[]);await blocked(s);
  }
});
test("409 rejection preserves stale message, no mesh or retry",async()=>{
  const s=make();s.response=()=>({status:409,json:()=>({error:"Current revision has changed."})});
  await s.save();assert.equal(s.message(),"Current revision has changed.");await blocked(s);assert.deepEqual(s.gets,[]);
});
test("superseded response cannot bind after either async boundary",async()=>{
  for(const phase of ["response","mesh"])for(const replace of [
    s=>s.project={...s.project},s=>s.project={id:"b",revision:9},s=>s.chatProposalSerial++,
    s=>s.reviewedChat={...s.reviewedChat},s=>s.project.archived=true,s=>{s.setBusy(false);s.setBusy(true)}]){
    const s=make(),original=s[phase];
    s[phase]=()=>{replace(s);s.chatSay("new");return original();};
    await s.save();assert.equal(s.project.revision,9);assert.equal(s.message(),"new");
    assert.equal(s.gets.length,phase==="mesh"?1:0);assert.equal(s.receipt,undefined);
    assert.equal(s.busy,s.busyEpoch===2);
  }
});
