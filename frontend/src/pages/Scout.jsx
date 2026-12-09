import { useState } from "react";
import { postJSON } from "../api.js";

// Every value from the backend is coerced to text before it renders (CLAUDE.md rule 5): the
// jobs come from a third-party feed, so a shape change must never white-screen the page.
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));
const ATS = ["Workday", "Greenhouse", "Lever", "Ashby", "BambooHR", "iCIMS", "Workable", "Paylocity", "Join"];
const LEVELS = [["", "All"], ["intern", "Intern"], ["entry", "Entry"], ["mid", "Mid"], ["senior", "Senior"]];
// Nothing older than a month is ever in the index, so "Any time" means the last 30 days.
const DAYS = [["", "Last 30 days"], ["1", "Last 24 hours"], ["3", "Last 3 days"], ["7", "Last 7 days"], ["14", "Last 14 days"]];

export default function Scout() {
  const [f, setF] = useState({ query: "project manager", company: "", location: "Germany", ats: "", level: "",
                               days: "", include: "", exclude: "", remote_only: false, hide_recruiters: false, live: false });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const [res, setRes] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [applyLog, setApplyLog] = useState(null);

  const run = async () => {
    setBusy(true); setErr("");
    try {
      setRes(await postJSON("/api/scout", {
        query: f.query, company: f.company, location: f.location, include: f.include, exclude: f.exclude,
        ats: f.ats ? [f.ats] : [], levels: f.level ? [f.level] : [], days: f.days ? Number(f.days) : null,
        remote_only: f.remote_only, hide_recruiters: f.hide_recruiters, live: f.live, limit: 100 }));
    } catch (e) { setErr(txt(e?.message || e)); } finally { setBusy(false); }
  };
  const apply = async (job) => {
    const first = await postJSON("/api/apply", { job_id: job.id, confirm: false });
    if (first.status === "needs_confirmation" && confirm(`Confirm & submit application to ${txt(job.company)} — ${txt(job.role)}?`)) {
      setApplyLog(await postJSON("/api/apply", { job_id: job.id, confirm: true }));
    }
  };
  const safeUrl = (u) => (/^https?:\/\//i.test(txt(u)) ? txt(u) : "");
  const field = { display: "flex", flexDirection: "column", gap: 4, flex: "1 1 220px" };
  const onKey = (e) => { if (e.key === "Enter") run(); };

  return (
    <>
      <h1 className="page-h">Job Scout</h1>
      <p className="page-sub">Open roles from the ATS (Workday, Greenhouse, Lever, Ashby, BambooHR, iCIMS…) and, live, LinkedIn, Indeed, Glassdoor and 150+ more. Last 30 days only.</p>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="row" style={{ flexWrap: "wrap", gap: 12 }} onKeyDown={onKey}>
          <label style={field}>Job title<input className="input" value={f.query} onChange={set("query")} placeholder="e.g. project manager" /></label>
          <label style={field}>Company<input className="input" value={f.company} onChange={set("company")} placeholder="e.g. siemens" /></label>
          <label style={field}>Location<input className="input" value={f.location} onChange={set("location")} placeholder="city or country" /></label>
          <label style={field}>ATS<select className="input" value={f.ats} onChange={set("ats")}>
            <option value="">All ATS</option>{ATS.map(a => <option key={a} value={a}>{a}</option>)}</select></label>
          <label style={field}>Experience level<select className="input" value={f.level} onChange={set("level")}>
            {LEVELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          <label style={field}>Date posted<select className="input" value={f.days} onChange={set("days")}>
            {DAYS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          <label style={field}>Include keywords (any)<input className="input" value={f.include} onChange={set("include")} placeholder="e.g. senior, lead" /></label>
          <label style={field}>Exclude keywords<input className="input" value={f.exclude} onChange={set("exclude")} placeholder="e.g. intern, sales" /></label>
        </div>
        <div className="row" style={{ flexWrap: "wrap", gap: 16, marginTop: 12 }}>
          <label><input type="checkbox" checked={f.remote_only} onChange={set("remote_only")} /> Remote only</label>
          <label><input type="checkbox" checked={f.hide_recruiters} onChange={set("hide_recruiters")} /> Hide recruiter-posted jobs</label>
          <label title="Ever Jobs: LinkedIn, Indeed, Glassdoor, Google Jobs and 150+ more; with a Company, its ATS too. Takes up to a minute.">
            <input type="checkbox" checked={f.live} onChange={set("live")} /> Also search live: LinkedIn, Indeed, Glassdoor + 150 more (up to 1 min)</label>
          <button className="btn" onClick={run} disabled={busy}>{busy ? (f.live ? "Searching live sources… up to a minute" : "Searching…") : "Scout jobs"}</button>
        </div>
      </div>
      {err && <p className="page-sub" style={{ color: "var(--danger, #c0392b)" }}>{err}</p>}
      {res && <p className="page-sub">showing {txt(res.count)} of {txt(res.total)} · <span className="tag">{txt(res.note)}</span></p>}
      {res?.jobs?.map(j => (
        <div key={txt(j.id)} className="jobrow">
          <div>
            <b>{txt(j.role)}</b> <span className="tag">{txt(j.ats)}</span>
            {j.level ? <span className="tag">{txt(j.level)}</span> : null}
            {j.remote ? <span className="tag">remote</span> : null}
            {j.recruiter ? <span className="tag">recruiter</span> : null}
            {j.source === "live" ? <span className="tag">live</span> : null}<br/>
            <small style={{ color: "var(--muted)" }}>{txt(j.company)} · {txt(j.location)}{j.posted ? ` · posted ${txt(j.posted)}` : ""}</small>
          </div>
          <div className="row">
            {safeUrl(j.url) && <a className="btn sm ghost" href={safeUrl(j.url)} target="_blank" rel="noopener noreferrer">Open posting ↗</a>}
            <button className="btn sm ghost" onClick={() => apply(j)}>Apply →</button>
          </div>
        </div>
      ))}
      {applyLog && (
        <div className="card" style={{ marginTop: 14 }}>
          <h3>✅ {txt(applyLog.status)} — {txt(applyLog.job_id)}</h3>
          <ol style={{ margin: "8px 0 0 18px", color: "var(--muted)", fontSize: 13.5 }}>
            {applyLog.steps?.map((s, i) => <li key={i} style={{ margin: "3px 0" }}>{txt(s)}</li>)}
          </ol>
          <p style={{ marginTop: 8 }}>{txt(applyLog.note)}</p>
        </div>
      )}
    </>
  );
}
