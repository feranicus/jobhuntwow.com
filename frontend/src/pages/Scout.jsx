import { useEffect, useRef, useState } from "react";
import { getJSON, postJSON } from "../api.js";

// Every value from the backend is coerced to text before it renders (CLAUDE.md rule 5): the
// jobs come from a third-party feed, so a shape change must never white-screen the page.
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));
const ATS = ["Workday", "Greenhouse", "Lever", "Ashby", "BambooHR", "iCIMS", "Workable", "Paylocity", "Join"];
const LEVELS = [["", "All"], ["intern", "Intern"], ["entry", "Entry"], ["mid", "Mid"], ["senior", "Senior"]];
// Nothing older than a month is ever in the index, so "Any time" means the last 30 days.
const DAYS = [["", "Last 30 days"], ["1", "Last 24 hours"], ["3", "Last 3 days"], ["7", "Last 7 days"], ["14", "Last 14 days"]];

function Pager({ page, setPage, n }) {
  return (
    <div className="row" style={{ gap: 6, margin: "8px 0" }}>
      <button className="btn sm ghost" disabled={page <= 0} onClick={() => setPage(page - 1)}>← Prev</button>
      <span className="page-sub" style={{ margin: 0 }}>page {page + 1} / {n}</span>
      <button className="btn sm ghost" disabled={page >= n - 1} onClick={() => setPage(page + 1)}>Next →</button>
    </div>
  );
}

