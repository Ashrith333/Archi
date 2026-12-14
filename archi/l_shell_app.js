"use strict";
const prefix="/measured-l-shell", el=id=>document.getElementById(id);
const fields=["outer","inner","closed","thickness","height","slab"];
let pending=null, mesh=[],a=-.7,b=.7,busy=false;
function status(message){ el("status").textContent=message; }
function controls(){
  el("confirm").hidden=!pending;
  for (const id of [...fields,"sample","create","cancel"]) el(id).disabled=busy||(Boolean(pending)&&fields.includes(id))||(Boolean(pending)&&id==="sample");
  el("form").querySelector("button[type=submit]").disabled=busy||Boolean(pending);
}
async function call(path,body){
  const response=await fetch(prefix+path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});
  const data=await response.json();
  if(!response.ok) throw Error(data.error||"Could not complete the local operation.");
  return data;
}
function coordinates(id){
  return el(id).value.trim().split(/\r?\n/).map(line=>{
    if(!/^\s*-?\d{1,10}\s*,\s*-?\d{1,10}\s*$/.test(line)) throw Error("Enter one whole-mm x,y pair per line.");
    return line.split(",").map(Number);
  });
}
function dimensions(){
  return {units:"mm",outer:coordinates("outer"),inner:coordinates("inner"),
    outer_closed:el("closed").checked,inner_closed:el("closed").checked,
    thickness:Number(el("thickness").value),height:Number(el("height").value),slab:Number(el("slab").value)};
}
function describe(record){
  const m=record.measurements;
  el("summary").textContent=`Wall thickness ${m.thickness} mm · Height ${m.height} mm · Slab ${m.slab} mm · Source origin (${record.source_origin_mm.join(", ")}) mm`;
}
function render(){
  const canvas=el("view"),ctx=canvas.getContext("2d");
  ctx.clearRect(0,0,canvas.width,canvas.height);
  el("orbit").hidden=el("mesh-note").hidden=!mesh.length;
  if(!mesh.length){delete canvas.dataset.triangles;return;}
  const sq=mesh.flatMap(layer=>layer.vertices);
  const m=[0,1,2].map(i=>(Math.min(...sq.map(v=>v[i]))+Math.max(...sq.map(v=>v[i])))/2);
  const transform=([x,y,z])=>{
    x-=m[0];y-=m[1];z-=m[2];
    const u=x*Math.cos(a)-y*Math.sin(a),v=x*Math.sin(a)+y*Math.cos(a);
    return [u,Math.sin(b)*v-Math.cos(b)*z];
  };
  const projected=sq.map(transform);
  const scale=Math.min(...[0,1].map((i)=>((i?canvas.height:canvas.width)*.86)/(2*Math.max(...projected.map(v=>Math.abs(v[i]))))));
  for(const layer of mesh){
    ctx.strokeStyle=layer.name==="slab"?"#966418":"#174e93";
    ctx.lineWidth=1.25;
    const points=layer.vertices.map(transform).map(([x,y])=>[canvas.width/2+x*scale,canvas.height/2+y*scale]);
    ctx.beginPath();
    for(const [p,q,r] of layer.triangles){ctx.moveTo(...points[p]);ctx.lineTo(...points[q]);ctx.lineTo(...points[r]);ctx.closePath();}
    ctx.stroke();
  }
  canvas.dataset.triangles=String(mesh.reduce((n,p)=>n+p.triangles.length,0));
}
el("left").onclick=()=>{a-=.22;render();};
el("right").onclick=()=>{a+=.22;render();};
el("tilt").onclick=()=>{b=b>1.15?.27:b+.24;render();};
el("sample").onclick=()=>{
  el("outer").value="700,-300\n11000,-300\n11000,3970\n7380,3970\n7380,8500\n700,8500";
  el("inner").value="930,-70\n10770,-70\n10770,3740\n7150,3740\n7150,8270\n930,8270";
  el("closed").checked=true;el("thickness").value="230";el("height").value="3170";el("slab").value="195";
};
el("form").onsubmit=async event=>{
  event.preventDefault();if(busy||pending)return;
  busy=true;controls();status("Checking the measured contours…");
  try{
    const measurements=dimensions(), result=await call("/review",measurements);
    pending={measurements,ticket:result.ticket};mesh=result.mesh;describe(result.review);
    status("Review only. Nothing is saved. Confirm to create a locked shell.");
    render();
  }catch(error){status(error.message);}
  finally{busy=false;controls();}
};
el("cancel").onclick=async ()=>{
  if(!pending||busy)return;busy=true;controls();
  try{
    await call("/cancel",pending);pending=null;mesh=[];render();el("summary").textContent="";
    status("Review cancelled. Nothing was saved.");
  }catch(error){status(error.message);}
  finally{busy=false;controls();}
};
el("create").onclick=async ()=>{
  if(!pending||busy)return;busy=true;controls();
  try{const result=await call("/create",pending);location.assign(prefix+"/p/"+result.id);}
  catch(error){status(error.message);busy=false;controls();}
};
async function reopen(){
  const path=location.pathname.match(/^\/measured-l-shell(\/p\/[0-9a-f]{32})$/);
  if(!path)return;
  el("inputs").hidden=true;
  el("view-title").textContent="Saved measured shell";
  try{
    const [record,triangles]=await Promise.all([call(path[1]+"/model"),call(path[1]+"/mesh")]);
    if(record.schema!=="measured_orthogonal_l_shell_v1"||record.revision!==1)throw Error("Unsupported saved model.");
    describe(record);mesh=triangles;render();
    if(record.capabilities.step){el("step").href=prefix+path[1]+"/step";el("step").hidden=false;}
    status("Revision 1 · Exterior locked · Read-only");
  }catch(error){status(error.message);}
}
reopen();
