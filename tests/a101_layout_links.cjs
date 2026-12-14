"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const source=fs.readFileSync(__dirname+"/../archi/static/ui.js","utf8");
const html=fs.readFileSync(__dirname+"/../archi/static/index.html","utf8");
const controls=new Map();
for(const id of ["a101-layout","a101-layout-download","a101-layout-fallback","sheet-single-download"]){
  assert.equal(html.split('id="'+id+'"').length,2);
  controls.set(id,{removeAttribute(k){delete this[k];}});
}
const model={length:9000,depth:6500,openings:[]};
const ctx={project:{id:"pid",revision:5,model},viewerMode:"sheets",sheetCatalog:[],orthogonalProject:null,
  $:id=>controls.get(id),route:path=>"/api/projects/pid"+path,courtyardGraph:v=>v.model.schema};
vm.runInNewContext(source.slice(source.indexOf("function supportsPlanLayout("),source.indexOf("function selectSheet(")),ctx);
function select(id,url,expected){
  const item={id,preview_url:"/api/projects/pid/drawings/"+url};
  ctx.sheetCatalog=[item];
  ctx.singleSheetLink(item);
  assert.equal(ctx.$("a101-layout").hidden,!expected);
  assert.equal(ctx.$("a101-layout-download").href,expected?item.preview_url.replace("?",".dxf?"):undefined);
}
select("A101","A101?revision=5",true);
select("A301","A301?revision=5",false);
select("A101","A101?revision=4",false);
ctx.project.revision=4;
select("A101","A101?revision=4",true);
ctx.orthogonalProject="pid";
select("A101","A101?revision=4",false);
select("A101","orthogonal/A101?revision=4",true);
ctx.singleSheetLink();
assert.equal(ctx.$("a101-layout-download").href,undefined);
for(const invalid of [{window_assemblies:[{}]},{openings:[{wall:"west",width:900,center:1000},{wall:"west",width:700,center:1800}]}]){
  ctx.project.model={...model,...invalid};
  select("A101","orthogonal/A101?revision=4",false);
  assert.equal(ctx.$("a101-layout-fallback").hidden,false);
}
ctx.project.model={schema:"courtyard-ring-v1"};
select("C101","C101?revision=4",false);
assert.equal(ctx.$("a101-layout-fallback").hidden,false);
ctx.viewerMode="model";
select("C101","C101?revision=4",false);
assert.equal(ctx.$("a101-layout-fallback").hidden,true);
console.log("PASS selected, archived, orthogonal, stale, unsupported and cleared CAD links");
