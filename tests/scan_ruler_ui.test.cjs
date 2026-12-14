"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path");
const {metadata,gridPoint,tapAllowed,validReview,validMeasurement,validDecimal,Session}=require("../archi/static/ruler.js");
const id="d".repeat(64);
function header(turn,extra={}){
  const swap=turn===90||turn===270;
  const obj={Source:id,Width:"800",Height:"600",Rotation:String(turn),
    "Display-Width":swap?"600":"800","Display-Height":swap?"800":"600",...extra};
  return {get:key=>obj[key.replace(/^X-Archi-Scan-/,"")]??null};
}
test("metadata binds unrotated width/height, display is already oriented",()=>{
  for(const r of [0,90,180,270])assert.deepEqual(metadata(header(r)),{source:id,width:800,height:600,rotation:r});
  for(const bad of [header(90,{"Display-Width":"800"}),header(0,{Width:"-1"}),header(0,{Source:null}),header(45),header(0,{Height:"8000","Display-Height":"8000"})])
    assert.throws(()=>metadata(bad));
});
const rect={left:-29.5,top:9.25,width:400,height:300};
test("grid mapping after fit, pan and zoom; right and bottom are exclusive",()=>{
  for(const zoom of [.5,1,2,4,8]){
    const b={...rect,width:rect.width*zoom,height:rect.height*zoom};
    const point=(x,y)=>gridPoint(b,800,600,b.left+x*b.width,b.top+y*b.height);
    assert.deepEqual(point(0,0),[0,0]);assert.deepEqual(point(.5,.5),[400,300]);
    assert.deepEqual(point(.99999,.99999),[799,599]);
    for(const p of [[1,1],[0,1],[-.1,0],[NaN,.2]])assert.equal(point(...p),null);
  }
});
test("gestures cancel on drift, redirected pointer, new layout and non-primary release",()=>{
  const start={rect,id:7,x:20,y:30},e={pointerId:7,isPrimary:true,clientX:22,clientY:31};
  assert.equal(tapAllowed(start,e,rect),true);
  for(const patch of [{isPrimary:false},{clientX:27},{pointerId:4}])
    assert.equal(tapAllowed(start,{...e,...patch},rect),false);
  assert.equal(tapAllowed(start,e,{...rect,left:5}),false);
  assert.equal(tapAllowed(null,e,rect),false);
});
test("explicit decimal strings only",()=>{
  for(const x of [".5","0","1e2","2m","3/8","1.2345678"," 1",1,null])assert.equal(validDecimal(x),false);
  assert.ok(validDecimal("3.500"));
});
const common={review_digest:id,committed:false,scope:"scan-reference-only"};
test("review requires explicit read-only shape; approximate result bound to same digest",()=>{
  const r={...common,primary_mm_per_pixel:"10",check_mm_per_pixel:"10.1",first_reference_mm:"4000",
    check_reference_mm:"3030",difference_percent:"1",maximum_difference_percent:1,requires_confirmation:true};
  assert.ok(validReview(r));
  for(const patch of [{committed:true},{scope:null},{difference_percent:"1.1"},{requires_confirmation:false},{primary_mm_per_pixel:"0"}])
    assert.equal(validReview({...r,...patch}),false);
  const m={...common,approximate:true,approximate_length_mm:"<1"};
  assert.ok(validMeasurement(m,id));
  assert.equal(validMeasurement(m,"a".repeat(64)),false);
  assert.equal(validMeasurement({...m,approximate:false},id),false);
});
test("editing references clears every derived value but leaves unrelated points",()=>{
  const s=new Session();s.info={source:id};s.refs=[[1,2]];s.accepted=true;s.review={};s.segment=[[4,5]];s.reading={};
  s.dropScale();assert.equal(s.info.source,id);assert.deepEqual(s.refs,[[1,2]]);
  assert.deepEqual([s.accepted,s.review,s.segment,s.reading],[false,null,null,null]);
  s.reset();assert.equal(s.info,null);assert.deepEqual(s.refs,[]);
});
test("file change rejects late preview success, error and cleanup even when transport ignores abort",async()=>{
  for(const error of [false,true]){
    const s=new Session(),events=[];
    let finish,signal;
    const first=s.invoke(sig=>{signal=sig;return new Promise((res,rej)=>{finish=()=>error?rej(new Error("old")):res(1)});},
      ()=>events.push("old"),()=>events.push("old error"),()=>events.push("old done"));
    s.reset();assert.ok(signal.aborted);
    await s.invoke(async()=>2,v=>events.push(v),()=>events.push("new error"),()=>events.push("new done"));
    finish();await first;
    assert.deepEqual(events,[2,"new done"]);
  }
});
test("all literal DOM references resolve without inline scripts or project/storage APIs",()=>{
  const read=kind=>fs.readFileSync(path.join(__dirname,"../archi/static/ruler."+kind),"utf8");
  const html=read("html"),js=read("js");
  const dynamic=new Set();
  for(const k of ["a","b"]){
    assert.ok(js.includes('makeRow("'+k+'"'));
    for(const suffix of ["length","unit","edit","span"]){
      assert.ok(js.includes('"ruler-"+key+"-'+suffix+'"'));
      dynamic.add(k+"-"+suffix);
    }
  }
  for(const [,key] of js.matchAll(/\$\("([\w-]+)"\)/g))assert.ok(dynamic.has(key)||html.includes('id="ruler-'+key+'"'),key);
  assert.doesNotMatch(js,/localStorage|sessionStorage|indexedDB|\/api\/projects|innerHTML/);
  assert.doesNotMatch(html,/<script(?![^>]*src=)|\son\w+=/);
});
