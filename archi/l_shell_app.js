"use strict";
const prefix="/measured-l-shell", el=id=>document.getElementById(id);
const fields=["outer","inner","closed","thickness","height","slab"];
let pending=null, mesh=[],a=-.7,b=.7,busy=false;
function status(message){ el("status").textContent=message; }
function controls(){
  sourceControls();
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
let planMeasurements=null, viewMode="3d";
function switchView(next){
  viewMode=next; updateViews();
}
function updateViews(){
  const ready=Boolean(planMeasurements);
  const top=ready&&viewMode==="plan";
  el("view-modes").hidden=!ready;
  el("mode-3d").setAttribute("aria-pressed",String(!top));
  el("mode-plan").setAttribute("aria-pressed",String(top));
  el("view").hidden=top;
  el("plan").hidden=!top;
  el("orbit").hidden=el("mesh-note").hidden=top||!mesh.length;
}
function drawPlan(m){
  // Canonical display is +X right / +Y up. Preserve exact integer-to-integer
  // model distances until the single shared viewbox scale is applied.
  const xs=m.outer.map(p=>p[0]), ys=m.outer.map(p=>p[1]);
  const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
  const w=x1-x0,d=y1-y0;
  const scale=Math.min(580/w,340/d);
  const left=(720-w*scale)/2+12, top=(480-d*scale)/2-8;
  const proj=([x,y])=>[left+(x-x0)*scale,top+(y1-y)*scale];
  const polygon=vertices=>vertices.map((v,i)=>(i?"L":"M")+proj(v).join(" ")).join(" ")+" Z";
  el("plan-outline").setAttribute("d",polygon(m.outer)+" "+polygon(m.inner));
  const right=left+w*scale,bottom=top+d*scale, dimX=left-22,dimY=bottom+22;
  el("plan-dimension-lines").setAttribute("d",
    `M ${left} ${bottom+5} V ${dimY+5} M ${right} ${bottom+5} V ${dimY+5} M ${left} ${dimY} H ${right} `+
    `M ${left-5} ${top} H ${dimX-5} M ${left-5} ${bottom} H ${dimX-5} M ${dimX} ${top} V ${bottom}`);
  const integer=new Intl.NumberFormat("en-US",{maximumFractionDigits:0});
  for(const [id,value] of [["plan-width",w],["plan-depth",d],["plan-thickness",m.thickness]])
    el(id).textContent=integer.format(value)+" mm";
}
function planFrom(m){
  planMeasurements=m;
  drawPlan(m);
  updateViews();
}
function clearPlan(){
  planMeasurements=null; viewMode="3d"; updateViews();
  for(const field of ["plan-width","plan-depth","plan-thickness"])el(field).textContent="";
  for(const path of ["plan-outline","plan-dimension-lines"])el(path).removeAttribute("d");
}
el("mode-3d").onclick=()=>switchView("3d");
el("mode-plan").onclick=()=>switchView("plan");
function render(){
  const canvas=el("view"),ctx=canvas.getContext("2d");
  ctx.clearRect(0,0,canvas.width,canvas.height);
  updateViews();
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
let dxfSource=null;
function sourceControls(){
  for(const id of ["dxf-source","inspect-dxf","dxf-outer","dxf-inner","dxf-height","dxf-slab","review-dxf"])
    el(id).disabled=busy||Boolean(pending);
}
function resetDxf(){
  dxfSource=null; el("dxf-choices").hidden=true; el("dxf-status").textContent="";
  for(const id of ["dxf-outer","dxf-inner"])el(id).replaceChildren();
}
function dxfLabel(p){
  const xs=p.points_mm.map(q=>q[0]),ys=p.points_mm.map(q=>q[1]);
  return `#${p.index} · ${p.layer} · ${Math.max(...xs)-Math.min(...xs)} × ${Math.max(...ys)-Math.min(...ys)} mm`;
}
el("dxf-source").onchange=resetDxf;
el("inspect-dxf").onclick=async ()=>{
  if(busy||pending)return;
  const file=el("dxf-source").files[0];
  if(!file||!file.size||file.size>1048576){el("dxf-status").textContent="Choose an ASCII DXF up to 1 MiB.";return;}
  resetDxf();busy=true;controls();
  try{
    const bytes=new Uint8Array(await file.arrayBuffer());
    let plain="";
    for(let i=0;i<bytes.length;i+=8192)plain+=String.fromCharCode(...bytes.subarray(i,i+8192));
    const dxf_base64=btoa(plain);
    const result=await call("/inspect-dxf",{dxf_base64});
    const count=result.contours.length;
    el("dxf-status").textContent=`${result.dxf_version} · Source units: ${result.source_length_unit} · ${count} eligible contours`+
      (result.ambiguous_contours?` · ${result.ambiguous_contours} duplicate contours excluded`:"");
    if(count<2)return;
    for(const id of ["dxf-outer","dxf-inner"]){
      const select=el(id);
      select.append(new Option("Choose explicitly",""));
      for(const p of result.contours)select.append(new Option(dxfLabel(p),String(p.index)));
    }
    dxfSource=dxf_base64;
    el("dxf-choices").hidden=false;
  }catch(e){el("dxf-status").textContent=e.message;}
  finally{busy=false;controls();}
};
function showSource(record){
  const p=record.dxf_source;
  el("source-readback").textContent=p
    ?`DXF source units: ${p.source_length_unit}. Outer #${p.outer.index} (${p.outer.layer}); inner #${p.inner.index} (${p.inner.layer}). Exact reviewed geometry only. No drawing stored.`:"";
  el("source-vertices").hidden=!p;
  if(p){
    const f=points=>points.map(([x,y])=>`(${x}, ${y})`).join(" · ");
    el("vertex-values").textContent=`Outer: ${f(record.measurements.outer)}
Inner: ${f(record.measurements.inner)}`;
  }else el("vertex-values").textContent="";
}
el("review-dxf").onclick=async ()=>{
  if(busy||pending||!dxfSource)return;
  busy=true;controls();status("Checking the exact selected contours…");
  try{
    const dxf={dxf_base64:dxfSource,outer_index:Number(el("dxf-outer").value),inner_index:Number(el("dxf-inner").value),
      height:Number(el("dxf-height").value),slab:Number(el("dxf-slab").value)};
    const result=await call("/review-dxf",dxf);
    pending={dxf,ticket:result.ticket};mesh=result.mesh;describe(result.review);showSource(result.review);
    planFrom(result.review.measurements);switchView("plan");
    status("Review only. Nothing is saved. Confirm to create a locked shell.");render();
  }catch(e){status(e.message);}
  finally{busy=false;controls();}
};
el("form").onsubmit=async event=>{
  event.preventDefault();if(busy||pending)return;
  busy=true;controls();status("Checking the measured contours…");
  try{
    const measurements=dimensions(), result=await call("/review",measurements);
    pending={measurements,ticket:result.ticket};mesh=result.mesh;describe(result.review);showSource(result.review);planFrom(result.review.measurements);
    status("Review only. Nothing is saved. Confirm to create a locked shell.");
    render();
  }catch(error){status(error.message);}
  finally{busy=false;controls();}
};
el("cancel").onclick=async ()=>{
  if(!pending||busy)return;busy=true;controls();
  try{
    await call("/cancel",pending);pending=null;mesh=[];clearPlan();render();el("summary").textContent="";showSource({});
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
    describe(record);showSource(record);mesh=triangles;planFrom(record.measurements);render();
    if(record.capabilities.step){el("step").href=prefix+path[1]+"/step";el("step").hidden=false;}
    el("plan-dxf").href=prefix+path[1]+"/plan-dxf";el("plan-dxf-download").hidden=false;
    status("Revision 1 · Exterior locked · Read-only");
  }catch(error){status(error.message);}
}
reopen();
