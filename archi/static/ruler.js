"use strict";
// A document-scoped, disposable ruler. No project, model or storage APIs.
const units=["mm","cm","m","ft","in"];
const digest=/^[0-9a-f]{64}$/;
const validDecimal=s=>typeof s==="string"&&s.length<=16&&/^[0-9]{1,9}(?:\.[0-9]{1,6})?$/.test(s)&&Number(s)>0;
function metadata(headers){
  const read=key=>headers.get("X-Archi-Scan-"+key);
  const integer=key=>{
    const n=read(key);
    if(!/^(0|[1-9][0-9]{0,3})$/.test(n))throw Error("Invalid preview size.");
    return Number(n);
  };
  const source=read("Source"),width=integer("Width"),height=integer("Height"),rotation=integer("Rotation");
  const swapped=rotation===90||rotation===270;
  if(!digest.test(source)||![0,90,180,270].includes(rotation)||width<1||height<1||
     Math.max(width,height)>8192||width*height>4000000||
     integer("Display-Width")!==(swapped?height:width)||integer("Display-Height")!==(swapped?width:height))
    throw Error("Cannot verify the scan grid. Choose another PDF.");
  return {source,width,height,rotation};
}
function gridPoint(rect,width,height,x,y){
  const i=Math.floor((x-rect.left)*width/rect.width),j=Math.floor((y-rect.top)*height/rect.height);
  return i>=0&&i<width&&j>=0&&j<height?[i,j]:null;
}
function tapAllowed(start,event,rect){
  return !!start&&event.isPrimary&&event.pointerId===start.id&&
    Math.hypot(event.clientX-start.x,event.clientY-start.y)<=6&&
    ["left","top","width","height"].every(k=>rect[k]===start.rect[k]);
}
function verified(data){
  return data?.scope==="scan-reference-only"&&data.committed===false&&digest.test(data.review_digest);
}
function validReview(data){
  const positive=n=>typeof n==="string"&&/^[0-9]+(?:\.[0-9]+)?(?:e[+-]?[0-9]+)?$/i.test(n)&&Number.isFinite(Number(n))&&Number(n)>0;
  return verified(data)&&data.requires_confirmation===true&&data.maximum_difference_percent===1&&
    [data.primary_mm_per_pixel,data.check_mm_per_pixel,data.first_reference_mm,data.check_reference_mm].every(positive)&&
    typeof data.difference_percent==="string"&&/^[0-9]+(?:\.[0-9]+)?$/.test(data.difference_percent)&&Number(data.difference_percent)<=1;
}
function validMeasurement(data,id){
  return verified(data)&&data.review_digest===id&&data.approximate===true&&
    typeof data.approximate_length_mm==="string"&&/^(?:<1|[1-9][0-9]*)$/.test(data.approximate_length_mm);
}
class Session {
  constructor(){this.epoch=0;this.reset();}
  cancel(){
    ++this.epoch;
    this.controller?.abort();
    this.controller=null;
    this.reading=null;
  }
  reset(){
    this.cancel();
    this.info=null;
    this.refs=[];
    this.dropScale();
  }
  dropScale(){
    this.cancel();
    this.review=null;
    this.accepted=false;
    this.segment=null;
  }
  async invoke(job,success,failure,done){
    this.cancel();
    const controller=this.controller=new AbortController(),stamp=this.epoch;
    const timer=setTimeout(()=>controller.abort(),30000);
    try{
      const value=await job(controller.signal);
      if(stamp===this.epoch){
        if(controller.signal.aborted)throw Error("Timed out.");
        success(value);
      }
    }catch(err){
      if(stamp===this.epoch)failure(controller.signal.aborted?"Local check timed out. Try again.":err.message);
    }finally{
      clearTimeout(timer);
      if(stamp===this.epoch){this.controller=null;done();}
    }
  }
}
if(typeof module!=="undefined")module.exports={metadata,gridPoint,tapAllowed,validReview,validMeasurement,validDecimal,Session};
if(typeof document!=="undefined")startRuler();

