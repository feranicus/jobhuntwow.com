import { useEffect, useRef, useState } from "react";
import { getJSON, postJSON, openElectronic } from "../api.js";
import ProfileBanner from "../components/ProfileBanner.jsx";
import LinkedInPeople from "../components/LinkedInPeople.jsx";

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

// DATA STATUS - always on screen: per source and per ATS, when it was last updated, whether it is
// updating NOW, how far along and how long is left. Backend: datastatus.py, GET /api/scout/status.
const ago = (t, now) => {
  const s = Math.max(0, Math.round((Number(now) || Date.now() / 1000) - Number(t)));
  if (!Number(t)) return "never";
  if (s < 90) return `${s}s ago`;
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 172800) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
};
const dur = (s) => {
  const n = Number(s);
  if (s === null || s === undefined || !Number.isFinite(n)) return "";
  if (n < 90) return `${Math.round(n)}s`;
  if (n < 5400) return `${Math.round(n / 60)} min`;
  return `${(n / 3600).toFixed(1)} h`;
};
const STATE_COLOR = { updating: "#2563eb", ready: "#16a34a", idle: "#16a34a", done: "#16a34a",
  off: "#64748b", waiting: "#b45309", empty: "#b45309", rate_limited: "#b45309", unknown: "#b45309",
  error: "#c0392b", down: "#c0392b" };
const Pill = ({ s }) => (
  <span className="tag" style={{ color: "#fff", background: STATE_COLOR[txt(s)] || "#64748b" }}>{txt(s) || "?"}</span>);
const Bar = ({ p }) => (Number.isFinite(Number(p)) && p !== null ? (
  <div style={{ minWidth: 120 }}><div className="bar" style={{ margin: "2px 0" }}>
    <div className="bar-fill" style={{ width: `${Number(p)}%` }} /></div>
    <span style={{ fontSize: 11 }}>{Number(p)}% done · {(100 - Number(p)).toFixed(1)}% left</span></div>) : null);

// COLLAPSED BY DEFAULT (2026-12-11): the per-source / per-ATS detail is operator information, too
// much for a job seeker. One button opens it; it polls ONLY while open, and remembers the choice
// across navigation (module-level, like the search itself).
const DS_KEEP = { shown: false };
function DataStatus() {
  const [shown, setShown] = useState(DS_KEEP.shown);
  const toggle = () => { DS_KEEP.shown = !shown; setShown(!shown); };
  if (!shown) {
    return (
      <p className="page-sub" style={{ marginBottom: 14 }}>
        <button className="btn sm ghost" onClick={toggle}>Show data status</button>
      </p>);
  }
  return <DataStatusPanel onHide={toggle} />;
}

function DataStatusPanel({ onHide }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(false);
  const [openFiles, setOpenFiles] = useState(false);
  const [openStap, setOpenStap] = useState(false);
  useEffect(() => {
    let alive = true, timer = null;
    const tick = async () => {
      let next = 60000;
      try { const r = await getJSON("/api/scout/status"); if (alive) { setD(r); setErr(""); }
        if (r && r.updating) next = 10000; }
      catch (e) { if (alive) setErr(txt(e?.message || e)); }
      if (alive) timer = setTimeout(tick, next);
    };
    tick();
    return () => { alive = false; if (timer) clearTimeout(timer); };
  }, []);
  if (err && !d) return <div className="card" style={{ marginBottom: 14, color: "#c0392b" }}>Data status unavailable: {err}</div>;
  if (!d) return <div className="card" style={{ marginBottom: 14 }}>Loading data status…</div>;
  const now = d.now;
  const src = Array.isArray(d.sources) ? d.sources : [];
  const boards = src.find((s) => s && s.key === "boards");
  const per = boards && Array.isArray(boards.per_ats) ? boards.per_ats : [];
  const tmap = src.find((s) => s && s.key === "techmap");
  const files = tmap && Array.isArray(tmap.per_file) ? tmap.per_file : [];
  const stap = src.find((s) => s && s.key === "stapply");
  const countries = stap && Array.isArray(stap.per_country) ? stap.per_country : [];
  const sources = stap && Array.isArray(stap.per_source) ? stap.per_source : [];
  const when = (s) => (s.key === "live" ? "asked at search time" : s.updated_at ? ago(s.updated_at, now) : s.state === "updating" ? "first run in progress" : "never");
  return (
    <div className="card" style={{ marginBottom: 14 }}>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <h3 style={{ margin: 0 }}>Data status {d.updating ? "· updating now" : ""}</h3>
        <span style={{ fontSize: 12 }}>refreshes every {d.updating ? "10 s" : "minute"}{" "}
          <button className="btn sm ghost" style={{ marginLeft: 8 }} onClick={onHide}>Hide data status</button></span>
      </div>
      <table style={{ width: "100%", fontSize: 13, borderCollapse: "collapse", marginTop: 8 }}>
        <thead><tr style={{ textAlign: "left" }}><th>Source</th><th>State</th><th>Jobs</th><th>Last updated</th><th>Progress</th><th>Time left</th><th>Next update</th></tr></thead>
        <tbody>{src.map((s, i) => (
          <tr key={i} style={{ borderTop: "1px solid #e2e8f0", verticalAlign: "top" }}>
            <td>{txt(s.name || s.key)}{s.why ? <div style={{ fontSize: 11, color: "#64748b" }}>{txt(s.why)}</div> : null}
              {s.error ? <div style={{ fontSize: 11, color: "#c0392b" }}>{txt(s.error)}</div> : null}</td>
            <td><Pill s={s.state} /></td>
            <td>{s.jobs === null || s.jobs === undefined ? (s.key === "live" ? `${txt(s.boards)} boards` : "-") : Number(s.jobs).toLocaleString()}
              {s.key === "boards" && s.boards ? <div style={{ fontSize: 11 }}>{Number(s.live) || 0} live / {Number(s.boards)} boards</div> : null}
              {s.detail ? <div style={{ fontSize: 11 }}>{txt(s.detail)}</div> : null}</td>
            <td>{when(s)}{s.feed_date ? <div style={{ fontSize: 11 }}>feed {txt(s.feed_date)}</div> : null}</td>
            <td>{s.state === "updating" ? (<><Bar p={s.pct} />{s.progress ? <span style={{ fontSize: 11 }}>{txt(s.progress)}</span> : null}
              {s.total ? <span style={{ fontSize: 11 }}>{Number(s.done)} / {Number(s.total)} {s.key === "startups" ? "companies" : s.key === "techmap" ? "files" : "boards"}</span> : null}</>) : "-"}</td>
            <td>{s.state === "updating" ? (s.eta_s === null || s.eta_s === undefined ? "measuring…" : dur(s.eta_s)) : "-"}</td>
            <td>{s.next_at && s.state !== "updating" ? (Number(s.next_at) > Number(now) ? `in ${dur(Number(s.next_at) - Number(now))}` : "due") : "-"}</td>
          </tr>))}</tbody>
      </table>
      {per.length > 0 && (<>
        <button className="btn sm ghost" style={{ marginTop: 8 }} onClick={() => setOpen(!open)}>
          {open ? "Hide" : "Show"} the {per.length} ATS in the boards directory</button>
        {open && (
          <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse", marginTop: 6 }}>
            <thead><tr style={{ textAlign: "left" }}><th>ATS</th><th>State</th><th>Jobs</th><th>Live boards</th><th>Last checked</th><th>This sweep</th><th>Time left</th><th>Errors</th></tr></thead>
            <tbody>{per.map((r, i) => (
              <tr key={i} style={{ borderTop: "1px solid #e2e8f0" }}>
                <td>{txt(r.ats)}</td><td><Pill s={r.state} /></td>
                <td>{r.jobs === null || r.jobs === undefined ? "-" : Number(r.jobs).toLocaleString()}</td>
                <td>{r.live === null || r.live === undefined ? "-" : `${Number(r.live)} / ${Number(r.stored_boards) || 0}`}</td>
                <td>{r.last_checked ? txt(r.last_checked) : "never"}</td>
                <td>{r.boards ? (<>{r.state === "updating" ? <Bar p={r.pct} /> : null}<span style={{ fontSize: 11 }}>{Number(r.done) || 0} / {Number(r.boards)}</span></>) : "-"}</td>
                <td>{r.state === "updating" ? (r.eta_s === null || r.eta_s === undefined ? "measuring…" : dur(r.eta_s)) : "-"}</td>
                <td>{Number(r.errors) || 0}{Number(r.skipped) ? ` · ${Number(r.skipped)} skipped (rate limited)` : ""}</td>
              </tr>))}</tbody>
          </table>)}
      </>)}
      {files.length > 0 && (<>
        <button className="btn sm ghost" style={{ marginTop: 8, marginLeft: 8 }} onClick={() => setOpenFiles(!openFiles)}>
          {openFiles ? "Hide" : "Show"} the {files.length} Israeli Tech Map files</button>
        {openFiles && (
          <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse", marginTop: 6 }}>
            <thead><tr style={{ textAlign: "left" }}><th>File</th><th>Rows published</th><th>Newest job</th><th>Last downloaded</th><th>Last checked</th><th>Version</th></tr></thead>
            <tbody>{files.map((r, i) => (
              <tr key={i} style={{ borderTop: "1px solid #e2e8f0" }}>
                <td>{txt(r.file)}</td><td>{Number(r.rows) || 0}</td><td>{r.newest ? txt(r.newest) : "-"}</td>
                <td>{r.fetched ? ago(r.fetched, now) : "never"}</td><td>{r.checked ? ago(r.checked, now) : "never"}</td>
                <td><code>{txt(r.sha)}</code></td>
              </tr>))}</tbody>
          </table>)}
      </>)}
      {countries.length > 0 && (<>
        <button className="btn sm ghost" style={{ marginTop: 8, marginLeft: 8 }} onClick={() => setOpenStap(!openStap)}>
          {openStap ? "Hide" : "Show"} Stapply per country and per source</button>
        {openStap && (
          <div className="row" style={{ gap: 24, alignItems: "flex-start", marginTop: 6 }}>
            <table style={{ fontSize: 12, borderCollapse: "collapse" }}>
              <thead><tr style={{ textAlign: "left" }}><th>Country</th><th>Jobs</th></tr></thead>
              <tbody>{countries.map((r, i) => (<tr key={i} style={{ borderTop: "1px solid #e2e8f0" }}><td>{txt(r.country)}</td><td>{Number(r.jobs).toLocaleString()}</td></tr>))}</tbody>
            </table>
            <table style={{ fontSize: 12, borderCollapse: "collapse" }}>
              <thead><tr style={{ textAlign: "left" }}><th>Source</th><th>Jobs</th></tr></thead>
              <tbody>{sources.map((r, i) => (<tr key={i} style={{ borderTop: "1px solid #e2e8f0" }}><td>{txt(r.source)}</td><td>{Number(r.jobs).toLocaleString()}</td></tr>))}</tbody>
            </table>
          </div>)}
      </>)}
    </div>
  );
}

// AUTOPILOT (backend autopilot.py): after a search, "Start Qualifying & Applying" hands every job to
// the browser agent on the staging twin. It qualifies each one against his profile, tailors, applies
// and writes the Pipeline. Shown only to the accounts the server enables; polls only while visible.
const AP_STATE = { qualified: "#0d9488", applied: "#16a34a", rejected: "#64748b", hold: "#b45309", needs_human: "#c0392b",
  failed: "#c0392b", working: "#2563eb", queued: "#475569" };
// ONE BUTTON PER LOG (2026-12-11, his order): the server keeps each file; nothing here is parsed.
const AP_LOGS = [
  ["failures", "Failed forms", "every job that was not sent: why, a recording of its form (what it asks, what stayed empty) and the engine's last lines"],
  ["alt_email", "Alt email sent", "every application that went to the company by email because its form could not be sent: to whom, when, came back or not - and why the others got none"],
  ["people", "Search for people", "how the VP or Head, HR and the manager were looked for: every search, model, retry, proof and refusal, per job"],
  ["whyno", "What it learned", "the daily study of the jobs you rejected: why, which new rules, what it took off your waiting list"],
  ["candidate", "candidate.md", "your profile exactly as Electronic uses it on every form right now - every answer it learned is in it"],
  ["answers", "Learned answers", "everything you answered on Telegram, remembered for every future form (candidate.md stays yours)"],
  ["cost", "Run cost", "what the last run cost: models by phase, the twin droplet's hours, per job and per application"],
  ["all", "Everything", "docker compose logs of all four containers, interleaved - what `jhw.py logs` showed on your PC"],
  ["worker", "Worker", "every qualify / tailor / apply decision, with the reason"],
  ["graph", "LangGraph", "every node entered, left, retried or failed, with timings"],
  ["engine", "Playwright engine", "every form field the ATS driver filled, per application"],
  ["events", "Engine events", "events.jsonl - every structured step of every driver"],
  ["models", "4 models: health", "per model: calls, failures by status, latency, last error - working or not"],
  ["llm", "LLM calls", "every model call: model, tokens, cost, status"],
  ["stagehand", "Stagehand", "the AI browser service"],
  ["chromium", "Chromium", "the browser container: supervisord, Chrome, noVNC"],
  ["telegram", "Telegram", "the whole conversation: what the bot sent you and what you replied"],
  ["tailscale", "Tailscale", "the home bridge, checked every 5 min: reachable, exit node, the address traffic leaves from, and the fix"],
  // THE SELF-IMPROVEMENT LOOP, 2026-12-12, his order: what improved, how many times, by which tool or model
  ["improve", "Self-improvement", "every save, learn and continue cycle: what was missing, which tool or model filled it - Jev, PlayJev, the LLM driver, your answers, your files - and what was learned"],
  ["improve_jobs", "Improvement per job", "one row per job: how many improvement cycles it took, runs, fields filled per tool, answers learned, the result"],
];

