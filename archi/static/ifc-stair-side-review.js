// This action is separate from both compatibility inspection and model creation.
(() => {
  "use strict";
  const get=id=>document.getElementById(id);
  const form=get("upload-form"), source=get("pdf-file"), section=get("source-section");
  const pane=get("inspect-ifc-stair"), review=get("inspect-ifc-stair-file");
  const button=get("inspect-ifc-stair-button"), status=get("inspect-ifc-stair-status");
  const rows=get("inspect-ifc-stair-rows");
  if(!form||!source||!section||!pane||!review||!button||!status||!rows)return;
  const input=el=>el.files?.[0];
  const visible=()=>!form.hidden&&!section.hidden&&/\.ifc$/i.test(input(source)?.name||"");
  const labels=new Map([
    ["observed_typed_record_with_reviewed_side","Direct HANDRAIL record for the declared side"],
    ["unresolved_unassigned_direct_railing_records","Unresolved: direct railing records were not assigned to a side"],
    ["missing_direct_side_evidence","No direct model record for the declared side"]
  ]);
  const validId=id=>typeof id==="string"&&/^[0-3][A-Za-z0-9_$]{21}$/.test(id);
  const digest=async blob=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",await blob.arrayBuffer())),
                                     n=>n.toString(16).padStart(2,"0")).join("");
  let pending=null;
  function sync(){
    pane.hidden=!visible();
    button.disabled=pane.hidden||!input(review)||pending!==null;
  }
  function clear(){
    pending?.abort();
    pending=null;
    rows.replaceChildren();
    status.textContent="";
    sync();
  }
  function render(report,sourceHash,reviewHash){
    const data=report?.review;
    if(report?.kind!=="ifc_stair_side_review"||report.committed!==false||
       report.sha256!==sourceHash||data?.review_sha256!==reviewHash||data.side_source!=="reviewer_declaration"||
       !Array.isArray(data.flight_reviews)||!data.flight_reviews.length||data.flight_reviews.length>64)
      throw Error("The report does not match these exact files.");
    const fragment=document.createDocumentFragment();
    for(const flight of data.flight_reviews){
      if(!validId(flight?.flight_guid)||!Array.isArray(flight.expected_side_evidence)||
         !flight.expected_side_evidence.length||flight.expected_side_evidence.length>2)
        throw Error("Unexpected stair evidence. Check the files again.");
      for(const evidence of flight.expected_side_evidence){
        const label=labels.get(evidence?.status);
        if(!label||!["left","right"].includes(evidence.side)||
           (evidence.status==="observed_typed_record_with_reviewed_side"? !validId(evidence.railing_guid):evidence.railing_guid!==null))
          throw Error("Unexpected stair evidence. Check the files again.");
        const row=document.createElement("li");
        row.textContent="Flight "+flight.flight_guid+" · Expected "+evidence.side+" (reviewer): "+label+
          (evidence.railing_guid?" · "+evidence.railing_guid:"");
        fragment.append(row);
      }
    }
    rows.replaceChildren(fragment);
    status.textContent="Exact IFC and review files checked. A missing record does not mean a missing handrail in the building. Installation, continuity and compliance were not assessed.";
  }
  button.addEventListener("click",async()=>{
    if(button.disabled||!visible())return;
    clear();
    const ifc=input(source), json=input(review);
    if(!ifc?.size||ifc.size>8*1024*1024||!json?.size||json.size>16*1024){
      status.textContent="Choose a nonempty IFC up to 8 MiB and review JSON up to 16 KiB.";
      return;
    }
    const own=pending=new AbortController();
    const current=()=>own===pending&&visible()&&input(source)===ifc&&input(review)===json;
    sync();
    status.textContent="Checking declared stair sides…";
    try{
      const [a,b]=await Promise.all([digest(ifc),digest(json)]);
      if(!current())return;
      const length=new Uint8Array(4);
      new DataView(length.buffer).setUint32(0,json.size);
      const response=await fetch("/api/ifc-stair-side-review",{method:"POST",
        headers:{"Content-Type":"application/vnd.archi.stair-review"},
        body:new Blob([length,json,ifc]),signal:own.signal});
      const result=await response.json();
      if(!current())return;
      if(!response.ok)throw Error(result.error||"Stair evidence check failed.");
      render(result,a,b);
    }catch(error){
      if(current())status.textContent=error.message;
    }finally{
      if(own===pending){pending=null;sync();}
    }
  });
  source.addEventListener("change",()=>{review.value="";clear();});
  review.addEventListener("change",clear);
  form.addEventListener("reset",()=>queueMicrotask(clear));
  form.addEventListener("submit",clear,true);
  const observe=new MutationObserver(clear);
  for(const el of [section,form])observe.observe(el,{attributes:true,attributeFilter:["hidden"]});
  sync();
})();
