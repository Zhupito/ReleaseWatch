const el = id => document.getElementById(id);
const pct = v => v === null ? "—" : (100*v).toFixed(1)+"%";
let snapshot, revision = 0;
function node(type, text) {
  const n = document.createElement(type);
  n.textContent = text;
  return n;
}
async function api(path, options) {
  const response = await fetch(path, options);
  const body = await response.json();
  if (!response.ok) throw Error(typeof body.detail === "string" ? body.detail : "Invalid request.");
  return body;
}
function fail(error) { el("error").textContent=error.message; }
async function load() {
  const ticket = ++revision;
  const at = el("seq").value;
  el("action").querySelector("button").disabled = true;
  try {
    const data = await api("/monitor"+(at?"?as_of="+encodeURIComponent(at):""));
    const history = await api("/releases?as_of="+data.as_of);
    if(ticket !== revision) return;
    snapshot=data;
    el("error").textContent="";
    el("summary").textContent="Event "+data.as_of+" · release "+data.epoch+" · serving "+data.active+" · recommendation: "+data.recommendation;
    el("routes").replaceChildren();
    for(const [name,m] of Object.entries(data.operational)) {
      el("routes").append(node("p",name+" · "+m.reviews+" reviews / "+m.predictions+" predictions · p95 "+
        (m.p95_inference_ms===null?"—":m.p95_inference_ms.toFixed(3)+" ms")));
    }
    el("routes").append(node("p",data.shadow_pending+" shadow jobs pending · "+data.shadow_failed+" failed"));
    el("drift").replaceChildren(node("p",data.reference_requests+" pilot reference requests"),
      node("p","Connector share: "+pct(data.requests ? data.mix.connectors : null)),
      node("p",data.mix_drift_bits===null?"Waiting for reference or traffic.":"Jensen–Shannon divergence: "+data.mix_drift_bits.toFixed(3)+" bits · "+(data.drift_alert?"mix alert":"within limit")));
    el("slices").replaceChildren();
    for(const [name,m] of Object.entries(data.surfaces)) {
      const tr=node("tr","");
      const bounds=m.extra_wrong_bounds;
      for(const value of [name,m.paired_labels+" / "+m.requests,m.paired_labels?m.wrong.stable+" / "+m.wrong.candidate:"—",
        pct(m.extra_wrong_rate),bounds?bounds.map(pct).join(" to "):"—"]) tr.append(node("td",value));
      el("slices").append(tr);
    }
    el("example").textContent="";
    el("inspect").replaceChildren();
    for (const key of data.candidate_only_wrong_ids) {
      const button=node("button",key);
      button.onclick=async()=>{try{
        const record=await api("/requests?key="+encodeURIComponent(key)+"&as_of="+data.as_of);
        if(ticket===revision) el("example").textContent=JSON.stringify(record,null,2);
      }catch(e){fail(e);}};
      el("inspect").append(button);
    }
    el("history").replaceChildren();
    for(const change of history) {
      const p=node("p","Event "+change.seq+" · "+change.action+" · "+change.reason+" ");
      if(change.evidence) {
        const button=node("button","Evidence at "+change.evidence.as_of);
        button.onclick=()=>{el("seq").value=change.evidence.as_of;load();};
        p.append(button);
      }
      el("history").append(p);
    }
    el("choice").value=data.active==="candidate"?"rollback":"promote";
    el("action").querySelector("button").disabled=Boolean(at);
  } catch(e) {if(ticket===revision) fail(e);}
}
el("time").onsubmit=e=>{e.preventDefault();load();};
el("latest").onclick=()=>{el("seq").value="";load();};
el("action").onsubmit=async e=>{
  e.preventDefault();
  if(el("seq").value || !snapshot) return;
  try {
    await api("/releases",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({
      action:el("choice").value,reason:el("reason").value,expected_epoch:snapshot.epoch,expected_seq:snapshot.as_of})});
    el("reason").value="";await load();
  } catch(error){fail(error);}
};
load();