function SourcesPanel({ s }) {
  if (!s) return <div className="card">loading sources…</div>;
  if (s.error) return <div className="card" style={{ color: "#c0392b" }}>{txt(s.error)}</div>;
  const ix = s.index || {}, lv = s.live || {};
  const list = (a) => (Array.isArray(a) ? a.map(txt).join(", ") : "");
  const repos = (a) => (Array.isArray(a) ? a : []).map((u) => (
    <div key={txt(u)}><a href={/^https:\/\//.test(txt(u)) ? txt(u) : "#"} target="_blank" rel="noopener noreferrer">{txt(u)}</a></div>));
  const per = ix.per_ats && typeof ix.per_ats === "object" ? Object.entries(ix.per_ats) : [];
  return (
    <div className="card" style={{ marginBottom: 14 }}>
      <h3>1. Daily ATS index - {txt(ix.name)}</h3>
      {repos(ix.repos)}
      <p>{txt(ix.how)}. {ix.loaded ? `${txt(ix.jobs)} jobs indexed, feed of ${txt(ix.feed_date)}.` : "The index is not loaded yet."}</p>
      {per.length > 0 && <p><b>Per ATS (measured from our index):</b> {per.map(([a, k]) => `${txt(a)} ${txt(k)}`).join(" · ")}</p>}
      <ul>{(ix.limits || []).map((l, i) => <li key={i}>{txt(l)}</li>)}</ul>
      {s.boards && (<>
        <h3>2. ATS boards directory - {txt(s.boards.name)}</h3>
        {repos(s.boards.repos)}
        <p>{txt(s.boards.how)}. {s.boards.enabled === false ? "The daily sweep is OFF on this server." : ""}
          {" "}{Number(s.boards.jobs) || 0} jobs from {Number(s.boards.live) || 0} live of {Number(s.boards.boards) || 0} boards swept
          {s.boards.swept ? `, last sweep ${txt(s.boards.swept)}` : " - the first sweep has not finished yet"}{s.boards.running ? " (sweeping now)" : ""}.</p>
        {s.boards.per_ats_db && typeof s.boards.per_ats_db === "object" && (
          <p><b>Per ATS (measured):</b> {Object.entries(s.boards.per_ats_db).map(([a, v]) => `${txt(a)} ${Number(v && v.jobs) || 0} jobs / ${Number(v && v.boards) || 0} boards`).join(" · ")}</p>)}
        <ul>{(s.boards.limits || []).map((l, i) => <li key={i}>{txt(l)}</li>)}</ul>
      </>)}
      <h3>3. Live search - {txt(lv.name)}</h3>
      {repos(lv.repos)}
      <p>{txt(lv.how)}. {lv.configured ? "Configured on this server." : "NOT configured on this server."}</p>
      <ul>{(lv.limits || []).map((l, i) => <li key={i}>{txt(l)}</li>)}</ul>
      <p><b>Job boards ({(lv.boards || []).length}):</b> {list(lv.boards)}</p>
      <p><b>ATS boards ({(lv.ats || []).length}, need a Company):</b> {list(lv.ats)}</p>
      <p><b>Company career sites ({(lv.company_sites || []).length}):</b> {list(lv.company_sites)}</p>
    </div>
  );
}

export default function Scout() {
  const [f, setF] = useState({ query: "project manager", company: "", location: "Germany", ats: "", level: "",
                               days: "", include: "", exclude: "", remote_only: false, hide_recruiters: false, live: false });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const [res, setRes] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [applyLog, setApplyLog] = useState(null);
  const [page, setPage] = useState(0);
  const [src, setSrc] = useState(null);
  const [showSrc, setShowSrc] = useState(false);
  const PER = 50;
  const openSources = async () => {
    setShowSrc(!showSrc);
    if (!src) { try { setSrc(await getJSON("/api/scout/sources")); } catch (e) { setSrc({ error: txt(e?.message || e) }); } }
  };

  // A SEARCH IS A RUN (backend scout_run.py): the log streams while it works, Stop keeps what was
  // found, Continue searches the boards the 3-minute budget left.
  const [runId, setRunId] = useState("");
  const [lines, setLines] = useState([]);
  const [st, setSt] = useState(null);
  const pollRef = useRef(null);
  const logRef = useRef(null);
  const stopPolling = () => { if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; } };
  useEffect(() => () => stopPolling(), []);
  useEffect(() => { if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight; }, [lines]);
  const loadResults = async (rid) => {
    try { const r = await getJSON(`/api/scout/run/${encodeURIComponent(rid)}/results`);
      setPage(0); setRes({ ...r, note: "" }); } catch (e) { setErr(txt(e?.message || e)); }
  };
  const poll = (rid) => {
    stopPolling();
    let after = 0;
    pollRef.current = setInterval(async () => {
      try {
        const r = await getJSON(`/api/scout/run/${encodeURIComponent(rid)}?after=${after}`);
        if (Array.isArray(r.lines) && r.lines.length) { setLines((old) => old.concat(r.lines.map(txt))); }
        after = Number(r.next) || after;
        setSt(r);
        if (r.known === false || (r.done && !r.running)) { stopPolling(); setBusy(false); loadResults(rid); }
      } catch (e) { setErr(txt(e?.message || e)); }
    }, 1500);
  };
  const run = async () => {
    setBusy(true); setErr(""); setRes(null); setLines([]); setSt(null);
    try {
      const r = await postJSON("/api/scout/run", {
        query: f.query, company: f.company, location: f.location, include: f.include, exclude: f.exclude,
        ats: f.ats ? [f.ats] : [], levels: f.level ? [f.level] : [], days: f.days ? Number(f.days) : null,
        remote_only: f.remote_only, hide_recruiters: f.hide_recruiters, live: f.live });
      setRunId(txt(r.run_id)); poll(txt(r.run_id));
    } catch (e) { setErr(txt(e?.message || e)); setBusy(false); }
  };
  const stopRun = async () => { try { await postJSON(`/api/scout/run/${encodeURIComponent(runId)}/stop`, {}); } catch (e) { setErr(txt(e?.message || e)); } };
  const continueRun = async () => {
    try { await postJSON(`/api/scout/run/${encodeURIComponent(runId)}/continue`, {});
      setBusy(true); poll(runId); } catch (e) { setErr(txt(e?.message || e)); }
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
            <input type="checkbox" checked={f.live} onChange={set("live")} /> Also search live: LinkedIn, Indeed, Glassdoor + 150 more (up to 3 min, you can stop)</label>
          <button className="btn" onClick={run} disabled={busy}>{busy ? (f.live ? "Searching live sources… up to 3 minutes" : "Searching…") : "Scout jobs"}</button>
        </div>
      </div>
      {err && <p className="page-sub" style={{ color: "var(--danger, #c0392b)" }}>{err}</p>}
      {runId && (
        <div className="card" style={{ marginBottom: 14 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <b>{txt(st?.msg) || "starting…"}</b>
            <span className="page-sub" style={{ margin: 0 }}>{Number(st?.pct) || 0}% · {Number(st?.jobs) || 0} jobs · boards {Number(st?.boards_done) || 0}/{Number(st?.boards_total) || 0}</span>
          </div>
          <div className="bar"><div className="bar-fill" style={{ width: `${Number(st?.pct) || 0}%` }} /></div>
          <div className="row" style={{ gap: 8, margin: "8px 0" }}>
            {st?.running && <button className="btn sm ghost" onClick={stopRun}>Stop and show what was found</button>}
            {st?.running && <button className="btn sm ghost" onClick={() => loadResults(runId)}>Show results so far</button>}
            {st && !st.running && Number(st.boards_left) > 0 && (
              <button className="btn sm" onClick={continueRun}>Continue: {Number(st.boards_left)} board(s) not searched yet (up to 3 more minutes)</button>)}
          </div>
          <pre ref={logRef} style={{ background: "#0b1020", color: "#d7e3ff", padding: 12, borderRadius: 8,
            maxHeight: 320, overflow: "auto", fontSize: 12, lineHeight: 1.45, whiteSpace: "pre-wrap",
            wordBreak: "break-word", margin: 0 }}>{lines.join("\n")}</pre>
        </div>
      )}
      <p className="page-sub"><button className="btn sm ghost" onClick={openSources}>{showSrc ? "Hide" : "Where do these jobs come from?"}</button></p>
      {showSrc && <SourcesPanel s={src} />}
      {res && <p className="page-sub">{txt(res.count)} job(s){Number(res.index_total) > 1000 ? ` (the index had ${txt(res.index_total)} matches; the first 1000 are loaded - narrow the search to see the rest)` : ""} · page {page + 1} of {Math.max(1, Math.ceil((res.jobs?.length || 0) / PER))} · <span className="tag">{txt(res.note)}</span></p>}
      {res && (res.jobs?.length || 0) > PER && <Pager page={page} setPage={setPage} n={Math.ceil(res.jobs.length / PER)} />}
      {res?.jobs?.slice(page * PER, page * PER + PER).map(j => (
        <div key={txt(j.id)} className="jobrow">
          <div>
            <b>{txt(j.role)}</b> <span className="tag">{txt(j.ats)}</span>
            {j.level ? <span className="tag">{txt(j.level)}</span> : null}
            {j.remote ? <span className="tag">remote</span> : null}
            {j.recruiter ? <span className="tag">recruiter</span> : null}
            {j.source === "live" ? <span className="tag">live</span> : null}<br/>
            <small style={{ color: "var(--muted)" }}>{txt(j.company)} · {txt(j.location)}{j.posted ? (j.dated === false ? ` · seen since ${txt(j.posted)}` : ` · posted ${txt(j.posted)}`) : ""}</small>
          </div>
          <div className="row">
            {safeUrl(j.url) && <a className="btn sm ghost" href={safeUrl(j.url)} target="_blank" rel="noopener noreferrer">Open posting ↗</a>}
            <button className="btn sm ghost" onClick={() => apply(j)}>Apply →</button>
          </div>
        </div>
      ))}
      {res && (res.jobs?.length || 0) > PER && <Pager page={page} setPage={setPage} n={Math.ceil(res.jobs.length / PER)} />}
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
