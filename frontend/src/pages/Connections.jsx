import { useEffect, useState } from "react";
import { getJSON, postJSON, deleteJSON } from "../api.js";

// What is connected is MEASURED on the server. Only LinkedIn takes input here; Telegram is read from
// the bot itself, the AI models from the routing table the site actually uses.
const LABEL = { connected: "connected", off: "not set", unknown: "unknown" };
function Pill({ s }) {
  const st = (s && s.state) || (s && s.connected ? "connected" : "off");
  return <span className={"pill " + (st === "connected" ? "on" : st === "unknown" ? "unk" : "off")}>{LABEL[st] || "unknown"}</span>;
}
const text = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));

// THE VAULT (2026-12-17, his decision: ATS accounts only - Workday, SuccessFactors, Taleo, iCIMS ...; never LinkedIn
// or Indeed). The page sends a password to the server ONCE and never receives one back except on 'Show'. The import
// keeps ATS entries only; everything else in the export is dropped on the server and only counted.
function Vault() {
  const [v, setV] = useState(null);
  const [msg, setMsg] = useState("");
  const [f, setF] = useState({ url: "", username: "", password: "" });
  const [shown, setShown] = useState({});
  const load = () => getJSON("/api/vault").then(setV).catch(() => setV({ enabled: false, why: "could not load", entries: [] }));
  useEffect(() => { load(); }, []);
  const add = async () => {
    try {
      const r = await postJSON("/api/vault/entry", f);
      if (r && r.detail) { setMsg(text(r.detail)); return; }
      setF({ url: "", username: "", password: "" }); setMsg("saved - encrypted on the server"); load();
    } catch (e) { setMsg(text(e && e.message) || "could not save"); }
  };
  const upload = async (file) => {
    if (!file) return;
    const fd = new FormData(); fd.append("file", file);
    try {
      const r = await (await fetch("/api/vault/import", { method: "POST", credentials: "include", body: fd })).json();
      setMsg(r && r.detail ? text(r.detail)
        : `Imported from ${text(r.format)}: ${Number(r.stored) || 0} new and ${Number(r.updated) || 0} updated ATS account(s). ${Number(r.ignored) || 0} other entries (banks, mail, LinkedIn ...) were NOT stored.`);
      load();
    } catch (e) { setMsg(text(e && e.message) || "could not import"); }
  };
  const reveal = async (id) => {
    if (shown[id]) { setShown({ ...shown, [id]: "" }); return; }
    const r = await getJSON("/api/vault/entry/" + encodeURIComponent(id) + "/reveal").catch(() => ({}));
    setShown({ ...shown, [id]: text(r.password || r.detail || "") });
  };
  const remove = async (id) => {
    if (!window.confirm("Delete this account from your vault? Electronic will not be able to sign in there.")) return;
    await deleteJSON("/api/vault/entry/" + encodeURIComponent(id)).catch(() => {});
    load();
  };
  const es = v && Array.isArray(v.entries) ? v.entries : [];
  return (
    <div className="card" style={{ gridColumn: "1 / -1" }}>
      <h3>🔐 ATS passwords (vault) <span className={`pill ${v && v.enabled ? "on" : "off"}`}>{v && v.enabled ? `${es.length} account(s)` : "off"}</span></h3>
      <p>Employers on Workday, SAP SuccessFactors, Taleo, iCIMS, Oracle and similar want an account before they take an
        application. Electronic signs in with the accounts kept here - or creates one with your e-mail and a strong password
        and stores it here for you. Encrypted on the server, readable only by you and your own Electronic. LinkedIn and
        Indeed are never stored: Electronic never signs in to a job board.</p>
      {v && !v.enabled && <p style={{ color: "#b45309" }}>{text(v.why)}</p>}
      <div className="label">Import from Google Password Manager, 1Password, Bitwarden, LastPass, Apple, Firefox (CSV export)</div>
      <input type="file" accept=".csv,text/csv" onChange={(e) => upload(e.target.files && e.target.files[0])} />
      <div className="label" style={{ marginTop: 10 }}>Or add one</div>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        <input placeholder="company.wd3.myworkdayjobs.com/..." value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />
        <input placeholder="user name / e-mail" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} autoComplete="off" />
        <input type="password" placeholder="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="new-password" />
        <button className="btn sm" onClick={add} disabled={!f.url || !f.username || !f.password}>Save</button>
      </div>
      {msg && <p className="page-sub">{msg}</p>}
      {es.length > 0 && (
        <table className="tbl" style={{ width: "100%", marginTop: 10 }}>
          <thead><tr><th>site</th><th>user</th><th>from</th><th>last used</th><th></th></tr></thead>
          <tbody>{es.map((e) => (
            <tr key={text(e.id)}>
              <td>{text(e.site)}</td><td>{text(e.username)}</td><td>{text(e.source)}</td>
              <td>{e.last_used ? new Date(Number(e.last_used) * 1000).toLocaleString() : "never"}</td>
              <td style={{ whiteSpace: "nowrap" }}>
                <button className="btn sm ghost" onClick={() => reveal(text(e.id))}>{shown[text(e.id)] ? text(shown[text(e.id)]) : "Show"}</button>{" "}
                <button className="btn sm ghost" onClick={() => remove(text(e.id))}>Delete</button></td>
            </tr>))}</tbody>
        </table>)}
    </div>);
}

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
        <Vault />
      </div>
    </>
  );
}
