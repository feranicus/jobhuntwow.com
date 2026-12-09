import { useState } from "react";
import { postJSON } from "../api.js";

// Every value from the backend is coerced to text before it renders (CLAUDE.md rule 5): the
// jobs come from a third-party feed, so a shape change must never white-screen the page.
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));
const ATS = ["Workday", "Greenhouse", "Lever", "Ashby", "BambooHR", "iCIMS", "Workable", "Paylocity", "JOIN"];

export default function Scout() {
  const [q, setQ] = useState("project manager");
  const [loc, setLoc] = useState("Germany");
  const [remoteOnly, setRemoteOnly] = useState(false);
  const [ats, setAts] = useState("");
  const [res, setRes] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [applyLog, setApplyLog] = useState(null);

  const run = async () => {
    setBusy(true); setErr("");
    try {
      setRes(await postJSON("/api/scout", { query: q, location: loc, remote_only: remoteOnly, ats: ats ? [ats] : [], limit: 100 }));
    } catch (e) { setErr(txt(e?.message || e)); } finally { setBusy(false); }
  };
  const apply = async (job) => {
    const first = await postJSON("/api/apply", { job_id: job.id, confirm: false });
    if (first.status === "needs_confirmation" && confirm(`Confirm & submit application to ${txt(job.company)} — ${txt(job.role)}?`)) {
      setApplyLog(await postJSON("/api/apply", { job_id: job.id, confirm: true }));
    }
  };
  const safeUrl = (u) => (/^https?:\/\//i.test(txt(u)) ? txt(u) : "");

  return (
    <>
      <h1 className="page-h">Job Scout</h1>
      <p className="page-sub">Search open roles straight from the ATS - Workday, Greenhouse, Lever, Ashby, BambooHR, iCIMS and more.</p>
      <div className="row" style={{marginBottom:16, flexWrap:"wrap", gap:8}}>
        <input className="input" style={{maxWidth:260}} value={q} onChange={e => setQ(e.target.value)} placeholder="role / keywords" />
        <input className="input" style={{maxWidth:200}} value={loc} onChange={e => setLoc(e.target.value)} placeholder="location (city or country)" />
        <select className="input" style={{maxWidth:160}} value={ats} onChange={e => setAts(e.target.value)}>
          <option value="">All ATS</option>
          {ATS.map(a => <option key={a} value={a}>{a}</option>)}
        </select>
        <label style={{display:"flex", alignItems:"center", gap:6}}>
          <input type="checkbox" checked={remoteOnly} onChange={e => setRemoteOnly(e.target.checked)} /> remote only
        </label>
        <button className="btn" onClick={run} disabled={busy}>{busy ? "Searching…" : "Scout jobs"}</button>
      </div>
      {err && <p className="page-sub" style={{color:"var(--danger, #c0392b)"}}>{err}</p>}
      {res && <p className="page-sub">showing {txt(res.count)} of {txt(res.total)} · <span className="tag">{txt(res.note)}</span></p>}
      {res?.jobs?.map(j => (
        <div key={txt(j.id)} className="jobrow">
          <div>
            <b>{txt(j.role)}</b> <span className="tag">{txt(j.ats)}</span>{j.remote ? <span className="tag">remote</span> : null}<br/>
            <small style={{color:"var(--muted)"}}>{txt(j.company)} · {txt(j.location)}{j.posted ? ` · ${txt(j.posted).slice(0, 10)}` : ""}</small>
          </div>
          <div className="row">
            {safeUrl(j.url) && <a className="btn sm ghost" href={safeUrl(j.url)} target="_blank" rel="noopener noreferrer">Open posting ↗</a>}
            <button className="btn sm ghost" onClick={() => apply(j)}>Apply →</button>
          </div>
        </div>
      ))}
      {applyLog && (
        <div className="card" style={{marginTop:14}}>
          <h3>✅ {txt(applyLog.status)} — {txt(applyLog.job_id)}</h3>
          <ol style={{margin:"8px 0 0 18px",color:"var(--muted)",fontSize:13.5}}>
            {applyLog.steps?.map((s,i) => <li key={i} style={{margin:"3px 0"}}>{txt(s)}</li>)}
          </ol>
          <p style={{marginTop:8}}>{txt(applyLog.note)}</p>
        </div>
      )}
    </>
  );
}
