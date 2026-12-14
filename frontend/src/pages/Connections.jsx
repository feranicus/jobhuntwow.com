import { useEffect, useState } from "react";
import { getJSON, postJSON } from "../api.js";

// What is connected is MEASURED on the server. Only LinkedIn takes input here; Telegram is read from
// the bot itself, the AI models from the routing table the site actually uses.
const LABEL = { connected: "connected", off: "not set", unknown: "unknown" };
function Pill({ s }) {
  const st = (s && s.state) || (s && s.connected ? "connected" : "off");
  return <span className={"pill " + (st === "connected" ? "on" : st === "unknown" ? "unk" : "off")}>{LABEL[st] || "unknown"}</span>;
}
const text = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));

export default function Connections() {
  const [c, setC] = useState({});
  const [li, setLi] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => { getJSON("/api/connections").then(setC).catch(() => setC({})); }, []);
  const saveLinkedIn = async () => {
    try {
      const r = await postJSON("/api/connections", { section: "linkedin", patch: { cookies: li } });
      if (r && r.detail) { setMsg(text(r.detail)); return; }
      setC(r || {}); setLi(""); setMsg("saved");
    }
    catch (e) { setMsg(text(e && e.message) || "could not save"); }
  };
  const models = Array.isArray(c?.electronic?.models) ? c.electronic.models : [];
  return (
    <>
      <h1 className="page-h">Connections</h1>
      <p className="page-sub">What Electronic is connected to, read live from each service. Secrets stay on the server.</p>
      <div className="cards" style={{gridTemplateColumns:"repeat(auto-fit,minmax(280px,1fr))"}}>
        <div className="card">
          <h3>🤖 Electronic's AI models <Pill s={c.electronic} /></h3>
          <p>{text(c?.electronic?.detail)}</p>
          {models.length ? <p style={{marginTop:8}}><small>{models.join(" · ")}</small></p> : null}
        </div>
        <div className="card">
          <h3>💬 Telegram <Pill s={c.telegram} /></h3>
          <p>{text(c?.telegram?.detail)}</p>
        </div>
        <div className="card">
          <h3>🔗 LinkedIn <Pill s={c.linkedin} /></h3>
          <p>Paste your exported LinkedIn cookies (JSON) so the scout runs in <i>your</i> session. Never echoed back.</p>
          <div className="label">cookies.json</div>
          <textarea rows={3} placeholder='[{"name":"li_at",...}]' value={li} onChange={e => setLi(e.target.value)} />
          <div style={{marginTop:10}} className="row">
            <button className="btn sm" onClick={saveLinkedIn} disabled={!li}>Connect LinkedIn</button>
            {msg && <small className="muted">{msg}</small>}
          </div>
        </div>
      </div>
    </>
  );
}
