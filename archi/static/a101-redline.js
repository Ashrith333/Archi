"use strict";
(() => {
  const f=suffix=>document.getElementById("a101-redline"+(suffix?"-"+suffix:""));
  const panel=f(""), download=f("download"), upload=f("file"), review=f("review"), status=f("status");
  const noteList=f("notes"), paper=f("paper"), preview=f("image"), pins=f("pins"), source=f("source");
  const format=new Intl.NumberFormat(undefined,{maximumFractionDigits:3});
  const hex=(value,n)=>typeof value==="string"&&value.length===n&&/^[a-f0-9]+$/.test(value);
  let view=null,binding=null,stamp=0,job=0,loading=false,pending=false;
  function clearNotes(){noteList.replaceChildren();pins.replaceChildren();paper.hidden=true;preview.removeAttribute("src");}
  function update(){
    source.hidden=!binding;
    review.disabled=pending||!binding||!upload.files?.[0];
    upload.disabled=!binding||pending;
    download.hidden=!binding;
    if(!binding)download.removeAttribute("href");
  }
  function renders(t,s){return view===t&&stamp===s&&panel.open&&!panel.hidden&&!panel.closest("#sheets-panel").hidden;}
  async function packet(url,options){
    const response=await fetch(url,{cache:"no-store",...options});
    const data=await response.json();
    if(!response.ok)throw Error(typeof data?.error==="string"?data.error:"Could not verify this redline review.");
    return data;
  }
  function exact(r,t){
    if(!r||r.project_id!==t.id||r.revision!==t.revision||r.sheet!=="A101"||
      !hex(r.pin,64)||!hex(r.source_id,32)||!Array.isArray(r.paper_mm)||r.paper_mm.length!==2||
      r.paper_mm[0]!==420||r.paper_mm[1]!==297)return false;
    const base="/api/projects/"+t.id, selection="revision="+t.revision, pinned=selection+"&pin="+r.pin;
    return r.drawing_url===base+"/drawings/orthogonal/A101.pdf?"+selection&&
      r.download_url===base+"/redline-ready.pdf?"+pinned&&r.review_url===base+"/a101-redline?"+pinned;
  }
  async function load(){
    if(!view||panel.hidden||!panel.open||binding||loading)return;
    const t=view,s=++stamp;
    loading=true;status.textContent="Checking the saved A101 source…";
    try {
      const data=await packet("/api/projects/"+t.id+"/a101-redline?revision="+t.revision);
      if(!renders(t,s))return;
      if(!exact(data,t))throw Error("The Redline-ready source does not match this saved revision.");
      binding=data;
      source.textContent="Saved A101 · R"+t.revision;
      download.href=data.download_url;status.textContent="";update();
    } catch(error){if(renders(t,s))status.textContent=error.message;}
    finally {if(stamp===s)loading=false;}
  }
  panel.addEventListener("toggle",()=>{
    if(panel.open){load();return;}
    stamp++;job++;loading=false;pending=false;status.textContent="";
    upload.value="";clearNotes();update();
  });
  upload.addEventListener("change",()=>{job++;pending=false;status.textContent="";clearNotes();update();});
  function show(data,t){
    if(!exact(data,t)||data.pin!==binding.pin||data.source_id!==binding.source_id||
       !hex(data.source_annotation_sha256,64)||!Array.isArray(data.notes)||data.notes.length<1||data.notes.length>8)
      throw Error("The redline result does not match the pinned source.");
    const real=data.notes.every(note=>typeof note?.text==="string"&&note.text.length>=1&&Array.from(note.text).length<=480&&
      Number.isFinite(note.x_mm)&&note.x_mm>0&&note.x_mm<420&&Number.isFinite(note.y_mm)&&note.y_mm>0&&note.y_mm<297);
    if(!real)throw Error("The verified paper-note locations could not be read.");
    clearNotes();
    for(const [i,note] of data.notes.entries()){
      const row=document.createElement("li"), text=document.createElement("p"), location=document.createElement("small");
      text.textContent=note.text;
      location.textContent= format.format(note.x_mm)+" mm from left · "+format.format(note.y_mm)+" mm from top";
      row.append(text,location);noteList.append(row);
      const pin=document.createElement("span");
      pin.style.left=(note.x_mm/420*100)+"%";pin.style.top=(note.y_mm/297*100)+"%";
      pin.textContent=String(i+1);pins.append(pin);
    }
    const link=f("drawing");
    link.href=data.drawing_url;
    preview.src="/api/projects/"+t.id+"/drawings/orthogonal/A101?revision="+t.revision;
    paper.hidden=false;
  }
  review.addEventListener("click",async ()=>{
    const file=upload.files?.[0];
    if(!file||!binding||pending)return;
    if(file.size<1||file.size>2*1024*1024){status.textContent="Choose a PDF no larger than 2 MiB.";return;}
    const t=view,s=stamp,j=++job;
    const owns=()=>renders(t,s)&&j===job;
    clearNotes();status.textContent="Verifying the source drawing and reading plain notes…";
    pending=true;update();
    try{
      const data=await packet(binding.review_url,{method:"POST",headers:{"Content-Type":"application/pdf"},body:file});
      if(owns()){show(data,t);status.textContent="Source verified. Nothing was saved or changed.";}
    }catch(error){if(owns())status.textContent=error.message;}
    finally{if(owns()){pending=false;update();}}
  });
  globalThis.archiA101Redline={choose(t){
    if(view!==t){
      view=t;stamp++;job++;loading=false;pending=false;binding=null;
      status.textContent="";upload.value="";clearNotes();
    }
    panel.hidden=!t||!hex(t.id,32)||!Number.isSafeInteger(t.revision);
    if(panel.hidden)panel.open=false;
    update();
    if(!panel.hidden&&panel.open)load();
  }};
})();
