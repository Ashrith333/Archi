// node tests/presentation_raster.cjs — deterministic, no browser or network.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const js=fs.readFileSync(path.join(__dirname,'../archi/static/ui.js'),'utf8');
const between=(a,b)=>js.slice(js.indexOf(a),js.indexOf(b,js.indexOf(a)));
const {presentationParts:select,rasterPresentation:draw}=Function('"use strict";'+
  between('function layerId(', 'function hasFrames(')+between('function presentationParts(', '// End presentation raster')+
  ';return {presentationParts,rasterPresentation}')();
const rect=(layer,x,y,X,Y,z)=>({layer,vertices:[[x,y,z],[X,y,z],[X,Y,z],[x,Y,z]],triangles:[[0,1,2],[2,3,0]]});
const gap=x=>[rect('wall_left',0,0,x,10,3),rect('wall_right',x+2,0,10,10,3)];
const prior=gap(4),saved=gap(6),before=JSON.stringify([prior,saved]);
const source={parts:prior,id:'court',revision:3},archive={id:'court',revision:3};
assert.equal(select(source,archive,prior,null),prior);
assert.throws(()=>select(source,{...archive,revision:4},prior,null));
assert.throws(()=>select(source,{...archive,id:'other'},prior,null));
assert.throws(()=>select(source,archive,saved,null));
assert.throws(()=>select(source,archive,prior,new Set()));
assert.deepEqual(select(source,archive,prior,new Set(['wall_right'])),[prior[1]]);
const image=(parts,angle='above',tone='neutral')=>draw(parts,angle,tone,200,200);
const a=image(prior),b=image(saved),rgb=(img,x,y)=>Array.from(img.slice(4*(200*y+x),4*(200*y+x)+3));
assert.deepEqual(rgb(a,100,100),[244,246,247]);
assert.notDeepEqual(rgb(b,100,100),rgb(a,100,100));
assert.deepEqual(rgb(b,134,100),[244,246,247]);
assert.notDeepEqual(rgb(a,134,100),rgb(b,134,100));
const slab=rect('slab',0,0,10,10,0),backed=image([slab,...prior]);
assert.deepEqual(backed,image([...prior,slab]));
assert.deepEqual(rgb(backed,100,100),rgb(image([slab]),100,100));
assert.deepEqual(rgb(backed,40,100),rgb(a,40,100));
const outline=buf=>buf.filter((_,i)=>i%4===0).map(v=>v!==buf[0]?1:0);
for(const angle of ['above','se','sw','ne','nw']){
  const neutral=image([...saved,slab],angle),warm=image([...saved,slab],angle,'warm');
  assert.deepEqual(outline(neutral),outline(warm));assert.notDeepEqual(neutral,warm);
  assert.deepEqual(neutral,image([...saved,slab],angle));
}
assert.notDeepEqual(image(saved,'se'),image(saved,'sw'));
assert.equal(JSON.stringify([prior,saved]),before);
assert.equal(draw(prior,'se','warm',1920,1200).length,1920*1200*4);
console.log('PASS: archive, layer filtering, moving gap, z occlusion, 5 views x 2 finishes, deterministic geometry, full-size RGBA');

// Exercise UI registration, including old cached HTML or a browser lacking canvas.
const html=fs.readFileSync(path.join(__dirname,'../archi/static/index.html'),'utf8');
const ids=[...html.matchAll(/id="(presentation[^"]*)"/g)].map(m=>m[1]);
assert.equal(ids.length,6);
assert.equal(new Set(ids).size,6);
const mounted=Function('$','project','meshes','document','ImageData','savedSplitView','exportScope','shownLayers',
  '"use strict";const busy=false;'+between('function layerId(', 'function hasFrames(')+
  js.slice(js.indexOf('function presentationParts('))+
  '\npresentationSource={id:project.id,revision:project.revision,parts:meshes};refreshPresentation();return refreshPresentation;');
function bind(mode,split=false){
  const events={},nodes={},downloads=[];
  for(const id of ids)nodes[id]={addEventListener:(ev,fn)=>{events[id+':'+ev]=fn;}};
  nodes.presentation.open=true;
  nodes['presentation-angle'].value='se';
  nodes['presentation-tone'].value='neutral';
  const canvas=nodes['presentation-preview'];
  if(mode==='absent')delete nodes['presentation-preview'];
  canvas.getContext=()=>mode==='null'?null:{putImageData:img=>{canvas.image=img;}};
  canvas.toDataURL=()=> 'data:image/png;base64,MOCK';
  const project={...archive};
  const refresh=mounted(id=>nodes[id],project,prior,{createElement:()=>({click(){downloads.push(this.download);}})},
    class {constructor(pixels,w,h){this.width=w;this.height=h;this.data=pixels;}},
    ()=>split,{value:'visible'},()=>['wall_left']);
  return {events,nodes,canvas,project,downloads,refresh};
}
assert.deepEqual(bind('absent').events,{});
const disabled=bind('null');
assert.equal(disabled.nodes['presentation-save'].disabled,true);
assert.match(disabled.nodes['presentation-note'].textContent,/unavailable/);
const ui=bind('normal');
assert.deepEqual(Object.keys(ui.events).sort(),['presentation-angle:change','presentation-save:click','presentation-tone:change','presentation:toggle']);
assert.equal(ui.canvas.image.width,1920);assert.equal(ui.canvas.image.height,1200);
ui.events['presentation-save:click']();
assert.deepEqual(ui.downloads,['archi-court-r3-se-neutral-visible.png']);
ui.project.revision=4;
ui.events['presentation-save:click']();
assert.equal(ui.downloads.length,1);
ui.refresh();assert.equal(ui.nodes['presentation-save'].disabled,true);
const split=bind('normal',true);
split.events['presentation-save:click']();
assert.deepEqual(split.downloads,['archi-court-r3-se-neutral-all.png']);
console.log('PASS: 6 unique bindings; toggle, camera, finish, download handlers; absent/null canvas; stale revision; layer vs split scope');
