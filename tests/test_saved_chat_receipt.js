const fs=require("node:fs"),vm=require("node:vm"),test=require("node:test"),assert=require("node:assert/strict");
const js=fs.readFileSync(require("node:path").join(__dirname, "..", "archi", "static", "ui.js"),"utf8");
const body=js.slice(js.indexOf("function savedChatReceipt("),js.indexOf('$("chat-save").addEventListener("click"'));
function make(){
  const controls={"compare-tools":{hidden:false},"compare-form":{requestSubmit(){s.submits++}},
    "chat-status":{append(b){s.button=b;b.isConnected=true}}};
  const s={project:{id:"a",revision:2},base:{id:"a",revision:1},saved:{id:"a",revision:2},
    isHistorical:p=>p.archived,document:{createElement(){return {addEventListener(k,v){this[k]=v}}}},
    busy:false,reviewedChat:null,snapshotReview:null,courtyardReview:null,submits:0,
    historyPanel:{hidden:false},compareFrom:{value:"1",focus(){},scrollIntoView(){}},compareTo:{value:"2"},
    $:id=>controls[id],chatSay:m=>{s.note=m;if(s.button)s.button.isConnected=false},
    showInspector:async k=>{assert.equal(k,"history");return true}};
  vm.runInNewContext(body,s);
  s.start=()=>s.savedChatReceipt(s.base,s.saved);
  return s;
}
test("uncommitted label uses source revision",()=>{
  assert.match(js,/chat-draft-heading"\).textContent=\x60Proposed change · Not saved · Based on revision \$\{sourceRevision\}/);
});
test("exact pair opens History and submits only comparison",async()=>{
  const s=make();s.start();assert.equal(s.note.trim(),"Saved as revision 2.");assert.equal(s.submits,0);
  assert.equal(s.button.type,"button");assert.equal(s.button.textContent,"Compare revisions 1 → 2");
  await s.button.click();assert.equal(s.submits,1);assert.equal(s.$("compare-tools").open,true);
});
test("no shortcut on wrong project, nonadjacent, historical or unsupported revision",()=>{
  for(const change of [s=>s.base.id="b",s=>s.project.id="b",s=>s.base.revision=0,s=>s.project.archived=true,s=>s.$("compare-tools").hidden=true]){
    const s=make();change(s);s.start();assert.equal(s.button,undefined);
  }
});
test("reject stale, superseded, hidden or incomplete result after async fetch",async()=>{
  for(const change of [s=>s.project.revision++,s=>s.project.id="b",s=>s.historyPanel.hidden=true,s=>s.chatSay("new draft"),
    s=>s.compareFrom.value="0",s=>s.compareTo.value="3",s=>s.busy=true,s=>s.reviewedChat={},s=>s.snapshotReview={},s=>s.courtyardReview={}]) {
    const s=make();s.start();s.showInspector=async()=>{change(s);return true};await s.button.click();assert.equal(s.submits,0);
  }
  const s=make();s.start();s.showInspector=async()=>false;await s.button.click();assert.equal(s.submits,0);
});
test("two concurrent clicks generate just one compare",async()=>{
  const s=make();s.start();await Promise.all([s.button.click(),s.button.click()]);assert.equal(s.submits,1)
});
test("unsorted History selects numeric 9 → 10 for a later save, not 1 → 2", async()=>{
  const s=make();
  s.base.revision=9;s.project.revision=s.saved.revision=10;
  s.compareFrom.replaceChildren=s.compareTo.replaceChildren=()=>{};
  s.Option=function(){};s.clearCompare=()=>{};
  const sync=js.slice(js.indexOf("function syncCompareRevisions("),js.indexOf("for(const sel of [compareFrom,compareTo]"));
  vm.runInNewContext(sync,s);
  s.showInspector=async()=>{s.syncCompareRevisions([10,1,3,9,2].map(revision=>({revision})));return true};
  s.start();
  assert.equal(s.button.textContent,"Compare revisions 9 → 10");
  await s.button.click();
  assert.equal(s.compareFrom.value,"9");assert.equal(s.compareTo.value,"10");
  assert.equal(s.submits,1);
});