// EVERY USER'S OWN LOGS (2026-12-15, his question: "on page of every user I do not see all those buttons with the logs
// ... WHY"): they were his stack's only. A user's slot uploads its logs (pool_agent, filed under that user), so each
// user gets the logs that are THEIRS - not his Telegram, Tailscale, Stagehand or the twin's cost. ONE home for the
// list on the server: autopilot.USER_LOG_KINDS (asserted equal by tests/test_fleet.py).
const USER_LOG_KINDS = ["candidate", "answers", "all", "worker", "graph", "engine", "events", "llm", "chromium", "improve", "improve_jobs"];
const USER_LOGS = AP_LOGS.filter(([k]) => USER_LOG_KINDS.includes(k));
const MEMBER_LOGS = AP_LOGS.filter(([k]) => USER_LOG_KINDS.includes(k) || k === "alt_email" || k === "whyno");   // the server decides the same way: user_kinds()

// HIS RESTART BUTTON (2026-12-14): the website cannot touch docker - it stores ONE request, the twin's host agent
// (every 30 s) runs it and reports back. His account only, checked on the server. Polls only while one is pending.
function RestartTwin({ own }) {
  const [r, setR] = useState(null);
  const [err, setErr] = useState("");
  const load = () => getJSON("/api/autopilot/restart").then((x) => setR((x && x.restart) || {})).catch(() => {});
  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (!r || txt(r.state) !== "pending") return undefined;
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [r && r.state]); // eslint-disable-line react-hooks/exhaustive-deps
  const go = async (what) => {
    setErr("");
    try { const x = await postJSON("/api/autopilot/restart", { what }); setR({ ...x, state: "pending" }); }
    catch (e) { setErr(txt(e && e.message)); }
  };
  const st = txt(r && r.state);
  return (
    <span className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }}>
      <button className="btn sm ghost" disabled={st === "pending"} onClick={() => go("worker")}
        title="restart the worker container (the one that applies) - the browser and its logins stay">Restart worker</button>
      <button className="btn sm ghost" disabled={st === "pending"} onClick={() => go("browser")}
        title="restart Chrome + noVNC, then the worker and Stagehand that live in its network">Restart browser</button>
      <button className="btn sm ghost" disabled={st === "pending"} onClick={() => go("all")}
        title="restart the whole Electronic stack on the twin">Restart everything</button>
      {own && <button className="btn sm ghost" disabled={st === "pending"} onClick={() => go("tailscale")}
        title="restart only the Tailscale home bridge (your home address for the job sites); the worker and the browser go on">Restart Tailscale</button>}
      {st === "pending" && <span className="page-sub" style={{ margin: 0 }}>restart of {txt(r.what)} requested - the twin picks it up within 30 s…</span>}
      {st === "ok" && <span className="page-sub" style={{ margin: 0, color: "#16a34a" }}>last restart ({txt(r.what)}) done</span>}
      {st === "failed" && <span className="page-sub" style={{ margin: 0, color: "#b91c1c" }} title={txt(r.out)}>
        last restart ({txt(r.what)}) FAILED: {txt(r.out).split("\n").slice(-2).join(" ")}</span>}
      {err && <span className="page-sub" style={{ margin: 0, color: "#b91c1c" }}>{err}</span>}
    </span>);
}