function startRuler(){
  const $=key=>document.getElementById("ruler-"+key);
  const canvas=$("surface"),port=$("viewport"),paper=$("paper"),overlay=$("overlay");
  let rasterContext=null;
  try{rasterContext=canvas.getContext?.("2d")||null;}catch{}

  const state=new Session(), letters=["A1","A2","B1","B2"];
  let zoom=1,tap=null;
  function feedback(message="",error=false){
    const box=$("feedback");
    box.hidden=!message;box.textContent=message;box.dataset.error=String(error);
  }
  function text(parent,name,content){
    const node=document.createElement(name);
    node.textContent=content;parent.append(node);return node;
  }
  function clearCoordinates(){
    $("x").value=$("y").value="";
    tap=null;
  }
  function notice(message){feedback(message,true);}
  function length(points){
    return Math.hypot(points[1][0]-points[0][0],points[1][1]-points[0][1]);
  }
  function spanLabel(pair){
    const parts=pair.filter(Boolean).map(p=>"("+p.join(", ")+")");
    return parts.length?parts.join(" → ")+(parts.length===2?" · "+length(pair).toFixed(1)+" px":""):"Not marked";
  }
  function makeRow(key,index){
    const name=key.toUpperCase(),row=document.createElement("div");
    $("refs").append(row);row.className=index?"ref check":"ref";
    const heading=document.createElement("div");
    row.append(heading);heading.className="between";
    text(heading,"strong","Reference "+name);
    const edit=text(heading,"button","Redraw "+name);
    edit.id="ruler-"+key+"-edit";
    edit.addEventListener("click",()=>{
      state.dropScale();
      state.refs[index*2]=state.refs[index*2+1]=null;
      clearCoordinates();feedback();render();$("x").focus();
    });
    text(row,"p","").id="ruler-"+key+"-span";
    const fields=document.createElement("div");
    row.append(fields);fields.className="row";
    const len=document.createElement("input");
    len.id="ruler-"+key+"-length";len.inputMode="decimal";len.maxLength=16;len.autocomplete="off";
    text(fields,"label","Known length "+name).append(len);
    const select=document.createElement("select");
    select.id="ruler-"+key+"-unit";select.autocomplete="off";
    select.add(new Option("Unit",""));
    for(const u of units)select.add(new Option(u,u));
    text(fields,"label","Unit "+name).append(select);
    for(const field of [len,select])field.addEventListener("input",()=>{
      state.dropScale();feedback();render();
    });
  }
  makeRow("a",0);makeRow("b",1);
  function next(){
    if(!state.info)return null;
    if(state.accepted)return state.segment&&state.segment.length<2?"M"+(state.segment.length+1):null;
    return letters.find((_,i)=>!state.refs[i])||null;
  }
  function getSheet(){
    const ref=(key,i)=>({a:state.refs[i],b:state.refs[i+1],value:$(key+"-length").value,unit:$(key+"-unit").value});
    return {...state.info,first:ref("a",0),check:ref("b",2)};
  }
  function currentReview(){
    return !!state.review&&state.review.sheet===JSON.stringify(getSheet());
  }
  function paint(){
    overlay.replaceChildren();
    if(!state.info)return;
    const unit=canvas.width/Math.max(1,canvas.getBoundingClientRect().width);
    function svg(tag,attrs){
      const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
      for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));
      overlay.append(el);return el;
    }
    overlay.setAttribute("viewBox","0 0 "+canvas.width+" "+canvas.height);
    const groups=[["A",state.refs.slice(0,2),"#125abc"],["B",state.refs.slice(2,4),"#a04c0a"],["M",state.segment||[],"#087658"]];
    for(const [name,pair,color] of groups){
      const [a,b]=pair;
      if(a&&b)svg("line",{x1:a[0]+.5,y1:a[1]+.5,x2:b[0]+.5,y2:b[1]+.5,stroke:color,
        "stroke-width":2*unit,"stroke-dasharray":name==="B"?6*unit+" "+4*unit:"none"});
      pair.forEach((point,i)=>{
        if(!point)return;
        const x=point[0]+.5,y=point[1]+.5;
        svg("circle",{cx:x,cy:y,r:5*unit,fill:color,stroke:"white","stroke-width":2*unit});
        svg("text",{x:x+(x>canvas.width-30*unit?-25:7)*unit,y:y+(y>18*unit?-7:17)*unit,
          "font-size":13*unit,"font-weight":700,fill:color,"paint-order":"stroke",
          stroke:"white","stroke-width":3*unit}).textContent=name+(i+1);
      });
    }
  }
  function fit(){
    tap=null;
    if(!state.info)return;
    const scale=Math.min(port.clientWidth/canvas.width,port.clientHeight/canvas.height)*zoom;
    paper.style.width=canvas.width*scale+"px";
    paper.style.height=canvas.height*scale+"px";
    paint();
  }
  function render(){
    const loaded=!!state.info,point=next(),ready=currentReview(),pending=!!state.controller;
    $("empty").hidden=loaded;paper.hidden=!loaded;
    for(const key of ["scale","reading","zoom"])$(key).hidden=!loaded;
    $("grid").textContent=loaded?canvas.width+" × "+canvas.height+" px · Reference only":"Temporary preview · No model or project created";
    $("active-point").textContent=point||"";
    $("picking").hidden=!loaded;
    $("prompt").textContent=point?"Mark "+point:state.accepted?"Scale confirmed":"References marked";
    $("hint").textContent=point?.startsWith("M")?"Choose both ends of the distance to measure.":
      point?.startsWith("A")?"Tap both ends of a long printed dimension. Enter its known length below.":
      point?"Use a second dimension at right angles, separate from A.":
      state.accepted?"For reference only. Check dimensions before relying on them.":"Check the lengths and units below.";
    for(const k of ["x","y","place"])$(k).disabled=!point;
    $("undo").disabled=state.accepted?!state.segment?.length:!state.refs.some(Boolean);
    $("zoom-in").disabled=zoom>=8;$("zoom-out").disabled=zoom<=1;
    $("fields").disabled=state.accepted;
    for(const [i,k] of ["a","b"].entries()){
      const pair=state.refs.slice(2*i,2*i+2);
      $(k+"-span").textContent=spanLabel(pair);
      $(k+"-edit").disabled=!pair.some(Boolean);
    }
    $("check").disabled=pending||!!point||!loaded||ready;
    $("check").hidden=state.accepted;
    $("change-scale").hidden=!state.accepted;
    const review=$("review");
    review.replaceChildren();review.hidden=!ready;
    $("confirm").hidden=!ready||state.accepted;
    $("confirm").disabled=!ready||state.accepted||pending;
    $("confirm").textContent="Confirm scale";
    if(ready){
      const r=state.review.data;
      text(review,"strong",state.accepted?"Scale confirmed":"References agree");
      text(review,"p","A · "+r.first_reference_mm+" mm → "+r.primary_mm_per_pixel+" mm/px");
      text(review,"p","B · "+r.check_reference_mm+" mm → "+r.check_mm_per_pixel+" mm/px");
      text(review,"p","Difference "+r.difference_percent+"% · within 1%. Using A, not an average.");
      $("confirm").textContent="Confirm scale · "+r.primary_mm_per_pixel+" mm/px";
    }
    $("measure").disabled=!state.accepted||!ready||pending;
    $("measure").textContent=state.segment?"Measure again":"Measure";
    const result=$("result");
    result.replaceChildren();result.hidden=!state.reading;delete result.dataset.mm;
    if(state.reading){
      const mm=state.reading.approximate_length_mm;
      result.dataset.mm=mm;
      text(result,"strong",(mm==="<1"?"":"≈ ")+mm+" mm");
      text(result,"span",spanLabel(state.segment));
      text(result,"p","One pixel represents "+state.review.data.primary_mm_per_pixel+" mm."+
        (length(state.segment)<20?" Very short span; placement error may be significant.":""));
    }
    paint();
  }
  function clear(){
    state.reset();clearCoordinates();feedback();zoom=1;
    for(const field of ["file","a-length","b-length","a-unit","b-unit"])$(field).value="";
    canvas.width=canvas.height=1;
    paper.style.width=paper.style.height="";
    port.scrollTop=port.scrollLeft=0;
    render();
  }
  async function request(action,body,signal){
    const pdf=action==="preview";
    const response=await fetch("/api/ruler/"+action,{
      method:"POST",headers:{"Content-Type":pdf?"application/pdf":"application/json"},
      body:pdf?body:JSON.stringify(body),signal,cache:"no-store",redirect:"error"
    });
    if(!response.ok){
      const detail=await response.json().catch(()=>null);
      throw Error(typeof detail?.error==="string"?detail.error:"The local ruler could not complete this step.");
    }
    if(!pdf)return response.json();
    if(response.headers.get("Content-Type")?.split(";")[0]!=="image/png")throw Error("Invalid scan preview.");
    const info=metadata(response.headers);
    const bitmap=await createImageBitmap(await response.blob());
    if(signal.aborted){bitmap.close();throw Error("Scan cancelled.");}
    return {bitmap,info};
  }
  $("file").addEventListener("change",()=>{
    const file=$("file").files[0];
    clear();
    if(!file)return;
    if(!file.size||file.size>8388608)return notice("Choose one non-empty PDF up to 8 MiB.");
    if(typeof createImageBitmap!=="function"||!rasterContext)
      return notice("This browser cannot display the scan. No measurement is available.");
    feedback("Inspecting the scan locally…");
    state.invoke(signal=>request("preview",file,signal),({bitmap,info})=>{
      try{
        const turn=info.rotation===90||info.rotation===270;
        if(bitmap.width!==(turn?info.height:info.width)||bitmap.height!==(turn?info.width:info.height))
          throw Error("Preview does not match the scan grid.");
        canvas.width=bitmap.width;canvas.height=bitmap.height;
        rasterContext.drawImage(bitmap,0,0);
        state.info=info;
        feedback();
      }finally{bitmap.close();}
    },message=>{notice(message);canvas.width=canvas.height=1;},()=>{render();fit();});
  });
  $("check").addEventListener("click",()=>{
    if(!state.info||state.accepted||next()||state.controller)return;
    const sheet=getSheet(),key=JSON.stringify(sheet);
    for(const [i,r] of [sheet.first,sheet.check].entries()){
      const field=i?"b":"a";
      if(!validDecimal(r.value)||!units.includes(r.unit)){
        notice("Enter a positive decimal length and choose an explicit unit for "+field.toUpperCase()+".");
        $(field+(!validDecimal(r.value)?"-length":"-unit")).focus();return;
      }
    }
    state.dropScale();feedback("Checking the two scales…");
    state.invoke(signal=>request("check",sheet,signal),data=>{
      if(key!==JSON.stringify(getSheet())||!validReview(data))throw Error("Review no longer matches. Check both references again.");
      state.review={sheet:key,data};feedback();
    },notice,()=>{render();if(currentReview())$("confirm").focus();});
    render();
  });
  $("confirm").addEventListener("click",()=>{
    if(state.controller||state.accepted||!currentReview())return;
    state.accepted=true;clearCoordinates();render();$("measure").focus();
  });
  $("change-scale").addEventListener("click",()=>{
    state.dropScale();clearCoordinates();feedback();render();$("a-length").focus();
  });
  $("measure").addEventListener("click",()=>{
    if(!state.accepted||state.controller||!currentReview())return;
    state.cancel();state.segment=[];clearCoordinates();feedback();render();
    canvas.scrollIntoView({block:"center"});
  });
  function read(){
    if(!state.accepted||!currentReview()||state.segment?.length!==2)return;
    const id=state.review.data.review_digest,[a,b]=state.segment;
    const packet={sheet:getSheet(),review_digest:id,accepted:true,span:{a,b}};
    feedback("Measuring…");
    state.invoke(signal=>request("measure",packet,signal),data=>{
      if(!currentReview()||!state.accepted||!validMeasurement(data,id))throw Error("This reading no longer matches the confirmed scale.");
      state.reading=data;feedback();
    },message=>{state.segment.pop();notice(message);},()=>{
      render();if(state.reading)$("result").scrollIntoView({block:"nearest"});
    });
  }
  function place(p){
    if(!next())return;
    if(!p||!p.every(Number.isInteger)||p[0]<0||p[1]<0||p[0]>=canvas.width||p[1]>=canvas.height){
      notice("Choose pixel coordinates inside the scan.");return;
    }
    if(state.accepted){
      if(!currentReview()){state.dropScale();notice("Check the changed scale again.");render();return;}
      state.cancel();state.segment.push(p);
    }else{
      const i=letters.indexOf(next());
      state.dropScale();state.refs[i]=p;
    }
    clearCoordinates();feedback();
    if(state.segment?.length===2)read();
    render();
  }
  $("undo").addEventListener("click",()=>{
    if(state.accepted){state.cancel();state.segment?.pop();}
    else{
      state.dropScale();
      for(let i=3;i>=0;i--)if(state.refs[i]){state.refs[i]=null;break;}
    }
    clearCoordinates();feedback();render();
  });
  const coords=()=>[$("x"),$("y")];
  $("place").addEventListener("click",()=>{
    const key=next();
    place(coords().map(field=>/^[0-9]{1,4}$/.test(field.value)?Number(field.value):NaN));
    if(key==="A2"&&!$("a-length").value&&next()!==key)$("a-length").focus();
    else if(key==="B2"&&!$("b-length").value&&next()!==key)$("b-length").focus();
    else if(next())$("x").focus();
    else if(!state.accepted)$("check").focus();
  });
  for(const field of coords())field.addEventListener("keydown",event=>{
    if(event.key==="Enter"){event.preventDefault();$("place").click();return;}
    if(event.key==="Escape"){clearCoordinates();return;}
    if(!["ArrowRight","ArrowUp","ArrowLeft","ArrowDown"].includes(event.key))return;
    event.preventDefault();
    const amount=event.shiftKey?10:1;
    const value=Number(field.value)+(["ArrowRight","ArrowUp"].includes(event.key)?amount:-amount);
    if(Number.isInteger(value)&&value>=0&&value<(field===$("x")?canvas.width:canvas.height))field.value=String(value);
  });
  function release(){tap=null;}
  document.addEventListener("pointerdown",event=>{if(!event.isPrimary||tap)release();},true);
  canvas.addEventListener("pointerdown",event=>{
    if(!next()||!event.isPrimary||event.button!==0)return;
    tap={id:event.pointerId,x:event.clientX,y:event.clientY,rect:canvas.getBoundingClientRect(),key:next()};
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove",event=>{
    if(tap&&!tapAllowed(tap,event,canvas.getBoundingClientRect()))release();
  });
  canvas.addEventListener("pointerup",event=>{
    const prior=tap,rect=canvas.getBoundingClientRect();release();
    if(tapAllowed(prior,event,rect)&&prior.key===next()&&document.elementFromPoint(event.clientX,event.clientY)===canvas)
      place(gridPoint(rect,canvas.width,canvas.height,event.clientX,event.clientY));
  });
  for(const event of ["pointercancel","lostpointercapture"])canvas.addEventListener(event,release);
  document.addEventListener("scroll",release,true);
  window.addEventListener("blur",release);
  window.addEventListener("resize",fit);
  function magnify(factor){
    const x=(port.scrollLeft+port.clientWidth/2-paper.offsetLeft)/paper.offsetWidth;
    const y=(port.scrollTop+port.clientHeight/2-paper.offsetTop)/paper.offsetHeight;
    zoom=factor;fit();
    port.scrollLeft=x*paper.offsetWidth+paper.offsetLeft-port.clientWidth/2;
    port.scrollTop=y*paper.offsetHeight+paper.offsetTop-port.clientHeight/2;
  }
  $("zoom-in").addEventListener("click",()=>magnify(Math.min(8,zoom*2)));
  $("zoom-out").addEventListener("click",()=>magnify(Math.max(1,zoom/2)));
  $("fit").addEventListener("click",()=>magnify(1));
  $("clear").addEventListener("click",()=>{clear();$("file").focus();});
  window.addEventListener("pagehide",clear);
  window.addEventListener("pageshow",event=>{if(event.persisted)clear();});
  clear();
}
