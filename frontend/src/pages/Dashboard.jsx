import { useEffect, useState } from "react";
import { getJSON } from "../api.js";
import { Link } from "react-router-dom";
import ProfileBanner from "../components/ProfileBanner.jsx";

// Every state on this page is MEASURED by the server (/api/connections reads the thing itself).
// "unknown" is shown as unknown - never as "disconnected", and never a stored flag.
const LABEL = { connected: "connected", off: "not set", unknown: "unknown" };
function Pill({ s }) {
  const st = (s && s.state) || "unknown";
  return <span className={"pill " + (st === "connected" ? "on" : st === "unknown" ? "unk" : "off")}>{LABEL[st] || "unknown"}</span>;
}
const text = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));

export default function Dashboard() {
  const [conn, setConn] = useState(null);
  useEffect(() => { getJSON("/api/connections").then(setConn).catch(() => setConn({})); }, []);
  const c = conn || {};
  const models = Array.isArray(c?.electronic?.models) ? c.electronic.models : [];
  return (
    <>
      <h1 className="page-h">Dashboard</h1>
      <ProfileBanner />
      <p className="page-sub">Your job hunt, run by Electronic: it scouts roles, qualifies every one, tailors your documents and applies for you.</p>
      <div className="banner">
        🤖 <b>Electronic</b> works in this order: <b>1</b> search in Job Scout · <b>2</b> qualify every job first ·
        <b> 3</b> tailor a resume and cover letter for the ones that fit (they appear in your Pipeline) ·
        <b> 4</b> apply · <b>5</b> anything it could not finish waits for you, exactly where it stopped.
      </div>
      <div className="cards">
        <div className="card"><h3>🤖 Electronic <Pill s={c.electronic} /></h3>
          <p>{text(c?.electronic?.detail) || "checking…"}{models.length ? <><br /><small>{models.join(" · ")}</small></> : null}</p></div>
        <div className="card"><h3>💬 Telegram <Pill s={c.telegram} /></h3>
          <p>{text(c?.telegram?.detail) || "checking…"}</p></div>
        <div className="card"><h3>🔗 LinkedIn <span className={"pill " + (c?.linkedin?.connected ? "on" : "off")}>{c?.linkedin?.connected ? "connected" : "not set"}</span></h3>
          <p>Scout roles from your network. <Link to="/connections">Connect →</Link></p></div>
        <div className="card"><h3>🚀 Quick start</h3><p><Link to="/scout">Job Scout →</Link> · <Link to="/pipeline">Pipeline →</Link> · <Link to="/tailor">Tailor →</Link></p></div>
      </div>
    </>
  );
}