function AutopilotPanel({ runId, count, sourcesButton }) {
  const [s, setS] = useState(null);
  const [msg, setMsg] = useState("");
  const [needProfile, setNeedProfile] = useState("");
  const [open, setOpen] = useState(true);
  const [page, setPage] = useState(0);            // the results table, 50 a page
  const [filter, setFilter] = useState("");       // "" = every final state
  const [track, setTrack] = useState("");         // "" = both tracks; contract / permanent (engagement.py)
  // THE SCREEN BEHIND A TWO-WORD LABEL (2026-12-13): ?item=<id> opens it, the browser's Back closes it
  const [openItem, setOpenItem] = useState(() => new URLSearchParams(window.location.search).get("item") || "");
  useEffect(() => {
    const onPop = () => setOpenItem(new URLSearchParams(window.location.search).get("item") || "");
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  const openJob = (id) => {
    window.history.pushState({}, "", "?item=" + encodeURIComponent(txt(id)));
    setOpenItem(txt(id));
    window.scrollTo(0, 0);
  };
  const closeJob = () => {
    if (new URLSearchParams(window.location.search).get("item")) window.history.back();
    setOpenItem("");
  };
  // EVERY HOOK ABOVE THE FIRST EARLY RETURN (2026-12-20): this useState sat below `if (!s ...) return`, so the
  // second render called one hook more than the first -> React #310 and a white Job Scout in production.
  const [showLessons, setShowLessons] = useState(false);
  const [view, setView] = useState("live");       // what the live window shows ("live" = the event feed)
  const [viewText, setViewText] = useState("");
  const pageRef = useRef(0), filterRef = useRef(""), trackRef = useRef("");
  pageRef.current = page; filterRef.current = filter; trackRef.current = track;
  const statusUrl = () => `/api/autopilot/status?page=${pageRef.current}&state=${encodeURIComponent(filterRef.current)}&track=${encodeURIComponent(trackRef.current)}`;
  const logRef = useRef(null);
  const active = !!(s && (s.campaigns || []).some((c) => c.state === "active" && ((c.counts || {}).queued || (c.counts || {}).working)));
  useEffect(() => {
    let alive = true, timer = null;
    const tick = async () => {
      let next = 20000;
      try { const r = await getJSON(statusUrl()); if (alive) setS(r);
        if (r && (r.campaigns || []).some((c) => c.state === "active" && ((c.counts || {}).queued || (c.counts || {}).working))) next = 5000;
      } catch (e) { /* not enabled or offline */ }
      if (alive) timer = setTimeout(tick, next);
    };
    tick();
    return () => { alive = false; if (timer) clearTimeout(timer); };
  }, []);
  // a new page or filter is fetched at once, not at the next poll
  useEffect(() => { getJSON(statusUrl()).then(setS).catch(() => {}); }, [page, filter, track]);
  // THE LIVE WINDOW SHOWS ANY LOG, NOT ONLY THE EVENT FEED (2026-12-11, his words: "in this window live
  // we need also all the logs"). The newest ~300 KB of the chosen file, every 5 s while it is open.
  useEffect(() => {
    if (view === "live") return undefined;
    let alive = true, timer = null;
    const pull = async () => {
      try {
        const r = await fetch(`/api/autopilot/logs/${encodeURIComponent(view)}?tail=300000`, { credentials: "include" });
        const t = await r.text();
        if (alive) setViewText(r.ok ? t : `(${r.status}) ${t.slice(0, 300)}`);
      } catch (e) { if (alive) setViewText(`could not load the ${view} log: ${txt(e?.message || e)}`); }
      if (alive) timer = setTimeout(pull, 5000);
    };
    setViewText("loading…"); pull();
    return () => { alive = false; if (timer) clearTimeout(timer); };
  }, [view]);
  useEffect(() => { if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight; }, [s, viewText]);
  // ONE ROW: where the jobs come from, start the autopilot, watch its browser (his order, 2026-12-11)
  if (!s || !s.allowed) return <p className="page-sub">{sourcesButton}</p>;
  const start = async () => {
    if (!runId) return;
    if (!confirm(`Hand all ${Number(count) || 0} jobs of this search to Electronic? It qualifies EVERY job against your profile first, tailors a resume and cover letter for the ones that fit (they appear in your Pipeline), and only then applies to them, 24/7.`)) return;
    try { const r = await postJSON("/api/autopilot/start", { run_id: runId });
      // NO PROFILE, NO APPLICATIONS (2026-12-14): a user who never built their candidate.md is sent to
      // the Q&A with Electronic instead of a form filler with nothing to fill from. The body may carry it
      // flat or inside FastAPI's `detail`; both are read.
      const pd = r && typeof r.detail === "object" && r.detail ? r.detail : (r || {});
      if (txt(pd.detail) === "profile_incomplete" || txt(r && r.detail) === "profile_incomplete" || txt(pd.code) === "profile_incomplete") {
        setNeedProfile(txt(pd.message) || "Electronic needs your profile before it can apply for you.");
        openElectronic("profile");
        return;
      }
      setMsg(r.ok ? `Queued ${r.queued} job(s)${Number(r.requeued) ? ` (${Number(r.requeued)} retried under the new rules)` : ""}; ${r.duplicate} were already done in an earlier run.${(() => { const p = r.pool || {};
        return txt(p.slot) && txt(p.slot) !== "main" ? ` Your private browser (${txt(p.slot)}) is starting - give it a minute.`
          : txt(p.state) === "waiting" ? ` All browsers are busy: you are number ${Number(p.position) || 0} in the queue, it starts by itself.` : ""; })()}` : txt(r.detail || r.why));
      setS(await getJSON(statusUrl())); setOpen(true);
    } catch (e) { setMsg(txt(e?.message || e)); }
  };
  const uploadBaseline = (cid, kind, file) => {
    if (!file) return;
    const rd = new FileReader();
    rd.onload = async () => {
      try {
        const b64 = String(rd.result || "").split(",").pop();
        const r = await postJSON("/api/autopilot/baseline/" + encodeURIComponent(txt(cid)), { kind, name: file.name, b64 });
        setMsg(r.ok ? `${file.name} is now the baseline ${kind === "cover" ? "cover letter" : "resume"} of this search.` : txt(r.detail));
      } catch (e) { setMsg(txt(e && e.message)); }
    };
    rd.readAsDataURL(file);
  };
  const setRoute = async (mode) => {
    try { const r = await postJSON("/api/autopilot/route", { mode });
      setMsg(r.ok ? `Route set: ${mode === "home" ? "your home IP for every site" : mode === "server" ? "the server's IP only" : "server IP, home IP only when a site blocks it"}${mode === "home" ? " - the live browser restarts on it within a minute (between jobs), your own noVNC tabs included" : " - the live browser follows within a minute, between jobs"}.` : txt(r.detail));
    } catch (e) { setMsg(txt(e && e.message)); }
  };
  const rescore = async () => {
    if (!confirm("Re-judge every job the OLD qualifier rejected? They are queued again; the ones that fit get tailored and applied.")) return;
    try { const r = await postJSON("/api/autopilot/rescore", {});
      setMsg(r.queued ? `Re-scoring ${Number(r.queued)} old rejection(s) with the current rules.` : txt(r.why || "nothing to re-score"));
      setS(await getJSON(statusUrl())); setOpen(true);
    } catch (e) { setMsg(txt(e?.message || e)); }
  };
  // RESTART ALT EMAIL (2026-12-27, mailrun.py): the numbers first, then his yes.
  const altEmail = async () => {
    try {
      const p = await postJSON("/api/autopilot/alt-email/preview", {});
      if (!p.ok || !(Number(p.letters) || Number(p.again))) { setMsg(txt(p.why) || (Number(p.busy) ? `${Number(p.busy)} job(s) are already waiting for their letters` : "no job needs letters")); return; }
      if (!confirm(`Restart alt email:\n\n${Number(p.letters)} job(s) get letters now: the general address, VP or Head, HR and the manager, as far as they are found.\n${Number(p.again)} job(s) had no verdict (Models down) or no papers: they are scored and tailored again, then applied; if the form fails they get letters too.\n${Number(p.left)} job(s) are left alone (rejected or skipped by you, closed, or Submit was already pressed).${Number(p.busy) ? `\n${Number(p.busy)} job(s) are already waiting.` : ""}\n\nReal emails go out from your mailbox. Start?`)) return;
      const r = await postJSON("/api/autopilot/alt-email/start", {});
      setMsg(r.ok ? `Started: ${Number(r.letters)} job(s) for letters, ${Number(r.again)} scored again.` : txt(r.why));
      setS(await getJSON(statusUrl()));
    } catch (e) { setMsg(txt(e?.message || e)); }
  };
  // SEND ALL MISSING EMAILS (2026-12-29, mailrun.fill): jobs without letters and jobs with a part of them, in any search, and their people on LinkedIn.
  const missingEmails = async () => {
    try {
      const p = await postJSON("/api/autopilot/alt-email/missing-preview", {});
      const n = (k) => Number(p[k]) || 0;
      if (!p.ok) { setMsg(txt(p.why)); return; }
      const more = `${n("busy") ? `\n${n("busy")} job(s) are already waiting.` : ""}${n("tried") ? `\n${n("tried")} job(s) had this in the last 7 days and nobody else was found.` : ""}${n("again") ? `\n${n("again")} job(s) have no verdict or no papers: use Restart alt email for them.` : ""}${n("left") ? `\n${n("left")} job(s) are left alone (refused by your rules, your own no, or already in talks).` : ""}`;
      if (!(n("new") || n("partly") || n("sent") || n("li"))) { setMsg(`No email is missing.${more.replace(/\n/g, " ")}`); return; }
      if ((n("new") || n("partly") || n("li")) && !confirm(`Send all missing emails:\n\n${n("new")} job(s) have no email yet, also in paused searches: jobs@/info@, VP or Head, HR and manager, as far as they are found.\n${n("partly")} job(s) got only a part: the missing people are looked for again. Nobody gets the same email twice.${s.full ? `\n${n("li")} job(s) have all emails but no LinkedIn person: only looked up, you press Send there.` : ""}${more}\n\nReal emails go out from your mailbox. Forms are not touched. Go on?`)) return;
      const all = n("sent") > 0 && confirm(`${n("sent")} more job(s): the form was already sent or may have been sent, but nobody got an email.\n\nOK = these companies get the emails too.\nCancel = leave them out.`);
      if (!all && !(n("new") || n("partly") || n("li"))) return;
      const r = await postJSON(`/api/autopilot/alt-email/missing-start${all ? "-all" : ""}`, {});
      setMsg(r.ok ? `Started: ${Number(r.letters) || 0} job(s) get emails${Number(r.li) ? `, ${Number(r.li)} are looked up on LinkedIn` : ""}. One after another, you see each one here.` : txt(r.why));
      setS(await getJSON(statusUrl()));
    } catch (e) { setMsg(txt(e?.message || e)); }
  };
  const stopAltEmail = async () => {
    try { const r = await postJSON("/api/autopilot/alt-email/stop", {}); setMsg(`Stopped: ${Number(r.stopped)} job(s) get no letters.`); setS(await getJSON(statusUrl())); }
    catch (e) { setMsg(txt(e?.message || e)); }
  };
  const ticks = async () => {
    try { const r = await postJSON("/api/autopilot/ticks", {}); const n = Number(r.queued) || 0;
      setMsg(n ? `${n} application(s) open one after another in the live browser. Only tick each captcha; Electronic submits and opens the next.` : "nothing is waiting for a captcha tick");
      setS(await getJSON(statusUrl()));
    } catch (e) { setMsg(txt(e?.message || e)); }
  };
  const skip = async (id) => { try { await postJSON(`/api/autopilot/item/${encodeURIComponent(txt(id))}/skip`, {}); setMsg("skipping - the worker moves to the next job within ~20 s"); setS(await getJSON(statusUrl())); } catch (e) { setMsg(txt(e?.message || e)); } };
  // THE REPAIR (2026-12-19): re-score the undecided, re-tailor every unsent job in place, send NOTHING until he says so.
  const repair = async () => {
    try {
      const p = await postJSON("/api/autopilot/repair?dry_run=true", {});
      if (!(Number(p.retailor) || Number(p.requalify))) { setMsg(txt(p.why || "nothing to repair")); return; }
      if (!confirm(`Repair: re-score and re-tailor ${Number(p.retailor)} unsent job(s) that already have documents, and re-score ${Number(p.requalify)} job(s) with no verdict (Models disagree / unavailable).`
        + (Number(p.maybe_sent) ? `\n\n${Number(p.maybe_sent)} job(s) whose Submit was clicked but never confirmed are left alone - they may already be with the employer.` : "")
        + (Number(p.from_pipeline) ? `\n\n${Number(p.from_pipeline)} of them are Pipeline cards you tailored on the Tailor page.` : "")
        + (Number(p.no_link) ? `\n${Number(p.no_link)} Pipeline card(s) have no posting link and cannot be re-tailored automatically.` : "")
        + `\n\nNothing is sent until you press "Send the repaired ones".`)) return;
      const r = await postJSON("/api/autopilot/repair", {});
      setMsg(r.campaign ? `Repair started: ${Number(r.retailor)} to re-tailor, ${Number(r.requalify)} to re-score. Nothing is sent until you press Send.` : txt(r.why || "nothing to repair"));
      setS(await getJSON(statusUrl()));
    } catch (e) { setMsg(txt(e?.message || e)); }
  };
  // HIS "LOW PAY REJECT" (2026-12-20, his account only): consultant roles, Eastern Europe, LATAM, a stated
  // salary under 120k EUR/USD -> "Low pay"; clearly hybrid -> "Hybrid". Previewed, then confirmed.
  const lowPay = async () => {
    try {
      const p = await postJSON("/api/autopilot/lowpay?dry_run=true", {});
      const ex = (p.examples || []).slice(0, 6).map((e) => `- ${txt(e.title)}: ${txt(e.why)}`).join("\n");
      if (!(Number(p.rejected) || Number(p.cards) || Number(p.rescore))) { setMsg("Low Pay Reject: nothing to reject or re-score"); return; }
      if (!confirm(`Low Pay Reject:\n${Number(p.low_pay)} rejected as LOW PAY, ${Number(p.hybrid)} as HYBRID, ${Number(p.technical) || 0} as TOO TECHNICAL, ${Number(p.language) || 0} in a LANGUAGE you do not speak, ${Number(p.learned) || 0} as LIKE A JOB YOU REJECTED`
        + ` (${Number(p.cards)} of them Pipeline cards from the Tailor page).\n`
        + `${Number(p.rescore)} job(s) whose posting was never read are re-scored with the same rules (nothing is sent).`
        + (ex ? `\n\nFor example:\n${ex}` : ""))) return;
      const r = await postJSON("/api/autopilot/lowpay", {});
      setMsg(`Low Pay Reject: ${Number(r.low_pay)} low pay, ${Number(r.hybrid)} hybrid, ${Number(r.technical) || 0} too technical, ${Number(r.language) || 0} in a language you do not speak, ${Number(r.learned) || 0} like a job you rejected; ${Number(r.rescore)} re-scored.`);
      setS(await getJSON(statusUrl()));
    } catch (e) { setMsg(txt(e?.message || e)); }
  };
  const act = async (cid, a) => { try { await postJSON(`/api/autopilot/campaign/${encodeURIComponent(cid)}/${a}`, {}); setS(await getJSON(statusUrl())); } catch (e) { setMsg(txt(e?.message || e)); } };
  // AUTOMATIC SENDING (2026-12-25): one explicit yes, kept on the server with its time; one click takes it back.
  const auto = s.auto_send || {};
  const toggleAuto = async () => {
    try {
      if (!auto.on && !confirm(`${txt(auto.words)}\n\nYou can switch it off at any time. Agree?`)) return;
      const r = await postJSON("/api/autopilot/consent", auto.on ? { action: "off" } : { action: "on", confirm: "yes" });
      setMsg(r.on ? `Automatic sending is on since ${txt(r.since)}.` : "Automatic sending is off. Repaired applications wait for your Send again.");
      setS(await getJSON(statusUrl()));
    } catch (e) { setMsg(txt(e?.message || e)); }
  };
  const worker = (s.workers || [])[0];
  const camp = (s.campaigns || [])[0];
  const cnt = (camp && camp.counts) || {};
  const done = ["applied", "rejected", "hold", "needs_human", "failed"].reduce((a, k) => a + (Number(cnt[k]) || 0), 0);
  // SCREEN FIRST: every job is scored before any is applied to - "scored" counts both outcomes of stage one
  const scored = done + (Number(cnt.qualified) || 0);
  const total = camp ? Number(camp.total) || 0 : 0;
  const pct = total ? Math.round((100 * done) / total) : 0;
  const events = [...(s.events || [])].reverse();
  const liveText = () => events.map((e) => `${new Date(Number(e.ts) * 1000).toLocaleTimeString()}  ${txt(e.line)}`).join("\n");
  const saveText = (body, name) => {
    const url = URL.createObjectURL(new Blob([body + "\n"], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url; a.download = `${name}-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, "")}.log`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  };
  return (
    <>
      {showLessons && <Lessons />}
      <div className="row" style={{ gap: 10, flexWrap: "wrap", alignItems: "center", margin: "8px 0 14px" }}>
        {sourcesButton}
        <button className="btn sm" disabled={!runId || !(Number(count) > 0)} onClick={start}
          title={runId ? "" : "run a search first"}>Start Qualifying &amp; Applying{Number(count) > 0 ? ` (${Number(count)} jobs)` : ""}</button>
        <a className="btn sm ghost" href="/novnc/live" target="_blank" rel="noopener noreferrer">NoVNC Live Browser</a>
        {(s.main || (s.full && txt((s.pool || {}).mode) === "slot")) && <RestartTwin own={!!s.main} />}
        {camp && <button className="btn sm ghost" onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"} applying progress</button>}
        {s && s.full && <button className="btn sm ghost" onClick={lowPay}
          title={!s.main ? "rejects what you said no to in your profile: languages you do not speak, places, a stated salary below your lowest one, hybrid jobs. The same rules run on every job Electronic scores." : "consultant roles, Eastern Europe, LATAM and any stated salary under 120k EUR/USD -> rejected as Low pay; clearly hybrid jobs -> rejected as Hybrid. The same rules now run on every job Electronic scores."}>{s.main ? "Low Pay Reject" : "Reject by my rules"}</button>}
        <button className="btn sm ghost" onClick={repair} title="every unsent job whose documents are older than the header fix is re-scored and re-tailored in place; every 'Models disagree / unavailable' job is re-scored. Nothing is sent until you press Send.">Repair: re-score + re-tailor unsent jobs</button>
        {(s.full || s.letters) && <button className="btn sm" onClick={missingEmails}
          title="every job without emails and every job where only jobs@/info@ or some of the people got one, also in paused searches. The people are looked up for LinkedIn too. First the numbers, then your yes.">Send all missing emails</button>}
        {(s.full || s.letters) && <button className="btn sm ghost" onClick={altEmail}
          title="letters to jobs@ or info@, email2VP or email2Head, email2HR and email2Manager for every job on failed and on hold, and for every job whose company got only the general mail. Jobs without a verdict (Models down) are scored again first.">Restart alt email</button>}
        {s.main && <a className="btn sm ghost" href="/api/autopilot/logs/people" download title="every search for the people a letter goes to: which model, what it asked, what it found, what was proven or refused, and why somebody is missing">⬇ Email search log</a>}
        {(s.full || s.letters) && (Number((s.mail_run || {}).left) > 0 || Number((s.mail_run || {}).li) > 0) && <button className="btn sm ghost" onClick={stopAltEmail}>Stop the letters</button>}
        <button className="btn sm ghost" onClick={() => setShowLessons(!showLessons)}
          title="every job you reject WITH a reason teaches Electronic: a skill you say you do not have is rejected by code next time, and the scoring models read your reasons">{showLessons ? "Hide" : "What Electronic learned"}</button>
        <button className="btn sm ghost" onClick={rescore} title="re-judge every job an older qualifier rejected - each gets the current rules and a plain one-line reason (your Skips stay skipped)">Re-score old rejections</button>
        {/* THE STANDBY POOL (2026-12-13): another user's search runs on a sleeping Chrome slot, wiped
            when they pause, stop or log out. The home bridge, the route and the logs below are HIS. */}
        {!s.main && (() => { const p = s.pool || {}; const m = txt(p.mode);
          return <span className="page-sub" style={{ margin: 0 }}>
            browser: {m === "slot" && txt(p.state) !== "active" && Number(p.starting_s) > 300
              ? <b style={{ color: "#c0392b" }}>your private browser ({txt(p.slot)}) has been starting for {Math.round(Number(p.starting_s) / 60)} min - that is a fault on our side, not yours; the administrator sees it on the Users page</b>
              : m === "slot" ? <b style={{ color: "#16a34a" }}>your private browser ({txt(p.slot)}) is {txt(p.state) === "active" ? "working" : "starting"}</b>
              : m === "waiting" ? <b style={{ color: "#b45309" }}>all {Number(p.slots) || 0} browsers are busy - you are number {Number(p.position) || 0} in the queue</b>
              : "none yet - press Start to get one"} · everything in it is deleted when you pause, stop or log out
          </span>; })()}
        {s.mailbox && <span className="page-sub" style={{ margin: 0 }}>emails from: {txt(s.mailbox.off) ? <b style={{ color: "#b45309" }}>{txt(s.mailbox.box) || "nobody"} · off: {txt(s.mailbox.off)} <a href="/connections">open</a></b> : <b style={{ color: "#16a34a" }}>{txt(s.mailbox.box)}</b>}</span>}
        {s.full && <span className="page-sub" style={{ margin: 0 }} title={txt((s.home || {}).why)}>
          home bridge: {(() => { const h = s.home || {}; const st = txt(h.state);
            return st === "on" ? <b style={{ color: "#16a34a" }}>active · exit IP {txt(h.ip)}</b>
              : st === "off" ? "not configured"
              : <b style={{ color: "#c0392b" }}>{st === "not_home" ? "up, but NOT leaving through your PC" : st === "down" ? "down" : "unknown"}</b>; })()}
        </span>}
        {s.full && <label className="page-sub" style={{ margin: 0 }} title="which address the job sites see">
          sites see:{" "}
          <select value={txt(s.route) || "auto"} onChange={(e) => setRoute(e.target.value)}>
            <option value="auto">server IP (Germany) - home IP only if a site blocks it</option>
            <option value="home">{s.main ? "my" : "the"} home IP (Tailscale) for every site</option>
            <option value="server">server IP (Germany) only - never {s.main ? "my" : "the home"} PC</option>
          </select>
        </label>}
        <span className="page-sub" style={{ margin: 0 }}>worker: {worker ? (worker.alive ? `alive (${txt(worker.note) || "idle"})` : `silent for ${Number(worker.seen_s)}s`) : "never seen"}</span>
      </div>
      {s.main && <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center", margin: "0 0 14px" }}>
        <span className="page-sub" style={{ margin: 0 }}>Download logs:</span>
        {AP_LOGS.map(([k, label, hint]) => (
          <a key={k} className="btn sm ghost" href={`/api/autopilot/logs/${k}`} download title={hint}>{label}</a>))}
      </div>}
      {!s.main && <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center", margin: "0 0 14px" }}>
        <span className="page-sub" style={{ margin: 0 }}>Download logs:</span>
        {(s.full ? MEMBER_LOGS : USER_LOGS).map(([k, label, hint]) => (
          <a key={k} className="btn sm ghost" href={`/api/autopilot/logs/${k}`} download title={hint}>{label}</a>))}
      </div>}
      {needProfile && (
        <div className="banner profile-banner">
          🤖 {needProfile}{" "}
          <button className="btn sm" type="button" onClick={() => openElectronic("profile")}>Set up my profile with Electronic</button>
        </div>
      )}
      {msg && <p className="page-sub">{msg}</p>}
      {s.idle && txt(s.idle.text) && <div className="banner">{txt(s.idle.text)}{" "}
        {txt(s.idle.search) && <button className="btn sm" type="button" onClick={() => act(txt(s.idle.search), "resume")} title="emails and forms of this search go on">Resume &quot;{txt(s.idle.name)}&quot;</button>}
      </div>}
      {(s.full || s.letters) && s.mail_run && (Number(s.mail_run.left) > 0 || Number(s.mail_run.done) > 0) && <p className="page-sub">
        Alt email run: <b>{Number(s.mail_run.left)} job(s) left</b>, letters sent for {Number(s.mail_run.sent)}, nothing sent for {Number(s.mail_run.nothing)} (open the job to see why){Number(s.mail_run.stopped) > 0 ? `, ${Number(s.mail_run.stopped)} stopped by you` : ""}{Number(s.mail_run.held) > 0 ? `, ${Number(s.mail_run.held)} wait in a search that is not running` : ""}{Number(s.mail_run.li) > 0 ? `, ${Number(s.mail_run.li)} looked up on LinkedIn` : ""}
        {txt(s.mail_run.now) ? ` · now: ${txt(s.mail_run.now)}` : ""}{txt(s.mail_run.waits) ? <b style={{ color: "#b45309" }}> · waiting: {txt(s.mail_run.waits)}</b> : null}</p>}
      {open && camp && (
        <div className="card" style={{ marginBottom: 14 }}>
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
            <b>Applying: {txt(camp.query) || "search"} <span className="tag">{txt(camp.state)}</span>{active ? " · working" : ""}</b>
            <span className="page-sub" style={{ margin: 0 }}>{pct}% · scored {scored} of {total} · waiting to apply {Number(cnt.qualified) || 0} · {done} of {total} finished · applied {Number(cnt.applied) || 0} · rejected {Number(cnt.rejected) || 0} · on hold {Number(cnt.hold) || 0} · needs you {Number(cnt.needs_human) || 0} · failed {Number(cnt.failed) || 0}</span>
          </div>
          {/* WHY 139 OF 294 (2026-12-28): where every found job went */}
          {camp.found && <p className="page-sub" style={{ margin: "4px 0" }}><b>{Number(camp.found.all) || 0} found</b>: {Number(camp.found.new) || 0} new, {Number(camp.found.again) || 0} tried again,
            {" "}{Number(camp.found.carried) || 0} moved here from an older search, {Number(camp.found.done) || 0} already done in an earlier search{Number(camp.found.no_link) > 0 ? `, ${Number(camp.found.no_link)} without a link` : ""}{Number(camp.found.same) > 0 ? ` · ${Number(camp.found.same)} are the same job posted twice` : ""}</p>}
          <div className="bar"><div className="bar-fill" style={{ width: `${pct}%` }} /></div>
          {/* THE BASELINE OF THIS SEARCH (2026-12-13, his order): his own resume and cover letter; every
              document of this search is tailored FROM them. Also asked on Telegram when the search starts. */}
          <div className="row" style={{ gap: 10, flexWrap: "wrap", alignItems: "center", margin: "8px 0" }}>
            <span className="page-sub" style={{ margin: 0 }}>Baseline for this search:</span>
            {[["resume", "resume"], ["cover", "cover letter"]].map(([k, label]) => {
              const b = (camp.baseline || {})[k];
              return (
                <label key={k} className="page-sub" style={{ margin: 0 }} title={`every ${label} of this search is tailored from this file`}>
                  {label}: {b ? <b style={{ color: "#16a34a" }}>{txt(b.name)}</b> : <b style={{ color: "#c0392b" }}>none - using your profile</b>}{" "}
                  <input type="file" accept=".pdf,.docx,.doc,.txt,.md" style={{ fontSize: 11 }}
                    onChange={(e) => uploadBaseline(camp.id, k, e.target.files && e.target.files[0])} />
                </label>);
            })}
          </div>
          <div className="row" style={{ gap: 8, margin: "8px 0" }}>
            {camp.state === "active" ? <button className="btn sm ghost" onClick={() => act(camp.id, "pause")}>Pause</button>
              : camp.state === "paused" ? <button className="btn sm ghost" onClick={() => act(camp.id, "resume")}>Resume</button> : null}
            {camp.state !== "stopped" && <button className="btn sm ghost" onClick={() => act(camp.id, "stop")}>Stop</button>}
            {s.full && camp.state === "active" && <button className="btn sm" title="opens every application that waits only for your captcha tick, one after another, in the live browser"
              onClick={ticks}>Tick the captchas now</button>}
            {camp.parked && <button className="btn sm" title="the re-tailored documents are on their Pipeline cards - send them now, best score first"
              onClick={() => { if (confirm("Send the repaired applications now?")) act(camp.id, "send"); }}>Send the repaired ones</button>}
            {s.auto_send && <button className={`btn sm ${auto.on ? "" : "ghost"}`} aria-pressed={!!auto.on} title={txt(auto.words)} onClick={toggleAuto}>
              Automatic sending: {auto.on ? `on since ${new Date(Number(auto.ts) * 1000).toLocaleDateString()}` : "off"}</button>}
            {(camp.working || []).map((w) => <span key={txt(w.id)} className="page-sub" style={{ margin: 0 }}>now: {txt(w.title)} - {txt(w.company)} ({txt(w.stage) || "starting"}) <button className="btn sm ghost" title="stop this job now and move to the next one" onClick={() => skip(w.id)}>Skip</button></span>)}
          </div>
          <div className="row" style={{ gap: 6, flexWrap: "wrap", margin: "6px 0" }}>
            <span className="page-sub" style={{ margin: 0 }}>Live window:</span>
            {/* EVERY LOG IS BOTH: shown in the window AND downloadable as a FILE (2026-12-12, his words: "I need
                files for better trouble shooting"). The label shows it live; the arrow beside it downloads the whole file. */}
            {[["live", "Live events"], ...(s.main ? AP_LOGS : s.full ? MEMBER_LOGS : USER_LOGS).map(([k, label]) => [k, label])].map(([k, label]) => (
              <span key={k} style={{ display: "inline-flex", gap: 2 }}>
                <button className={`btn sm ${view === k ? "" : "ghost"}`} onClick={() => setView(k)} title={`show the ${label} log in the window`}>{label}</button>
                {k === "live"
                  ? <button className="btn sm ghost" title="download the live events as a file" onClick={() => saveText(liveText(), "electronic-live-events")}>⬇</button>
                  : <a className="btn sm ghost" href={`/api/autopilot/logs/${k}`} download title={`download the whole ${label} log as a file`}>⬇</a>}
              </span>))}
          </div>
          <pre ref={logRef} style={{ background: "#0b1020", color: "#d7e3ff", padding: 12, borderRadius: 8, maxHeight: 640, minHeight: 240, resize: "vertical",
            overflow: "auto", fontSize: 12, lineHeight: 1.45, whiteSpace: "pre-wrap", wordBreak: "break-word", margin: 0 }}>
            {view === "live"
              ? liveText()
              : txt(viewText)}</pre>
          <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center", margin: "10px 0 4px" }}>
            <span className="page-sub" style={{ margin: 0 }}>Results:</span>
            {[["", "all"], ["qualified", "qualified, waiting"], ["applied", "applied"], ["needs_human", "needs you"], ["hold", "on hold"], ["failed", "failed"], ["rejected", "rejected"], ...(s.full ? [["alt_email", "alt email sent"]] : [])].map(([k, label]) => (
              <button key={k || "all"} className={`btn sm ${filter === k ? "" : "ghost"}`} onClick={() => { setFilter(k); setPage(0); }}>
                {label}{k ? ` (${Number((s.recent_counts || {})[k]) || 0})` : ""}</button>))}
            {/* TWO TRACKS (2026-12-18): contracts are scored on their own rubric and bar - see them apart */}
            <span className="page-sub" style={{ margin: "0 0 0 8px" }}>Track:</span>
            {[["", "both"], ["contract", "contracts"], ["permanent", "permanent"]].map(([k, label]) => (
              <button key={k || "both"} className={`btn sm ${track === k ? "" : "ghost"}`} onClick={() => { setTrack(k); setPage(0); }}
                title={k === "contract" ? "contract, freelance, interim, fixed-term and contract-to-hire jobs, scored on the contract rubric" : ""}>
                {label}{k ? ` (${Number((s.track_counts || {})[k]) || 0})` : ""}</button>))}
            <span style={{ flex: 1 }} />
            <button className="btn sm ghost" disabled={!(Number(s.recent_page) > 0)} onClick={() => setPage(Math.max(0, page - 1))}>← Prev</button>
            <span className="page-sub" style={{ margin: 0 }}>page {Number(s.recent_page || 0) + 1} / {Number(s.recent_pages) || 1} · {Number(s.recent_total) || 0} job(s)</span>
            <button className="btn sm ghost" disabled={!(Number(s.recent_page || 0) + 1 < Number(s.recent_pages || 1))} onClick={() => setPage(page + 1)}>Next →</button>
          </div>
          {openItem ? <JobDetail id={openItem} onBack={closeJob} /> : (s.recent || []).length > 0 && (
            <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse", marginTop: 8 }}>
              <thead><tr style={{ textAlign: "left" }}><th>Job</th><th title="did the job qualify for you, and the reason in two words">Fit</th>
                <th title="what happened when we applied, in two words">Result</th></tr></thead>
              <tbody>{s.recent.map((r) => {
                const f = r.fit || {}, res = r.result || {};
                return (
                <tr key={txt(r.id)} style={{ borderTop: "1px solid #e2e8f0" }}>
                  <td><a href={/^https?:\/\//.test(txt(r.url)) ? txt(r.url) : "#"} target="_blank" rel="noopener noreferrer">{txt(r.title)}</a> - {txt(r.company)}
                    {txt(f.track) === "contract" || txt(f.region) ? <span className="tag" title={txt(f.region) ? "a North American job: scored as remote B2B work from Germany through CyberGod LLC" : "scored on the contract track"} style={{ marginLeft: 6 }}>{txt(f.label) || "Contract"}</span> : null}
                    {r.alt_email ? <Mails list={r.alt_email.mails} /> : txt(r.mail_no) ? <span className="tag" style={{ marginLeft: 6, color: "#64748b" }} title={txt(r.mail_no)}>no email: {txt(r.mail_no).slice(0, 70)}</span> : null}</td>
                  <td style={{ whiteSpace: "nowrap" }}><Label color={fitColor(f)} word={txt(f.short) || "-"}
                    tip={txt(f.why)} onClick={() => openJob(r.id)} /></td>
                  <td style={{ whiteSpace: "nowrap" }}><Label color={resColor(res, r.state)} word={txt(res.short) || "-"}
                    tip={txt(res.why)} onClick={() => openJob(r.id)} /></td></tr>);
              })}</tbody>
            </table>)}
        </div>)}
    </>
  );
}

const FIT_COLOR = { qualified: "#0d9488", rejected: "#64748b", hold: "#b45309" };
// HIS verdict (2026-12-14: "reclassify them as rejected"): a job HE rejected is red and says why, never the grey
// 'Not applied' of a model's no - so the list shows at a glance which rejections were his and for what reason.
const BY_HIM = "#b91c1c";
const fitColor = (f) => (txt(f.by) === "him" ? BY_HIM : FIT_COLOR[txt(f.verdict)]);
const resColor = (res, state) => (txt(res.tone) === "bad" ? BY_HIM : txt(res.tone) === "warn" ? "#b45309" : AP_STATE[txt(state)]);

function Label({ color, word, tip, onClick }) {
  return (
    <button type="button" className="tag" title={tip ? tip + " - click for the details" : "click for the details"} onClick={onClick}
      style={{ color: "#fff", background: color || "#94a3b8", border: 0, cursor: "pointer" }}>{word}</button>);
}

// EVERY MAIL OF A JOB (26 Dec 2026): jobs@, info@, email2VP or email2Head, email2HR, email2Manager. Green = Gmail took it, red = it came back, grey = nobody was written to.
const MAIL_STATE = { yours: ["#b45309", "written, you press Send"], sent: ["#0d9488", "sent"], bounced: ["#b91c1c", "came back"], failed: ["#b91c1c", "not sent"], unknown: ["#b45309", "not known if sent"], sending: ["#b45309", "not known if sent"], waiting: ["#b45309", "next spelling"], skipped: ["#64748b", "not sent"], nobody: ["#64748b", "nobody found"] };
function Mails({ list, full }) {
  return (<span style={{ display: full ? "block" : "inline" }}>
    {(Array.isArray(list) ? list : []).map((m, i) => { const [color, word] = txt(m.why).startsWith("had a letter from you") ? ["#b45309", "goes out when their week is over"] : MAIL_STATE[txt(m.state)] || ["#64748b", txt(m.state)]; return (
      <span key={i} className="tag" style={{ marginLeft: full ? 0 : 6, marginRight: full ? 6 : 0, color, display: full ? "inline-block" : undefined }}
        title={[txt(m.name), txt(m.to), txt(m.why)].filter(Boolean).join(" · ")}>{txt(m.label)}: {word}{full && (m.name || m.to) ? ` · ${[txt(m.name), txt(m.to)].filter(Boolean).join(" · ")}` : ""}</span>); })}
  </span>);
}

// "I SEND IT MYSELF" (29 Dec 2026, mailconnect.py): the letter opens in the person's own mail program. A browser may not attach files by itself, so the two papers are downloaded here.
function SendMyself({ d, m }) {
  const [done, setDone] = useState("");
  const names = (m.files || []).map((f) => txt(f).replace(/ \(\d+ kB\)$/, ""));
  const sent = async () => {
    try { const r = await postJSON("/api/mail/i-sent-it", { item: txt(d.id), to: txt(m.to) }); setDone(r && r.ok ? "marked as sent" : txt(r && r.detail) || "not saved"); }
    catch (e) { setDone(txt(e && e.message) || "not saved"); }
  };
  return (<div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center", margin: "6px 0" }}>
    {names.map((f) => <a key={f} className="btn sm ghost" download href={"/api/electronic/artifacts/" + encodeURIComponent(txt(d.job_id)) + "/" + encodeURIComponent(f)}>1. Download {f.startsWith("cover") ? "cover letter" : "resume"}</a>)}
    <a className="btn sm" href={`mailto:${encodeURIComponent(txt(m.to)).replace(/%40/g, "@").replace(/%2C%20/g, ",")}?subject=${encodeURIComponent(txt(m.subject))}&body=${encodeURIComponent(txt(m.body).replace(/\r?\n/g, "\r\n"))}`}>2. Open in my email, attach both, press Send</a>
    {done ? <b>{done}</b> : <button className="btn sm ghost" onClick={sent}>3. I sent it</button>}
  </div>);
}

// WHAT WAS REALLY SENT (2026-12-27, his order): every mail of this job with its address, time, papers and text, and who got none and why.
function Letters({ d }) {
  const list = Array.isArray(d.letters) ? d.letters : [];
  const none = (Array.isArray(d.mails) ? d.mails : []).filter((m) => ["nobody", "skipped"].includes(txt(m.state)));
  const run = d.mail_run || {};
  return (<div>
    <h4 style={{ margin: "14px 0 4px" }}>Emails sent for this job ({list.filter((m) => txt(m.state) === "sent").length})</h4>
    {txt(run.state) === "waiting" && <div className="page-sub">This job waits for its letters.</div>}
    {txt(run.state) === "running" && <div className="page-sub">The company and its people are being looked up right now.</div>}
    {txt(run.state) === "done" && !["sent", "written, you press Send"].includes(txt(run.result)) && <div className="page-sub">Last letters run: nothing new went out: {txt(run.result)}</div>}
    {list.length === 0 && <div className="page-sub">No email went out for this job.</div>}
    {list.map((m, i) => { const [color, word] = MAIL_STATE[txt(m.state)] || ["#64748b", txt(m.state)]; return (
      <details key={i} open={txt(m.state) === "yours"} style={{ borderTop: "1px solid #e2e8f0", padding: "6px 0" }}>
        <summary><b>{txt(m.label)}</b> · {txt(m.name) ? `${txt(m.name)} · ` : ""}{txt(m.to)} · <b style={{ color }}>{word}</b>{txt(m.back) && txt(m.state) !== "bounced" ? <span style={{ color: "#b91c1c" }}> · came back: {txt(m.back)}</span> : null} · {m.ts ? new Date(Number(m.ts) * 1000).toLocaleString() : ""}</summary>
        {txt(m.subject) && <div><b>Subject:</b> {txt(m.subject)}</div>}
        {(m.files || []).length > 0 && <div><b>Attached:</b> {m.files.map(txt).join(", ")}</div>}
        {txt(m.why) && <div className="page-sub">{txt(m.why)}</div>}
        {txt(m.state) === "yours" && <SendMyself d={d} m={m} />}
        {txt(m.body) && <pre style={{ whiteSpace: "pre-wrap", fontSize: 12, border: "1px solid #e2e8f0", borderRadius: 8, padding: 10, margin: "6px 0" }}>{txt(m.body)}</pre>}
        {/^https:\/\/mail\.google\.com\//.test(txt(m.link)) && <a href={txt(m.link)} target="_blank" rel="noopener noreferrer">open it in Gmail</a>}
      </details>); })}
    {none.map((m, i) => <div key={"n" + i} className="page-sub">{txt(m.label)}: not sent{txt(m.name) ? ` to ${txt(m.name)}` : ""}, {txt(m.why) || "nobody was found"}</div>)}
  </div>);
}

// ONE JOB, IN FULL: what the two words stand for - each model's vote, the rule, and the job's own log
function JobDetail({ id, onBack }) {
  const [d, setD] = useState(null);
  const [hmsg, setHmsg] = useState("");
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let gone = false;
    getJSON("/api/autopilot/item/" + encodeURIComponent(id)).then((x) => { if (!gone) setD(x); })
      .catch((e) => { if (!gone) setD({ known: false, error: txt(e && e.message) }); });
    return () => { gone = true; };
  }, [id, tick]);
  // while a hand-off runs the screen follows it (every 10 s) so his buttons match what the worker does
  useEffect(() => {
    if (!d || !d.handoff) return undefined;
    const t = setInterval(() => setTick((n) => n + 1), 10000);
    return () => clearInterval(t);
  }, [d && d.handoff]);
  // FINISH IT YOURSELF (2026-12-13): the worker refills this job in the live browser, never presses Submit,
  // leaves it open and waits for HIS 'I submitted it' / 'Give up'.
  const handoff = async (what) => {
    try {
      const r = await postJSON("/api/autopilot/item/" + encodeURIComponent(id) + "/handoff" + (what ? "/" + what : ""), {});
      setHmsg(r.ok ? (what === "submitted" ? "Recorded: you submitted it. It turns green when the employer's email arrives."
        : what === "gave_up" ? "Stopped: the worker lets go of it within 20 s and moves on."
        : "")          // the line above (handoff_note) says when it opens, and why not yet
        : txt(r.why || r.detail || "refused"));
      setTick((n) => n + 1);
    } catch (e) { setHmsg(txt(e && e.message)); }
  };
  // YOU APPLIED IT YOURSELF (2026-12-14): the only way out of a stuck hand-off used to be the
  // live-browser buttons, which vanish once the wait stops. This records the truth from any state.
  const [rejOpen, setRejOpen] = useState(false);
  const [rejWhy, setRejWhy] = useState("");
  const appliedMyself = async () => {
    try {
      const r = await postJSON("/api/autopilot/item/" + encodeURIComponent(id) + "/applied", {});
      setHmsg(r.ok ? "Marked APPLIED (by you). It is in your Pipeline as Applied; it turns Confirmed when the employer's email arrives."
        : txt(r.why || r.detail || "refused"));
      setTick((n) => n + 1);
    } catch (e) { setHmsg(txt(e && e.message)); }
  };
  // HE REJECTED IT HIMSELF (2026-12-17): with HIS reason, on any job - also one already sent (the employer said no).
  // Its Pipeline card moves to Rejected with the same reason. Nothing changes until he confirms.
  const rejectMyself = async () => {
    try {
      const r = await postJSON("/api/autopilot/item/" + encodeURIComponent(id) + "/reject", { reason: rejWhy.trim() });
      setHmsg(r.ok ? "Marked REJECTED (by you)" + (rejWhy.trim() ? ": " + rejWhy.trim() : "") + (r.pipeline ? ". Its Pipeline card is in Rejected too." : ".")
        : txt(r.why || r.detail || "refused"));
      if (r.ok) { setRejOpen(false); setRejWhy(""); }
      setTick((n) => n + 1);
    } catch (e) { setHmsg(txt(e && e.message)); }
  };
  // SEND ALT EMAILS (2026-12-28, his order): this one job is next for its letters, before every form
  const [ctryOpen, setCtryOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const altEmails = async () => {
    if (!confirm(`Send alt emails for ${txt(d.title)} - ${txt(d.company)}?\n\nReal emails go out from your mailbox: the general address, VP or Head, HR and the manager, as far as they are found.`)) return;
    setBusy(true);
    try {
      const r = await postJSON("/api/autopilot/item/" + encodeURIComponent(id) + "/letters", {});
      setHmsg(r.ok ? "Alt emails: this job is next. " + (txt(r.why) ? "Waiting: " + txt(r.why) : "Every letter shows up below, usually within a few minutes.") : txt(r.why || r.detail || "refused"));
      setTick((n) => n + 1);
    } catch (e) { setHmsg(txt(e && e.message)); }
    setBusy(false);
  };
  // WRONG COUNTRY RESUME (2026-12-28, his order): he names the country, it is learned, both documents are written again
  const rightCountry = async (c) => {
    setBusy(true);
    try {
      const r = await postJSON("/api/autopilot/item/" + encodeURIComponent(id) + "/country", { country: c });
      setHmsg(txt(r.ok ? r.note : (r.why || r.detail || "refused")));
      if (r.ok) setCtryOpen(false);
      setTick((n) => n + 1);
    } catch (e) { setHmsg(txt(e && e.message)); }
    setBusy(false);
  };
  if (!d) return <div className="card" style={{ marginTop: 8 }}>loading the job…</div>;
  if (!d.known) return (
    <div className="card" style={{ marginTop: 8 }}>
      <button className="btn sm ghost" onClick={onBack}>← Back to results</button>
      <p>Electronic is not working on this job (or it was removed). {txt(d.error)}</p></div>);
  const f = d.fit || {}, res = d.result || {};
  const when = (t) => (t ? new Date(Number(t) * 1000).toLocaleString() : "");
  return (
    <div className="card" style={{ marginTop: 8, fontSize: 13 }}>
      <button className="btn sm ghost" onClick={onBack}>← Back to results</button>
      <h3 style={{ margin: "10px 0 4px" }}>
        <a href={/^https?:\/\//.test(txt(d.url)) ? txt(d.url) : "#"} target="_blank" rel="noopener noreferrer">{txt(d.title)}</a> - {txt(d.company)}</h3>
      <div className="page-sub" style={{ margin: 0 }}>state {txt(d.state)}{d.stage ? ` · stage ${txt(d.stage)}` : ""} · attempts {txt(d.attempts)}
        {d.improve ? ` · improvement rounds ${txt(d.improve)}` : ""} · last change {when(d.updated)}</div>
      <h4 style={{ margin: "14px 0 4px" }}>Fit: <Label color={fitColor(f)} word={txt(f.short) || "not scored yet"} /></h4>
      <div>{txt(f.why) || "not scored yet"}</div>
      {d.rule ? <div className="page-sub" style={{ margin: "4px 0" }}>rule: {txt(d.rule)}</div> : null}
      {(d.votes || []).length > 0 && (
        <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse", marginTop: 6 }}>
          <thead><tr style={{ textAlign: "left" }}><th>Model</th><th>Score</th><th>Its reason</th></tr></thead>
          <tbody>{d.votes.map((v, i) => (
            <tr key={i} style={{ borderTop: "1px solid #e2e8f0" }}><td>{txt(v.model)}</td><td>{txt(v.score)}</td><td>{txt(v.why)}</td></tr>))}</tbody>
        </table>)}
      <h4 style={{ margin: "14px 0 4px" }}>Result: <Label color={resColor(res, d.state)} word={txt(res.short) || "-"} /></h4>
      {(d.mails || []).length > 0 && <div style={{ margin: "4px 0 8px" }}><Mails list={d.mails} full /></div>}
      <div>{txt(res.why) || txt(d.why) || "-"}</div>
      <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center", margin: "12px 0 4px" }}>
        {/* THE REAL HAND-OFF STATE (2026-12-14: it said 'Queued: the live browser refills it next' while the worker
            had been waiting on it for 10 minutes, and nothing could stop it). The server reads it from the item. */}
        {d.handoff
          ? <>
              <b>{txt(d.handoff_state) === "waiting" ? "Filled in the live browser and waiting for you:"
                : txt(d.handoff_state) === "refilling" ? "Being filled in the live browser right now:"
                : txt(d.handoff_state) === "ended" ? "Ending the hand-off:" : "Queued for the live browser:"}</b>
              <span className="page-sub" style={{ margin: 0 }}>{txt(d.handoff_note)}</span>
              {(txt(d.handoff_state) === "waiting" || txt(d.handoff_state) === "refilling") &&
                <a className="btn sm" href="/novnc/live" target="_blank" rel="noopener noreferrer">Open the live browser</a>}
              {txt(d.handoff_state) === "waiting" &&
                <button className="btn sm" onClick={() => handoff("submitted")}>I submitted it</button>}
              {txt(d.handoff_state) !== "ended" &&
                <button className="btn sm ghost" title="ends the hand-off now - the worker lets go of the job within 20 s"
                  onClick={() => handoff("gave_up")}>Stop waiting</button>}
            </>
          : txt(d.state) !== "working" && txt(d.state) !== "rejected" &&
              <>
                {txt(d.state) !== "applied" && <button className="btn sm" title="Electronic fills in the whole form, presses Submit and reads the site's answer. You can watch it in the live browser; you are only needed when the site shows a human check"
                  onClick={() => handoff("auto")}>Finish it automatically in the live browser</button>}
                <button className="btn sm ghost" title="the worker opens this job in the live browser, fills in everything we know, does NOT press Submit, and waits for you"
                  onClick={() => handoff("")}>Finish it myself in the live browser</button>
              </>}
        {/* HE APPLIED IT HIMSELF (2026-12-14: the 'I submitted it' button only existed while a hand-off WAITED, so a
            job he finished by hand could never be claimed). Always there until the job is applied. */}
        {txt(d.state) !== "applied" &&
          <button className="btn sm" title="you sent this application yourself - mark it APPLIED and put it in your Pipeline"
            onClick={appliedMyself}>I applied it myself</button>}
        {!(txt(d.state) === "rejected" && txt(d.why).startsWith("Rejected by you")) && !rejOpen &&
          <button className="btn sm ghost" style={{ color: "#c0392b" }} title="you decided against this job (or the employer said no) - asks why, then rejects it here and on your Pipeline"
            onClick={() => setRejOpen(true)}>I rejected it myself</button>}
        <button className="btn sm" disabled={busy} title="looks up the company's people and sends resume and cover letter by email now, for this job only"
          onClick={altEmails}>Send alt emails</button>
        {!ctryOpen && <button className="btn sm ghost" disabled={busy} title="the resume and cover letter were written for the wrong country: choose the right one, both are written again"
          onClick={() => setCtryOpen(true)}>Wrong country resume</button>}
        {/* THE SAME JOB ON THE BOARD (2026-12-25, his order): in every state, also after a rejection */}
        {txt(d.job_id)
          ? <a className="btn sm ghost" href={"/pipeline?job=" + encodeURIComponent(txt(d.job_id))} title="opens this job's card in the Pipeline">Job in Pipeline</a>
          : <span className="page-sub" style={{ margin: 0 }}>no Pipeline card yet (it gets one when its documents are made)</span>}
        {hmsg && <span className="page-sub" style={{ margin: 0 }}>{hmsg}</span>}
      </div>
      {d.country && <div className="page-sub" style={{ margin: "4px 0" }}>Country of this job: <b>{txt(d.country.label)}</b>{txt(d.country.by) === "you" ? " (you chose it)" : ""}
        {txt(d.country.papers) ? ` · resume and cover letter are written for ${txt(d.country.papers)}` : ""}</div>}
      {ctryOpen && (
        <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center", margin: "4px 0 8px" }}>
          <span className="page-sub" style={{ margin: 0 }}>Which country is right?</span>
          {[["US", "USA"], ["CA", "Canada"], ["DE", "Germany (in German)"], ["EU", "Germany / EU (in English)"], ["IL", "Israel"], ["UK", "United Kingdom"]].map(([k, label]) => (
            <button key={k} className="btn sm" disabled={busy} onClick={() => rightCountry(k)}>{label}</button>))}
          <button className="btn sm ghost" onClick={() => setCtryOpen(false)}>Cancel</button>
        </div>)}
      {rejOpen && (
        <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center", margin: "4px 0 8px" }}>
          <span className="page-sub" style={{ margin: 0 }}>Why reject it?</span>
          {["French jobs", "Not my field", "Too junior", "Salary too low", "Location", "The employer rejected me"].map((w) => (
            <button key={w} className={`btn sm ${rejWhy === w ? "" : "ghost"}`} onClick={() => setRejWhy(w)}>{w}</button>))}
          <input placeholder="or write the reason" value={rejWhy} onChange={(e) => setRejWhy(e.target.value)} style={{ minWidth: 200 }} />
          <button className="btn sm" style={{ background: "#c0392b" }} onClick={rejectMyself}>Reject{rejWhy.trim() ? "" : " (no reason)"}</button>
          <button className="btn sm ghost" onClick={() => { setRejOpen(false); setRejWhy(""); }}>Cancel</button>
        </div>)}
      {txt(d.job_id) && <LinkedInPeople jobId={txt(d.job_id)} />}
      <Letters d={d} />
      <h4 style={{ margin: "14px 0 4px" }}>What happened, newest first</h4>
      <pre style={{ background: "#0b1020", color: "#d7e3ff", padding: 10, borderRadius: 8, maxHeight: 360, overflow: "auto",
        fontSize: 12, whiteSpace: "pre-wrap", margin: 0 }}>
        {(d.events || []).map((e) => `${when(e.ts)}  ${txt(e.line)}`).join("\n") || "no events recorded for this job"}</pre>
    </div>);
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
      {s.startups && (<>
        <h3>3. {txt(s.startups.name)}</h3>
        {repos(s.startups.repos)}
        <p>{txt(s.startups.how)}. {s.startups.enabled === false ? "OFF on this server." : ""}
          {" "}{Number(s.startups.checked) || 0} of {Number(s.startups.eligible) || 0} companies checked, {Number(s.startups.with_board) || 0} with a job board we read.</p>
        {s.startups.boards_per_ats && typeof s.startups.boards_per_ats === "object" && Object.keys(s.startups.boards_per_ats).length > 0 && (
          <p><b>Boards found per ATS:</b> {Object.entries(s.startups.boards_per_ats).map(([a, n]) => `${txt(a)} ${Number(n) || 0}`).join(" · ")}</p>)}
        {s.startups.seen_not_read && typeof s.startups.seen_not_read === "object" && Object.keys(s.startups.seen_not_read).length > 0 && (
          <p><b>Seen but not readable:</b> {Object.entries(s.startups.seen_not_read).map(([a, n]) => `${txt(a)} ${Number(n) || 0}`).join(" · ")}</p>)}
        <ul>{(s.startups.limits || []).map((l, i) => <li key={i}>{txt(l)}</li>)}</ul>
      </>)}
      {s.techmap && (<>
        <h3>4. {txt(s.techmap.name)}</h3>
        {repos(s.techmap.repos)}
        <p>{txt(s.techmap.how)}. {s.techmap.enabled === false ? "OFF on this server." : ""}
          {" "}{Number(s.techmap.jobs) || 0} jobs from {Number(s.techmap.companies) || 0} companies{s.techmap.newest ? `, newest ${txt(s.techmap.newest)}` : ""}.</p>
        <ul>{(s.techmap.limits || []).map((l, i) => <li key={i}>{txt(l)}</li>)}</ul>
      </>)}
      {s.stapply && (<>
        <h3>5. {txt(s.stapply.name)}</h3>
        {repos(s.stapply.repos)}
        <p>{txt(s.stapply.how)}. {s.stapply.enabled === false ? "OFF on this server." : ""}
          {" "}{s.stapply.jobs === null || s.stapply.jobs === undefined ? "Not built yet." : `${Number(s.stapply.jobs).toLocaleString()} jobs kept.`}</p>
        {s.stapply.per_country && typeof s.stapply.per_country === "object" && Object.keys(s.stapply.per_country).length > 0 && (
          <p><b>Per country:</b> {Object.entries(s.stapply.per_country).sort((a, b) => Number(b[1]) - Number(a[1])).map(([c, n]) => `${txt(c)} ${Number(n) || 0}`).join(" · ")}</p>)}
        <ul>{(s.stapply.limits || []).map((l, i) => <li key={i}>{txt(l)}</li>)}</ul>
      </>)}
      <h3>6. Live search - {txt(lv.name)}</h3>
      {repos(lv.repos)}
      <p>{txt(lv.how)}. {lv.configured ? "Configured on this server." : "NOT configured on this server."}</p>
      <ul>{(lv.limits || []).map((l, i) => <li key={i}>{txt(l)}</li>)}</ul>
      <p><b>Job boards ({(lv.boards || []).length}):</b> {list(lv.boards)}</p>
      <p><b>ATS boards ({(lv.ats || []).length}, need a Company):</b> {list(lv.ats)}</p>
      <p><b>Company career sites ({(lv.company_sites || []).length}):</b> {list(lv.company_sites)}</p>
    </div>
  );
}

// THE PAGE COMES BACK THE WAY HE LEFT IT (2026-12-11). Leaving Job Scout for Pipeline or Tailor
// unmounts this component; the search itself keeps running ON THE SERVER (scout_run.py). KEEP is
// module-level, so it survives navigation inside the app: form, results, page number and run id.
// After a full reload KEEP is empty and the page asks the server for this user's latest run.
const DEFAULT_FORM = { query: "project manager", company: "", location: "", ats: "", level: "", days: "", include: "",
                       exclude: "", remote_only: false, hide_recruiters: false, live: false, translate: true,
                       engagement: "any", engagement_unknown: false };
// The engagement options have ONE home, engagement.MODES on the server (/api/profile/contract); this is
// only what the selector shows before that answer arrives.
const ENG_FALLBACK = [{ value: "any", label: "Any engagement" }];
const engSummary = (e) => {
  if (!e || !e.kind || e.kind === "unknown") return "";
  const r = e.rate || {};
  return [txt(e.label), e.duration_months ? `${txt(e.duration_months)} mo` : "",
    r.min ? `${txt(r.currency)} ${txt(r.min)}${r.max && r.max !== r.min ? "-" + txt(r.max) : ""}/${txt(r.unit || "day")}` : "",
    e.ir35 ? `${txt(e.ir35)} IR35` : ""].filter(Boolean).join(" · ");
};
const KEEP = { f: null, res: null, page: 0, runId: "" };
const formFromParams = (p) => ({ ...DEFAULT_FORM, query: txt(p.query), company: txt(p.company), location: txt(p.location),
  ats: Array.isArray(p.ats) && p.ats.length ? txt(p.ats[0]) : "", level: Array.isArray(p.levels) && p.levels.length ? txt(p.levels[0]) : "",
  days: p.days ? txt(p.days) : "", include: txt(p.include), exclude: txt(p.exclude), remote_only: !!p.remote_only,
  hide_recruiters: !!p.hide_recruiters, live: !!p.live, translate: p.translate !== false,
  engagement: txt(p.engagement) || "any", engagement_unknown: !!p.engagement_unknown });

// THE DAILY WATCH (1 Jan 2027, backend watch.py): new jobs are found, scored, answered by email and prepared for LinkedIn without him. The server decides who has it.
function MailHealth() {
  const [d, setD] = useState(null);
  const [msg, setMsg] = useState("");
  const load = async () => { try { setD(await getJSON("/api/mailcare")); } catch (e) { setD(null); } };
  useEffect(() => { load(); const t = setInterval(load, 120000); return () => clearInterval(t); }, []);
  if (!d || !d.allowed) return null;
  const l = d.last || {}, w = l.week || {}, k = w.kinds || {}, words = d.words || {};
  const listed = (l.lists || []).some((x) => txt(x.state) === "LISTED"), spam = (Number(k.spam) || 0) > 0;
  const color = (s) => (["LISTED", "MISSING", "BROKEN"].includes(txt(s)) ? "#b91c1c" : ["clean", "ok"].includes(txt(s)) ? "#16a34a" : "#b45309");
  const post = async (u, ok) => { setMsg("..."); try { const r = await postJSON(u, {}); setMsg(r.ok === false ? txt(r.why) : ok); load(); } catch (e) { setMsg(txt(e?.message || e)); } };
  return (
    <div className="card" style={{ marginBottom: 16 }}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <b>Mail health: <span style={{ color: listed || spam ? "#b91c1c" : l.ts ? "#16a34a" : "#b45309" }}>{listed ? "ON A BLOCKLIST" : spam ? "REFUSED AS SPAM SOMEWHERE" : l.ts ? "no sign of spam" : "not checked yet"}</span></b>
        <button className="btn sm" type="button" onClick={() => post("/api/mailcare/check", "Checked.")}>Check now</button>
      </div>
      {msg && <p className="page-sub" style={{ margin: "6px 0 0" }}>{msg}</p>}
      <p className="page-sub" style={{ margin: "6px 0 0" }}>Mailbox {txt(d.box)}: sending <b style={{ color: txt(d.off) ? "#b91c1c" : "#16a34a" }}>{txt(d.off) ? "off" : "on"}</b>, reading answers <b style={{ color: d.reads ? "#16a34a" : "#b45309" }}>{d.reads ? "on" : "off"}</b>{txt(d.off) ? `. ${txt(d.off)}` : ""}</p>
      <p className="page-sub" style={{ margin: "6px 0 0" }}>Last 7 days: letters to {Number(w.sent) || 0} addresses, {Number(w.back) || 0} came back{Object.keys(k).length ? " (" + Object.entries(k).map(([a, n]) => `${Number(n)} ${txt(words[a] || a)}`).join(", ") + ")" : ""}.</p>
      <p style={{ margin: "6px 0 0" }}>{[...(l.lists || []), ...(l.papers || [])].map((x) => <span key={txt(x.name)} style={{ marginRight: 14 }}>{txt(x.name)}: <b style={{ color: color(x.state) }}>{txt(x.state)}</b>{x.link && txt(x.state) !== "clean" ? <> <a href={txt(x.link)} target="_blank" rel="noopener noreferrer">look there</a></> : null}</span>)}</p>
      {(d.appeals || []).map((a) => <details key={txt(a.domain)} style={{ marginTop: 6 }}><summary><b>{txt(a.domain)}</b> refused a letter as spam. Letter to {txt(a.to)}: {txt(a.state)}</summary>
        <pre style={{ whiteSpace: "pre-wrap", fontSize: 12, border: "1px solid #e2e8f0", borderRadius: 8, padding: 10 }}>{txt(a.text)}</pre>
        {txt(a.state) === "ready" && <button className="btn sm" type="button" onClick={() => { if (confirm(`Send this letter to ${txt(a.to)}?`)) post(`/api/mailcare/appeal/${encodeURIComponent(txt(a.domain))}`, "Sent."); }}>Send</button>}</details>)}
      <label style={{ display: "block", marginTop: 8 }}><input type="checkbox" checked={!!d.stop} onChange={(e) => post(`/api/mailcare/stop/${e.target.checked ? "on" : "off"}`, "Saved.")} /> When three addresses of one company do not exist, stop guessing there</label>
      <details><summary className="page-sub" style={{ margin: 0 }}>Returned letters and why</summary>
        {(d.back || []).map((b, i) => <div key={i}><small>{new Date(Number(b.ts) * 1000).toLocaleString([], { dateStyle: "short", timeStyle: "short" })} <b>{txt(b.addr)}</b> {txt(b.word)}</small></div>)}</details>
    </div>);
}

function WatchLog({ busy }) {
  const [open, setOpen] = useState(true);
  const [lines, setLines] = useState([]);
  const last = useRef(0);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    let dead = false;
    const look = async () => {
      try {
        const r = await getJSON(`/api/watch/log?after=${last.current}`);
        const got = Array.isArray(r.lines) ? r.lines : [];
        if (dead || !got.length) return;
        last.current = Number(got[got.length - 1].ts) || last.current;
        setLines((a) => [...a, ...got].slice(-500));
      } catch (e) { /* the next look asks again */ }
    };
    look(); const t = setInterval(look, busy ? 3000 : 10000);
    return () => { dead = true; clearInterval(t); };
  }, [open, busy]);
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [lines]);
  const clock = (ts) => new Date(Number(ts) * 1000).toLocaleTimeString([], { hour12: false });
  return (
    <div style={{ marginTop: 10 }}>
      <div className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <b>Live log of the daily watch</b>
        <span className="page-sub" style={{ margin: 0 }}>{busy ? "searching now" : "waiting for the next search"}</span>
        <button className="btn sm ghost" type="button" onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"}</button>
        <a className="btn sm ghost" href="/api/watch/log.txt" download>Download watch log</a>
      </div>
      {open && <pre ref={box} style={{ background: "#0b1020", color: "#d7e3ff", padding: 12, borderRadius: 8, height: 240, resize: "vertical", overflow: "auto", fontSize: 12, whiteSpace: "pre-wrap", margin: "8px 0 0" }}>
        {lines.length ? lines.map((x) => `${clock(x.ts)}  ${txt(x.line)}`).join("\n") : "Nothing yet. The first lines come when a search starts."}</pre>}
    </div>);
}

function DailyWatch({ query, place }) {
  const [d, setD] = useState(null);
  const [f, setF] = useState(null);
  const [msg, setMsg] = useState("");
  const load = async () => { try { setD(await getJSON("/api/watch")); } catch (e) { setD(null); } };
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t); }, []);
  if (!d || !d.allowed) return null;
  const list = Array.isArray(d.watches) ? d.watches : [];
  const when = (ts) => (Number(ts) > 0 ? new Date(Number(ts) * 1000).toLocaleString([], { dateStyle: "short", timeStyle: "short" }) : "in a few minutes");
  const act = async (id, what) => { try { const r = await postJSON(`/api/watch/${encodeURIComponent(txt(id))}/${what}`, {}); setMsg(r.ok ? (what === "run" ? "It starts in a few seconds, the log below shows it." : "") : txt(r.why)); load(); } catch (e) { setMsg(txt(e?.message || e)); } };
  const save = async () => {
    if (!confirm(`Switch on the daily watch?\n\nJobs: ${f.titles}\nPlaces: ${f.places}\nEvery ${f.every_h} hours.\n\nNew jobs are scored by your rules. Those that fit get a resume and cover letter, REAL EMAILS to the company and its people, and the form, without asking you again. On LinkedIn you press Send yourself.\nYou can switch it off at any time.`)) return;
    try { const r = await postJSON("/api/watch", { titles: f.titles, places: f.places, every_h: Number(f.every_h) }); if (r.ok) { setF(null); setMsg("It is on. The first search starts in a few seconds, the log below shows it."); } else setMsg(txt(r.why || r.detail)); load(); }
    catch (e) { setMsg(txt(e?.message || e)); }
  };
  const field = { display: "flex", flexDirection: "column", gap: 4, flex: "1 1 240px" };
  return (
    <div className="card" style={{ marginBottom: 16 }}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <b>Daily watch: new jobs on LinkedIn and everywhere else, by itself</b>
        <button className="btn sm" type="button" onClick={() => setF(f ? null : { titles: query || "project manager, program manager, PMO, delivery manager, presales", places: place || "Israel", every_h: "24" })}>{f ? "Close" : "New watch"}</button>
      </div>
      {f && <div className="row" style={{ flexWrap: "wrap", gap: 12, marginTop: 10, alignItems: "flex-end" }}>
        <label style={field}>Job titles, with commas<input className="input" value={f.titles} onChange={(e) => setF({ ...f, titles: e.target.value })} /></label>
        <label style={field}>Places, with commas<input className="input" value={f.places} onChange={(e) => setF({ ...f, places: e.target.value })} /></label>
        <label style={{ ...field, flex: "0 1 130px" }}>Every<select className="input" value={f.every_h} onChange={(e) => setF({ ...f, every_h: e.target.value })}>
          <option value="24">24 hours</option><option value="12">12 hours</option><option value="6">6 hours</option></select></label>
        <button className="btn" type="button" onClick={save}>Switch on</button>
      </div>}
      {msg && <p className="page-sub" style={{ margin: "8px 0 0" }}>{msg}</p>}
      {list.map((w) => { const l = w.last || {}; const p = l.per || {}; const j = w.jobs || {}; const on = txt(w.state) === "on"; return (
        <div key={txt(w.id)} style={{ borderTop: "1px solid var(--line, #e2e8f0)", marginTop: 10, paddingTop: 10 }}>
          <div className="row" style={{ flexWrap: "wrap", gap: 8, alignItems: "center" }}>
            <b style={{ color: on ? "#16a34a" : "#b45309" }}>{on ? (d.busy && !(Number(w.next_ts) * 1000 > Date.now()) ? "SEARCHING" : "ON") : "OFF"}</b>
            <span>{(w.titles || []).map(txt).join(", ")} · {(w.places || []).map(txt).join(", ")} · every {Number(w.every_h)} h</span>
            <button className="btn sm ghost" type="button" onClick={() => act(w.id, on ? "off" : "on")}>{on ? "Switch off" : "Switch on"}</button>
            <button className="btn sm ghost" type="button" onClick={() => act(w.id, "run")}>Search now</button>
            <button className="btn sm ghost" type="button" onClick={() => { if (confirm("Delete this watch? Its jobs stay, paused.")) act(w.id, "delete"); }}>Delete</button>
          </div>
          <p className="page-sub" style={{ margin: "6px 0 0" }}>
            {Number(l.ts) > 0 ? <>Last search {when(l.ts)}: <b>{Number(l.new) || 0} new</b> of {Number(l.found) || 0} found (LinkedIn {Number(p.LinkedIn) || 0}, LinkedIn mail {Number(p["LinkedIn mail"]) || 0}, job index {Number(p["job index"]) || 0}, X-ray {Number(p["X-ray"]) || 0}), {Number(l.known) || 0} you had already.{on ? ` Next: ${when(w.next_ts)}.` : ""}</> : "Not searched yet."}
            {txt(l.note) ? <span style={{ color: "#b45309" }}> {txt(l.note)}.</span> : null}
            {" "}All jobs of this watch: {Number(j.queued) || 0} to score, {(Number(j.qualified) || 0) + (Number(j.working) || 0)} in work, {Number(j.applied) || 0} applied, {Number(j.hold) || 0} on hold, {Number(j.rejected) || 0} rejected. <a href="/pipeline">LinkedIn messages to send</a></p>
          {!(Number(p["LinkedIn mail"]) > 0) && <p className="page-sub" style={{ margin: "6px 0 0" }}><b>Get all LinkedIn jobs, once for each title:</b> open it, press "Get job alerts" (or "Set alert"), choose daily and email. LinkedIn then mails every new job and this watch reads it: {(w.alerts || []).map((x) => <a key={txt(x.url)} style={{ marginRight: 10 }} href={txt(x.url)} target="_blank" rel="noopener noreferrer">{txt(x.label)}</a>)}</p>}
          <details><summary className="page-sub" style={{ margin: 0 }}>Newest jobs and Google X-ray</summary>
            {(l.jobs || []).map((x) => <div key={txt(x.url)}><a href={txt(x.url)} target="_blank" rel="noopener noreferrer">{txt(x.title)} - {txt(x.company)}</a> <small>{txt(x.place)} · {txt(x.found)}</small></div>)}
            <p className="page-sub" style={{ margin: "6px 0 0" }}>LinkedIn jobs Google saw in the last 24 hours, opened by you: {(w.xray || []).map((x) => <a key={txt(x.url)} style={{ marginRight: 10 }} href={txt(x.url)} target="_blank" rel="noopener noreferrer">{txt(x.label)}</a>)}</p>
          </details>
        </div>); })}
      {list.length > 0 && <WatchLog busy={!!d.busy} />}
    </div>);
}

