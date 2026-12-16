"use strict";

(() => {
  const root = document.getElementById("work-list");
  const signal = document.getElementById("work-feed-status");
  const button = document.getElementById("work-refresh");
  const labels = {coding:"Coding",testing:"Testing",blocked:"Blocked",shipped:"Shipped in scope",queued:"Queued"};
  const colors = {coding:"partial",testing:"partial",blocked:"partial",shipped:"match",queued:""};
  const format = new Intl.DateTimeFormat("en-IN", {
    timeZone:"Asia/Kolkata", day:"numeric",month:"short",year:"numeric",
    hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:false
  });
  const validTime = s => typeof s === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(s) && Number.isFinite(Date.parse(s));
  const validText = s => typeof s === "string" && s.length > 0 && s.length <= 500;
  const fields = ["title","task","scope","evidence","next"];
  const interval = 60000;
  const stale = 90 * interval;
  let cached = null, refreshRunning = false;

  function node(type,text,cls) {
    const n = document.createElement(type);
    if(text) n.textContent = text;
    if(cls) n.className = cls;
    return n;
  }
  function time(at) {
    const n = node("time",format.format(new Date(at)) + " IST");
    n.dateTime = at;
    return n;
  }
  function render(data) {
    const rows = data.lanes.map(item => {
      const card = node("article",null,"card work-card");
      const title = node("div",null,"lane-top");
      title.append(node("h3",item.title),node("span",labels[item.status],"tag " + colors[item.status]));
      card.append(title);
      const updated = node("p","Last reported ");
      updated.append(time(item.updatedAt));
      if(["coding","testing","blocked"].includes(item.status) && Date.now()-Date.parse(item.updatedAt) > stale) {
        updated.append(node("span"," · Stale: needs a new checkpoint","work-stale"));
      }
      card.append(updated);
      for(const [key,label] of [["task","Task"],["scope","Scope"],["evidence","Evidence"],["next","Next"]]) {
        const line = node("p");
        line.append(node("span",label + ": ","label"),document.createTextNode(item[key]));
        card.append(line);
      }
      return card;
    });
    root.replaceChildren(...rows);
  }
  async function refresh(userInitiated=false) {
    if(refreshRunning) return;
    refreshRunning=true; button.disabled=true;
    if(userInitiated) signal.textContent="Checking for the latest published work status…";
    const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),8000);
    try {
      const response=await fetch("./work-status.json",{cache:"no-store",signal:controller.signal});
      if(!response.ok) throw Error("Work status unavailable");
      const data=await response.json();
      if(!data || !validTime(data.updatedAt) || !Array.isArray(data.lanes) ||
          !data.lanes.length || data.lanes.length>12 || data.lanes.some(item=>
            !item || !Object.hasOwn(labels,item.status) || !validTime(item.updatedAt) ||
            Date.parse(item.updatedAt)>Date.parse(data.updatedAt) || fields.some(key=>!validText(item[key])))) {
        throw Error("Invalid work status");
      }
      const changed = !cached || JSON.stringify(data)!==JSON.stringify(cached);
      cached=data;
      render(cached);
      const message = userInitiated && !changed ? "No newer published checkpoint. Last published " : "Feed updated ";
      const late = Date.now()-Date.parse(data.updatedAt) > stale ? " · Stale: more than 90 minutes old." : ".";
      if(changed || userInitiated || signal.dataset.late!==late || signal.dataset.failed==="true"){
        signal.replaceChildren(document.createTextNode(message),time(data.updatedAt),document.createTextNode(late));
      }
      signal.dataset.late=late;
      signal.dataset.failed="false";
    } catch {
      if(cached) render(cached);
      signal.replaceChildren(document.createTextNode(cached ? "Refresh failed; showing the checkpoint published " : "The published work feed is unavailable. Try Refresh work status."));
      if(cached) signal.append(time(cached.updatedAt),document.createTextNode("."));
      signal.dataset.failed="true";
    } finally {
      clearTimeout(timeout);refreshRunning=false;button.disabled=false;
    }
  }
  button.addEventListener("click",()=>refresh(true));
  refresh();
  setInterval(()=>{if(!document.hidden) refresh();},interval);
})();
