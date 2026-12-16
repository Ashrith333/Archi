const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const {test}=require('node:test');

const src=readFileSync(join(__dirname,'../archi/static/guided-evidence.js'),'utf8');
const from=src.indexOf('function edgeCandidate('),to=src.indexOf('by("evaluate").onclick',from);
assert(from>=0&&to>from);
const make=Function('original','roi','by','inRoi', '"use strict";\n'+
  src.slice(from,to)+'\nreturn edgeCandidate;');
const w=320,h=155,a=[40,60],b=[280,60];
function raster(lines){
  const data=new Uint8Array(w*h*4).fill(255);
  for(let x=40;x<=280;x++)for(const [start,end] of lines){
    const y=Math.round(start+(end-start)*(x-40)/240),i=4*(y*w+x);
    data[i]=data[i+1]=data[i+2]=0;
  }
  return make({getContext:()=>({getImageData:()=>({data})})},[0,0,w,h],
    ()=>({checked:false}),([x,y])=>x>=0&&x<w&&y>=0&&y<h);
}
test('an isolated slope still produces a local evidence line',()=>{
  assert.deepEqual(raster([[56,64]])(a,b).points,[[40,56],[280,64]]);
});
test('equal repeated parallel lines are refused as ambiguous',()=>{
  const result=raster([[56,56],[64,64]])(a,b);
  assert.equal(result.points,undefined);
  assert.match(result.text,/refused.*100%.*100%/);
});
test('equal opposite slopes sharing exactly the same midpoint are ambiguous',()=>{
  const result=raster([[56,64],[64,56]])(a,b);
  assert.equal(result.points,undefined);
  assert.match(result.text,/refused.*100%.*100%/);
});
