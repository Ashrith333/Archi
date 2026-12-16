"use strict";

const d = window.archiProgress;
const repo = "https://github.com/Ashrith333/Archi";
const statuses = {match:"Scoped match",partial:"Partial",missing:"Missing"};
const byId = id => document.getElementById(id);
function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function link(label, url) {
  const node = element("a",label);
  node.href = url;
  return node;
}
const tag = (label,status) => element("span",label,"tag " + (status || ""));
const component = (label,value) => {
  const p = element("p");
  p.append(element("span",label,"label"),document.createTextNode(value));
  return p;
};
const date = new Intl.DateTimeFormat("en-IN", {
  timeZone:"Asia/Kolkata", day:"numeric", month:"short", year:"numeric",
  hour:"2-digit", minute:"2-digit", hour12:false
});
const counts = {match:0,partial:0,missing:0};
for (const row of d.groups) counts[row[1]]++;
const score = 100 * (counts.match + 0.5 * counts.partial) / d.groups.length;
if (Number.isFinite(score)) byId("score").textContent = Number(score.toFixed(2)) + "%";
byId("counts").textContent = counts.match + " scoped matches · " + counts.partial + " partial · " + counts.missing + " missing";
for (const [status,n] of Object.entries(counts)) for(let i=0;i<n;i++) byId("segments").append(element("span",null,status));
byId("freshness").append(document.createTextNode("Rubric audited " + d.auditDate + " · "),link("Audit baseline",repo + "/commit/" + d.auditedCommit),document.createTextNode(" · "),link("Published checkpoint " + d.main.slice(0,7),repo + "/commit/" + d.main));

for (const lane of d.lanes) {
  const row = element("article",null,"card"), head = element("div",null,"lane-top");
  head.append(element("span",lane.priority,"eyebrow"),tag(lane.stage));
  row.append(head,element("h3",lane.title),component("Now: ",lane.now),component("Pass when: ",lane.gate));
  byId("lanes").append(row);
}

const filters = [["all","All"],...Object.entries(statuses)];
function render(selected) {
  const filtered = d.groups.filter(row=>selected==="all" || row[1]===selected);
  byId("groups").replaceChildren();
  byId("results").textContent = "Showing " + filtered.length + " of " + d.groups.length + " feature groups.";
  for (const [title,status,detail,evidence] of filtered) {
    const row = element("article",null,"row"), head = element("div");
    head.append(element("h3",title),tag(statuses[status],status));
    row.append(head,element("p",detail));
    if(evidence) row.append(link("Source evidence ↗",repo + "/blob/" + d.main + "/" + evidence));
    byId("groups").append(row);
  }
}
for (const [status,name] of filters) {
  const button = element("button",name + " (" + (counts[status] ?? d.groups.length) + ")");
  button.type="button";button.setAttribute("aria-pressed",String(status==="all"));
  button.addEventListener("click",()=>{
    for(const sibling of byId("filter").children) sibling.setAttribute("aria-pressed",String(sibling===button));
    render(status);
  });
  byId("filter").append(button);
}
render("all");

const order = rows => [...rows].sort((a,b)=>Date.parse(b.at)-Date.parse(a.at));
function timeNode(at) {
  const node = element("time",date.format(new Date(at)) + " IST");
  node.dateTime=at;
  return node;
}
const checks = order(d.checkIns);
const shipped = order(d.releases);
if(checks[0]) byId("checked").replaceChildren(timeNode(checks[0].at));
if(shipped[0]) byId("shipped").replaceChildren(timeNode(shipped[0].at));
for (const check of checks) {
  const row = element("li",null,"event"), body = element("div");
  body.append(element("h3",check.title),element("p",check.detail));
  row.append(timeNode(check.at),body);
  byId("check-list").append(row);
}

for(const r of shipped) {
  const row = element("li",null,"event"), when = timeNode(r.at), head = element("h3");
  head.append(link(r.title,repo + "/commit/" + r.sha));
  const body = element("div");
  body.append(head,element("p",r.detail));
  row.append(when,body);
  byId("updates-list").append(row);
}