export default function Scout() {
  const [f, setF] = useState(KEEP.f || DEFAULT_FORM);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const [res, setRes] = useState(KEEP.res);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [applyLog, setApplyLog] = useState(null);
  const [page, setPage] = useState(KEEP.page || 0);
  const [src, setSrc] = useState(null);
  const [showSrc, setShowSrc] = useState(false);
  const PER = 50;
  const [modes, setModes] = useState(ENG_FALLBACK);
  const [showTerms, setShowTerms] = useState(false);
  useEffect(() => { getJSON("/api/profile/contract").then((r) => { if (Array.isArray(r?.modes) && r.modes.length) setModes(r.modes); }).catch(() => {}); }, []);
  const contractMode = f.engagement && f.engagement !== "any" && f.engagement !== "permanent";
  const openSources = async () => {
    setShowSrc(!showSrc);
    if (!src) { try { setSrc(await getJSON("/api/scout/sources")); } catch (e) { setSrc({ error: txt(e?.message || e) }); } }
  };

  // A SEARCH IS A RUN (backend scout_run.py): the log streams while it works, Stop keeps what was
  // found, Continue searches the boards the 3-minute budget left.
  const [runId, setRunId] = useState(KEEP.runId || "");
  const [lines, setLines] = useState([]);
  const [st, setSt] = useState(null);
  const [open, setOpen] = useState(KEEP.open !== false);
  const listRef = useRef(null);
  const pollRef = useRef(null);
  const logRef = useRef(null);
  const stopPolling = () => { if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; } };
  useEffect(() => () => stopPolling(), []);
  useEffect(() => { if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight; }, [lines]);
  useEffect(() => { KEEP.f = f; KEEP.res = res; KEEP.page = page; KEEP.runId = runId; KEEP.open = open; }, [f, res, page, runId, open]);
  const loadResults = async (rid, keepPage = false) => {
    try { const r = await getJSON(`/api/scout/run/${encodeURIComponent(rid)}/results`);
      if (r && r.known === false) return;              // the server restarted: keep what is on screen
      if (!keepPage) setPage(0);
      setRes({ ...r, note: "" }); } catch (e) { setErr(txt(e?.message || e)); }
  };
  // The log is REPLAYED from line 0 on every (re)attach - appending a replay to what is already on
  // screen is how the whole log used to appear twice after Continue.
  const poll = (rid, keepPage = false) => {
    stopPolling();
    setLines([]);
    let after = 0;
    pollRef.current = setInterval(async () => {
      try {
        const r = await getJSON(`/api/scout/run/${encodeURIComponent(rid)}?after=${after}`);
        if (Array.isArray(r.lines) && r.lines.length) { setLines((old) => old.concat(r.lines.map(txt))); }
        after = Number(r.next) || after;
        setSt(r);
        if (r.known === false || (r.done && !r.running)) { stopPolling(); setBusy(false); if (r.known !== false) loadResults(rid, keepPage); }
        else setBusy(true);
      } catch (e) { setErr(txt(e?.message || e)); }
    }, 1500);
  };
  // COMING BACK: re-attach to the run he left (same tab), or to his latest run (after a reload).
  useEffect(() => {
    let gone = false;
    (async () => {
      if (KEEP.runId) { poll(KEEP.runId, true); return; }
      try {
        const l = await getJSON("/api/scout/run/latest");
        if (gone || !l || !l.known) return;
        setF(formFromParams(l.params || {})); setRunId(txt(l.run_id)); poll(txt(l.run_id));
      } catch (e) { /* nothing to come back to */ }
    })();
    return () => { gone = true; };
  }, []);
  const run = async () => {
    setBusy(true); setErr(""); setRes(null); setLines([]); setSt(null); setOpen(true);
    try {
      const r = await postJSON("/api/scout/run", {
        query: f.query, company: f.company, location: f.location, include: f.include, exclude: f.exclude,
        ats: f.ats ? [f.ats] : [], levels: f.level ? [f.level] : [], days: f.days ? Number(f.days) : null,
        remote_only: f.remote_only, hide_recruiters: f.hide_recruiters, live: f.live, translate: f.translate,
        engagement: f.engagement, engagement_unknown: f.engagement_unknown });
      setRunId(txt(r.run_id)); poll(txt(r.run_id));
    } catch (e) { setErr(txt(e?.message || e)); setBusy(false); }
  };
  const stopRun = async () => { try { await postJSON(`/api/scout/run/${encodeURIComponent(runId)}/stop`, {}); } catch (e) { setErr(txt(e?.message || e)); } };
  const continueRun = async () => {
    try { await postJSON(`/api/scout/run/${encodeURIComponent(runId)}/continue`, {});
      setBusy(true); poll(runId, true); } catch (e) { setErr(txt(e?.message || e)); }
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
  const found = res?.jobs?.length || 0;
  const showJobs = async () => {
    if (open) { setOpen(false); return; }
    if (!found && runId) await loadResults(runId);
    setOpen(true);
    setTimeout(() => listRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
  };

  return (
    <>
      <h1 className="page-h">Job Scout</h1>
      <ProfileBanner />
      <p className="page-sub">Open roles from the ATS (Workday, Greenhouse, Lever, Ashby, BambooHR, iCIMS…) and, live, LinkedIn, Indeed, Glassdoor and 150+ more. Last 30 days only.</p>
      <DataStatus />
      <p className="page-sub" style={{ fontSize: 12 }}>Built on open data and code - see <a href="/credits">sources and licences</a> (storesignalhq CC BY 4.0, Israeli Tech Map ODbL 1.0, Stapply CC0, Startup DB Apache-2.0, job-board-aggregator and Ever Jobs MIT).</p>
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
          <label style={field} title="Contract, freelance and interim jobs are found by the words contract desks use (day rate, IR35, initial 6 months, freiberuflich, Tagessatz, TJM, ZZP, B2B...) and scored on their own track">
            Engagement<select className="input" value={f.engagement} onChange={set("engagement")}>
            {modes.map((m) => <option key={txt(m.value)} value={txt(m.value)}>{txt(m.label)}</option>)}</select></label>
        </div>
        <div className="row" style={{ flexWrap: "wrap", gap: 16, marginTop: 12 }}>
          <label><input type="checkbox" checked={f.remote_only} onChange={set("remote_only")} /> Remote only</label>
          <label><input type="checkbox" checked={f.hide_recruiters} onChange={set("hide_recruiters")} /> Hide recruiter-posted jobs</label>
          {contractMode && <label title="Most company career pages never say 'contract' in the title. Ticked, those jobs are kept and the full posting is classified again before anything is applied.">
            <input type="checkbox" checked={f.engagement_unknown} onChange={set("engagement_unknown")} /> Also keep jobs that don't state their type</label>}
          <button type="button" className="btn sm ghost" onClick={() => setShowTerms(!showTerms)}>{showTerms ? "Hide my contract terms" : "My contract terms"}</button>
          <label title="e.g. project manager also finds Projektleiter, chef de projet, projectleider, kierownik projektu, מנהל פרויקט, projektledare... The search log lists every form searched.">
            <input type="checkbox" checked={f.translate} onChange={set("translate")} /> Also match the job title in other languages</label>
          <label title="Ever Jobs: LinkedIn, Indeed, Glassdoor, Google Jobs and 150+ more; with a Company, its ATS too. Takes up to a minute.">
            <input type="checkbox" checked={f.live} onChange={set("live")} /> Also search live: LinkedIn, Indeed, Glassdoor + 150 more (up to 3 min, you can stop)</label>
          <button className="btn" onClick={run} disabled={busy}>{busy ? (f.live ? "Searching live sources… up to 3 minutes" : "Searching…") : "Scout jobs"}</button>
        </div>
      </div>
      <DailyWatch query={txt(f.query)} place={txt(f.location)} />
      <MailHealth />
      {showTerms && <ContractTerms />}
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
            {st?.running && <button className="btn sm ghost" onClick={() => { setOpen(true); loadResults(runId); }}>Show results so far</button>}
            {st && !st.running && (found || Number(st.jobs) || 0) > 0 && <button className="btn" onClick={showJobs}>{open ? "Hide the jobs" : `Show the ${found || Number(st.jobs)} jobs`}</button>}
            {st && !st.running && Number(st.boards_left) > 0 && (
              <button className="btn sm" onClick={continueRun}>Continue: {Number(st.boards_left)} board(s) not searched yet (up to 3 more minutes)</button>)}
          </div>
          <pre ref={logRef} style={{ background: "#0b1020", color: "#d7e3ff", padding: 12, borderRadius: 8,
            maxHeight: 320, overflow: "auto", fontSize: 12, lineHeight: 1.45, whiteSpace: "pre-wrap",
            wordBreak: "break-word", margin: 0 }}>{lines.join("\n")}</pre>
        </div>
      )}
      {/* THE JOBS STAND RIGHT UNDER THE SEARCH (27 Dec 2026, "I can't see those new JOBS"): they were drawn below the whole Electronic panel, and the only button for them existed while the search ran */}
      {open && res && <div ref={listRef} id="found-jobs" style={{ maxHeight: "75vh", overflowY: "auto", marginBottom: 14, scrollMarginTop: 12 }}>
      {res && res.engagement_counts && <p className="page-sub" style={{ margin: "0 0 4px" }}>By engagement: {Object.entries(res.engagement_counts)
        .sort((a, b) => Number(b[1]) - Number(a[1])).map(([k, n]) => `${k === "unknown" ? "not stated" : k.replace(/_/g, " ")} ${Number(n) || 0}`).join(" · ")}</p>}
        {res && <p className="page-sub">{txt(res.count)} job(s){Number(res.index_total) > 1000 ? ` (the index had ${txt(res.index_total)} matches; the first 1000 are loaded - narrow the search to see the rest)` : ""} · page {page + 1} of {Math.max(1, Math.ceil((res.jobs?.length || 0) / PER))} · <span className="tag">{txt(res.note)}</span></p>}
        {res && (res.jobs?.length || 0) > PER && <Pager page={page} setPage={setPage} n={Math.ceil(res.jobs.length / PER)} />}
        {res?.jobs?.slice(page * PER, page * PER + PER).map(j => (
        <div key={txt(j.id)} className="jobrow">
          <div>
            <b>{txt(j.role)}</b> <span className="tag">{txt(j.ats)}</span>
            {j.level ? <span className="tag">{txt(j.level)}</span> : null}
            {j.remote ? <span className="tag">remote</span> : null}
            {j.recruiter ? <span className="tag">recruiter</span> : null}
            {j.source === "live" ? <span className="tag">live</span> : null}
            {engSummary(j.engagement) ? <span className="tag" style={{ background: "#0d9488", color: "#fff" }}
              title={(j.engagement.signals || []).map(txt).join("; ")}>{engSummary(j.engagement)}</span> : null}<br/>
            <small style={{ color: "var(--muted)" }}>{txt(j.company)} · {txt(j.location)}{j.posted ? (j.dated === false ? ` · seen since ${txt(j.posted)}` : ` · posted ${txt(j.posted)}`) : ""}</small>
          </div>
          <div className="row">
            {safeUrl(j.url) && <a className="btn sm ghost" href={safeUrl(j.url)} target="_blank" rel="noopener noreferrer">Open posting ↗</a>}
            <button className="btn sm ghost" onClick={() => apply(j)}>Apply →</button>
          </div>
        </div>
      ))}
        {res && (res.jobs?.length || 0) > PER && <Pager page={page} setPage={setPage} n={Math.ceil(res.jobs.length / PER)} />}
      </div>}
      <AutopilotPanel runId={res && res.jobs && res.jobs.length ? runId : ""} count={res?.jobs?.length || 0}
        sourcesButton={<button className="btn sm ghost" onClick={openSources}>{showSrc ? "Hide sources" : "Where do these jobs come from?"}</button>} />
      {showSrc && <SourcesPanel s={src} />}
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


// HIS CONTRACT TERMS (2026-12-18). The same bank questions Electronic asks; code compares them with what a
// posting SAYS (rate, duration, contract or not). The card is what a company looking for a contractor would
// read - the first brick of "companies finding contractors"; it is not published anywhere yet.
function ContractTerms() {
  const [d, setD] = useState(null);
  const [vals, setVals] = useState({});
  const [msg, setMsg] = useState("");
  const load = async () => {
    try { const r = await getJSON("/api/profile/contract"); setD(r); setVals({ ...(r.prefs || {}) }); }
    catch (e) { setMsg(txt(e?.message || e)); }
  };
  useEffect(() => { load(); }, []);
  const save = async () => {
    setMsg("saving…");
    try {
      for (const q of d.questions || []) {
        const k = txt(q.key), v = txt(vals[k]).trim();
        if (v && v !== txt((d.prefs || {})[k])) await postJSON("/api/profile/answer", { key: k, answer: v });
      }
      await load(); setMsg("saved - the next search and every contract Electronic scores use these terms");
    } catch (e) { setMsg(txt(e?.message || e)); }
  };
  if (!d) return <div className="card" style={{ marginBottom: 16 }}>{msg || "loading your contract terms…"}</div>;
  const c = d.card || {};
  return (
    <div className="card" style={{ marginBottom: 16 }}>
      <b>Your contract terms</b>
      <p className="page-sub" style={{ margin: "4px 0 10px" }}>A contract whose stated day rate is below your minimum, or which is shorter than you accept, is skipped by code - never by a model. Unstated rates and durations are never refused.</p>
      <div className="row" style={{ flexWrap: "wrap", gap: 12 }}>
        {(d.questions || []).map((q) => (
          <label key={txt(q.key)} style={{ display: "flex", flexDirection: "column", gap: 4, flex: "1 1 220px" }} title={txt(q.help)}>
            {txt(q.question)}
            {Array.isArray(q.options) && q.options.length
              ? <select className="input" value={txt(vals[q.key])} onChange={(e) => setVals({ ...vals, [q.key]: e.target.value })}>
                  <option value="">-</option>{q.options.map((o) => <option key={txt(o)} value={txt(o)}>{txt(o)}</option>)}</select>
              : <input className="input" inputMode={q.type === "number" ? "numeric" : undefined} value={txt(vals[q.key])}
                  onChange={(e) => setVals({ ...vals, [q.key]: e.target.value })} />}
          </label>))}
      </div>
      <div className="row" style={{ gap: 10, marginTop: 10, alignItems: "center" }}>
        <button className="btn sm" onClick={save}>Save my contract terms</button>
        <span className="page-sub" style={{ margin: 0 }}>{msg}</span>
      </div>
      <p className="page-sub" style={{ marginTop: 10 }}>What a company looking for a contractor would see: {c.available_for_contract ? "available for contract work" : "not available for contract work"}
        {txt(c.headline) ? ` · ${txt(c.headline)}` : ""}{txt(c.min_day_rate) ? ` · from ${txt(c.currency)} ${txt(c.min_day_rate)}/day` : ""}
        {txt(c.min_contract_months) ? ` · ${txt(c.min_contract_months)}+ months` : ""}{txt(c.remote) ? ` · ${txt(c.remote)}` : ""}
        {c.complete ? "" : " (incomplete - answer the open/rate/currency questions)"}</p>
    </div>);
}

// WHAT ELECTRONIC LEARNED FROM HIS REJECTIONS (2026-12-20, lessons.py): every rejection with a reason, the
// skill terms code now rejects on, and a Forget button - a lesson he cannot see or undo is not his.
function Lessons() {
  const [rows, setRows] = useState(null);
  const [rules, setRules] = useState([]);
  const [msg, setMsg] = useState("");
  const load = async () => {
    try { const r = await getJSON("/api/autopilot/lessons"); setRows(Array.isArray(r.lessons) ? r.lessons : []); setRules(Array.isArray(r.rules) ? r.rules : []); }
    catch (e) { setMsg(txt(e?.message || e)); }
  };
  useEffect(() => { load(); }, []);
  const forget = async (k) => {
    try { await postJSON("/api/autopilot/lessons/forget", { key: txt(k) }); await load(); setMsg("forgotten"); }
    catch (e) { setMsg(txt(e?.message || e)); }
  };
  const study = async () => {
    try { const r = await postJSON("/api/autopilot/lessons/study", {}); setMsg(r.ok ? "Started. It opens the links of your rejected jobs; the result is in the log \"What it learned\" in a few minutes." : txt(r.why)); }
    catch (e) { setMsg(txt(e?.message || e)); }
  };
  const flip = async (r) => {
    try { await postJSON("/api/autopilot/lessons/rule", { kind: txt(r.kind), value: txt(r.value), off: !r.off }); await load(); }
    catch (e) { setMsg(txt(e?.message || e)); }
  };
  if (!rows) return <div className="card" style={{ marginBottom: 14 }}>{msg || "loading what Electronic learned…"}</div>;
  return (
    <div className="card" style={{ marginBottom: 14 }}>
      <b>What Electronic learned from your rejections ({rows.length})</b>
      <p className="page-sub" style={{ margin: "4px 0 10px" }}>Reject a job with a reason (Pipeline, the job screen, the chat or Telegram) and it is learned. A skill you say you do not have ("I do not know SAP") rejects new jobs with that word in the TITLE, by code. Every reason is also shown to the scoring models, so similar jobs score low. "The employer rejected me" teaches nothing - that is their answer, not your fit.</p>
      <button className="btn sm" onClick={study} title="runs by itself every day at 03:40 UTC">Study my rejections now</button>
      {rules.map((r) => (
        <div key={`${txt(r.kind)}-${txt(r.value)}`} className="row" style={{ gap: 10, alignItems: "center", padding: "4px 0", opacity: r.off ? 0.5 : 1 }}>
          <span style={{ flex: 1 }}><b>Rule: no {txt(r.value)}</b> · from {Number(r.n) || 0} jobs you rejected, for example {(r.examples || []).map(txt).join("; ")}</span>
          <button className="btn sm ghost" onClick={() => flip(r)}>{r.off ? "Switch on" : "Switch off"}</button>
        </div>))}
      {rows.length === 0 && <p className="page-sub">Nothing yet.</p>}
      {rows.map((r) => (
        <div key={txt(r.key)} className="row" style={{ gap: 10, alignItems: "center", padding: "4px 0", borderTop: "1px solid var(--line, #eee)" }}>
          <span style={{ flex: 1 }}><b>{txt(r.title)}</b>{r.company ? ` · ${txt(r.company)}` : ""} - "{txt(r.reason)}"
            {(r.terms || []).length > 0 && <span style={{ color: "#c0392b" }}> · rejects titles with: {(r.terms || []).map(txt).join(", ")}</span>}</span>
          <button className="btn sm ghost" onClick={() => forget(r.key)}>Forget</button>
        </div>))}
      {msg && <p className="page-sub">{msg}</p>}
    </div>
  );
}

