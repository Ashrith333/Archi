"use strict";
const by=id=>document.getElementById(id);
const fields=["A1","A2","B1","B2","E1","E2"];
const target=by("target"), canvas=by("canvas"), ctx=canvas.getContext("2d"),status=by("status");
let original,roi,fileEpoch=0,witnessLine=null,sha="";
function input(id,label,type="number"){
 const l=document.createElement("label"),i=document.createElement("input");
 l.className="inline";l.htmlFor=id;l.textContent=label+" ";i.id=id;i.type=type;i.min=0;i.step="any";l.append(i);return l;
}
for(const [name,label] of [["crop-x","Left"],["crop-y","Top"],["crop-w","Width"],["crop-h","Height"]])by("cropfields").append(input(name,label));
for(const id of fields){
 const opt=document.createElement("option");opt.value=id;opt.textContent=id+(id.startsWith("E")?" rough edge":" witness");target.append(opt);
 const row=document.createElement("div");row.append(input(id+"x",id+" x"),input(id+"y",id+" y"));
 by(id.startsWith("E")?"edgefields":"witnesses").append(row);
 if(id==="A2"||id==="B2")row.append(input(id[0]+"mm",id[0]+" span (mm)"));
}
function note(text,refused=false){status.textContent=text;status.dataset.refused=String(refused)}
function val(id){const s=by(id).value.trim();return s!==""&&Number.isFinite(Number(s))?Number(s):null}
function point(id){const x=val(id+"x"),y=val(id+"y");return !Number.isInteger(x)||!Number.isInteger(y)?null:[x,y]}
function inRoi(p){return roi&&p&&p[0]>=roi[0]&&p[1]>=roi[1]&&p[0]<roi[0]+roi[2]&&p[1]<roi[1]+roi[3]}
function scale(p,q){return Math.hypot(p[0]-q[0],p[1]-q[1]);}
function draw(){
 if(!original)return;
 const [x,y,w,h]=roi;
 if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
 ctx.filter=by("invert").checked?"invert(1)":"none";ctx.drawImage(original,x,y,w,h,0,0,w,h);ctx.filter="none";
 const font=Math.max(10,w*.031);
 ctx.font=`bold ${font}px system-ui`;ctx.lineWidth=Math.max(2,w/330);
 const labels=[];
 for(const [a,b,color] of [["A1","A2","#dc7813"],["B1","B2","#1765ac"],["E1","E2","#23955a"]]){
  const p=point(a),q=point(b);
  ctx.strokeStyle=color;
  if(inRoi(p)&&inRoi(q)){ctx.beginPath();ctx.moveTo(p[0]-x,p[1]-y);ctx.lineTo(q[0]-x,q[1]-y);ctx.stroke();}
  for(const [label,pos] of [[a,p],[b,q]])if(inRoi(pos)){
   const [u,v]=[pos[0]-x,pos[1]-y];ctx.beginPath();ctx.arc(u,v,font*.25,0,2*Math.PI);ctx.stroke();
   labels.push([label,u,v,color]);
  }
 }
 if(witnessLine){const [a,b]=witnessLine;ctx.strokeStyle="#b13ee5";ctx.beginPath();
 ctx.moveTo(a[0]-x,a[1]-y);ctx.lineTo(b[0]-x,b[1]-y);ctx.stroke();}
 const boxes=[];
 for(const [text,u,v,color] of labels){
   const tw=ctx.measureText(text).width+7,th=font+5,pad=font*.6;
   const pos=[[u+pad,v-pad-th],[u-tw-pad,v-pad-th],[u+pad,v+pad],[u-tw-pad,v+pad],
              [u+pad,v+pad+th],[u-tw-pad,v+pad+th],[u+pad,v-pad-th*2],[u-tw-pad,v-pad-th*2]];
   const clamp=(x,n,total)=>Math.max(1,Math.min(total-n-1,x));
   const options=pos.map(([a,b])=>[clamp(a,tw,w),clamp(b,th,h)]);
   const [l,t]=options.find(([x,y])=>boxes.every(([a,b,W,H])=>x+tw+2<a||a+W+2<x||y+th+2<b||b+H+2<y))||options[0];
   boxes.push([l,t,tw,th]);
   ctx.strokeStyle=color;ctx.beginPath();ctx.moveTo(u,v);ctx.lineTo(l+tw/2,t+th/2);ctx.stroke();
   ctx.fillStyle="#fff";ctx.fillRect(l,t,tw,th);
   ctx.fillStyle="#17253a";ctx.fillText(text,l+3,t+font+1);
 }
}
function resetCrop(){
 roi=[0,0,original.width,original.height];
 ["crop-x","crop-y","crop-w","crop-h"].forEach((k,i)=>by(k).value=roi[i]);draw();
}
function clearDrawing(clearInput=true){
 ++fileEpoch;
 if(original){original.width=1;original.height=1;original=null;}
 witnessLine=null;roi=null;sha="";canvas.width=500;canvas.height=230;
 if(clearInput)by("file").value="";
 by("source").textContent="No drawing selected.";by("source").removeAttribute("title");
 for(const id of fields)for(const suffix of ["x","y"])by(id+suffix).value="";
 for(const id of ["crop-x","crop-y","crop-w","crop-h","Amm","Bmm"])by(id).value="";
 target.value="A1";by("invert").checked=false;
 note("No evidence evaluated.");
}
by("clear").addEventListener("click",()=>{clearDrawing();by("file").focus();});
by("file").addEventListener("cancel",()=>clearDrawing());
by("return").addEventListener("click",()=>clearDrawing());
window.addEventListener("pagehide",()=>clearDrawing());
window.addEventListener("pageshow",(ev)=>{if(ev.persisted)clearDrawing();});
by("file").addEventListener("change",async()=>{
 const selected=by("file").files[0];
 clearDrawing(false);
 const epoch=fileEpoch;
 if(!selected||selected.size>10*1024*1024||selected.type!=="image/png"){note("Choose one PNG up to 10 MiB.",true);return;}
 try {
  const raw=await selected.arrayBuffer();
  if(epoch!==fileEpoch)return;
  const sig=new Uint8Array(raw);
  if(sig.length<33||[137,80,78,71,13,10,26,10].some((n,i)=>n!==sig[i])||String.fromCharCode(...sig.slice(12,16))!=="IHDR")
   throw Error("The selected file is not a PNG.");
  const dv=new DataView(raw),w=dv.getUint32(16),h=dv.getUint32(20);
  if(w<30||h<30||w>3000||h>3000||w*h>6000000)throw Error("Unsupported drawing size.");
  const digest=await crypto.subtle.digest("SHA-256",raw);
  if(epoch!==fileEpoch)return;
  const b=await createImageBitmap(selected);
  try {
   if(epoch!==fileEpoch)return;
   if(w!==b.width||h!==b.height)throw Error("The decoded drawing does not match its dimensions.");
   const pending=document.createElement("canvas");pending.width=w;pending.height=h;
   const evidence=pending.getContext("2d",{willReadFrequently:true});
   evidence.drawImage(b,0,0);
   // Transparent pixels can display as paper while their RGB samples look
   // like ink. Validate every original decoded pixel before any overlay.
   const samples=evidence.getImageData(0,0,w,h).data;
   for(let i=3;i<samples.length;i+=4)
    if(samples[i]!==255){
      pending.width=1;pending.height=1;
      throw Error("PNG transparency is not supported. Choose an opaque drawing; no evidence was retained.");
    }
   original=pending;
  }finally{b.close();}
  sha=[...new Uint8Array(digest)].map(v=>v.toString(16).padStart(2,"0")).join("");
  by("source").textContent=`${w} × ${h} original pixels · SHA-256 ${sha.slice(0,12)}…`;
  by("source").title=sha;
  target.value="A1";resetCrop();
 }catch(e){if(epoch===fileEpoch){clearDrawing();note(e.message,true);}}
});
function invalidated(){witnessLine=null;note("Inputs changed. Evaluate again.");draw();}
by("crop").onclick=()=>{
 if(!original)return;
 const c=["crop-x","crop-y","crop-w","crop-h"].map(val);
 if(c.some(x=>!Number.isInteger(x)||x<0)||c[2]<20||c[3]<20||c[0]+c[2]>original.width||c[1]+c[3]>original.height){note("Crop must stay inside original pixels.",true);return;}
 roi=c;invalidated();
};
by("reset").onclick=()=>{if(original){resetCrop();invalidated();}};
by("invert").onchange=invalidated;
for(const id of fields)for(const axis of ["x","y"])by(id+axis).oninput=invalidated;
by("Amm").oninput=by("Bmm").oninput=invalidated;
canvas.addEventListener("click",event=>{
 if(!roi)return;
 const r=canvas.getBoundingClientRect(),i=fields.indexOf(target.value);
 const x=roi[0]+Math.min(roi[2]-1,Math.max(0,Math.round((event.clientX-r.left)/r.width*roi[2])));
 const y=roi[1]+Math.min(roi[3]-1,Math.max(0,Math.round((event.clientY-r.top)/r.height*roi[3])));
 by(fields[i]+"x").value=x;by(fields[i]+"y").value=y;
 if(i<fields.length-1)target.value=fields[i+1];
 invalidated();
});
function edgeCandidate(a,b){
 const [rx,ry,rw,rh]=roi;
 const raw=original.getContext("2d",{willReadFrequently:true}).getImageData(rx,ry,rw,rh).data;
 const value=(x,y)=>{
   const i=4*((y-ry)*rw+x-rx);
   const p=(raw[i]+raw[i+1]+raw[i+2])/3;
   return (by("invert").checked?255-p:p)<=140;
 };
 if(b[0]-a[0]<40||Math.abs(b[1]-a[1])>(b[0]-a[0])*.12||
    !inRoi([a[0],a[1]-5])||!inRoi([a[0],a[1]+5])||
    !inRoi([b[0],b[1]-5])||!inRoi([b[0],b[1]+5]))
   return {text:"Optional edge refused: choose a clear near-horizontal band left to right, away from the crop edge."};
 const c=[];
 for(let u=-5;u<=5;u++)for(let v=-5;v<=5;v++){
   const bins=Array(10).fill(0);
   for(let k=0;k<100;k++)
     if(value(Math.round(a[0]+(b[0]-a[0])*k/100),Math.round(a[1]+u+(b[1]+v-a[1]-u)*k/100)))bins[Math.floor(k/10)]++;
   c.push({u,v,bins,s:bins.reduce((p,q)=>p+q,0)/100});
 }
 c.sort((f,g)=>g.s-f.s);
 const best=c[0];
 // A rival through the same midpoint can still have a competing slope.
 // Compare both endpoints instead of summing away opposite deviations.
 const alt=c.find(p=>Math.max(Math.abs(p.u-best.u),Math.abs(p.v-best.v))>=3)?.s??0;
 const score=`(${Math.round(best.s*100)}% supporting samples vs ${Math.round(alt*100)}% for strongest distinct competitor).`;
 if(best.s<.72||best.bins.filter(n=>n>=5).length<8||best.s-alt<.08)return {text:"Optional edge refused: insufficient or competing line evidence "+score};
 return {text:"Optional edge proposed for review "+score,points:[[a[0],a[1]+best.u],[b[0],b[1]+best.v]]};
}
by("evaluate").onclick=()=>{
 witnessLine=null;draw();
 const [a,b,c,d]=fields.slice(0,4).map(point),m=val("Amm"),n=val("Bmm");
 if(![a,b,c,d].every(inRoi)||!(m>0&&n>0)||scale(a,b)<40||scale(c,d)<40){
  note("Refused: confirm two printed spans of at least 40 pixels and enter both distances in mm.",true);return;}
 const la=scale(a,b),lb=scale(c,d);
 const parallel=Math.abs(((b[0]-a[0])*(d[0]-c[0])+(b[1]-a[1])*(d[1]-c[1]))/(la*lb));
 if(parallel>Math.sin(Math.PI/36)){note("Refused: select witness spans from two perpendicular directions (within 5°).",true);return;}
 const sx=m/la,sy=n/lb,delta=lb*sx-n,ratio=Math.abs(delta/n);
 const msg=`A: ${sx.toFixed(3)} mm/px. B: ${sy.toFixed(3)} mm/px. Checking B against A: ${delta>=0?"+":""}${delta.toFixed(1)} mm (${(100*ratio).toFixed(2)}%).`;
 const e1=point("E1"),e2=point("E2");
 let edge="";
 if(e1||e2){
  if(inRoi(e1)&&inRoi(e2)){
   const result=edgeCandidate(e1,e2);edge=" "+result.text;witnessLine=result.points;
  }else edge=" Optional edge refused: choose both points within the crop.";
 }
 note((ratio>.01?"Scale disagreement: exceeds the 1% evidence limit. No measured model. ":"Scale evidence agrees within 1%. Review only; no model created or calibrated PNG approval granted. ")+msg+edge,ratio>.01);
 draw();
};
