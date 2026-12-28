import { useCallback, useEffect, useRef, useState } from "react";
import { getJSON, postJSON } from "../api.js";

/* Users - the administrator's view of every account: who is on the site now, from which addresses,
   everything each one made, AND (2026-12-15, his order) every user's Electronic: which browser stack runs
   their search, are its containers up, how much CPU / RAM / disk they take, every log like his own page,
   and the same restart buttons. ADMIN-ONLY ON THE SERVER (require_admin on every route); this page is
   presentation. Reading another user's log and every restart are logged on the server.

   null is NOT zero: a metric nobody measured paints a dash and says why. Every value is coerced before it
   renders, so a backend shape change cannot white-screen the cabinet. */

const txt = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : typeof v === "object" ? JSON.stringify(v) : String(v));
const n = (v) => (v === null || v === undefined || v === "" ? "—" : String(v));
const when = (ts) => {
  if (!ts) return "—";
  try { return new Date(Number(ts) * 1000).toISOString().replace("T", " ").slice(0, 16) + " UTC"; }
  catch { return "—"; }
};
const enc = encodeURIComponent;
const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const mb = (v) => { const x = num(v); return x === null ? "—" : x >= 1024 ? (x / 1024).toFixed(2) + " GB" : x.toFixed(0) + " MB"; };
const pct = (v) => { const x = num(v); return x === null ? "—" : x.toFixed(1) + "%"; };
const since = (iso) => {
  if (!iso || String(iso).startsWith("0001")) return "—";
  const t = Date.parse(String(iso)); if (!t) return "—";
  const s = Math.max(0, (Date.now() - t) / 1000);
  return s < 3600 ? Math.round(s / 60) + " min" : s < 86400 ? (s / 3600).toFixed(1) + " h" : (s / 86400).toFixed(1) + " d";
};

const UP = (c) => txt(c.state) === "running";
const stateColor = (c) => (!UP(c) ? "#dc2626" : txt(c.health) === "unhealthy" ? "#dc2626"
  : txt(c.health) === "starting" ? "#b45309" : "#16a34a");

function Meter({ value, max, warn = 0.8 }) {
  const v = num(value), m = num(max);
  if (v === null || !m) return null;
  const f = Math.max(0, Math.min(1, v / m));
  return (<div className="bar" style={{ margin: "2px 0 0", height: 6, width: 110 }}>
    <div className="bar-fill" style={{ width: `${f * 100}%`, background: f >= warn ? "#dc2626" : undefined }} /></div>);
}

function Spark({ points }) {
  const p = (Array.isArray(points) ? points : []).map((x) => (Array.isArray(x) ? num(x[1]) : null)).filter((x) => x !== null);
  if (p.length < 2) return <span style={{ color: "var(--muted)" }}>—</span>;
  const W = 90, H = 22, mx = Math.max(5, ...p);
  const d = p.map((y, i) => `${(i / (p.length - 1)) * W},${H - (y / mx) * H}`).join(" ");
  return (<svg width={W} height={H} aria-label="CPU over the last samples"><polyline points={d} fill="none" stroke="#2563eb" strokeWidth="1.5" /></svg>);
}

function Containers({ list, showOwner }) {
  const rows = Array.isArray(list) ? list : [];
  if (!rows.length) return <p className="page-sub">no containers</p>;
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="tbl" style={{ width: "100%" }}>
        <thead><tr>{showOwner && <th>user</th>}<th>container</th><th>state</th><th>CPU</th><th>CPU trend</th><th>RAM</th>
          <th>disk written</th><th>restarts</th><th>up for</th></tr></thead>
        <tbody>{rows.map((c) => (
          <tr key={txt(c.name)}>
            {showOwner && <td>{txt(c.owner) || <span style={{ color: "var(--muted)" }}>free</span>}</td>}
            <td><code>{txt(c.name)}</code></td>
            <td><b style={{ color: stateColor(c) }}>{UP(c) ? "up" : txt(c.state) || "?"}</b>
              {txt(c.health) && txt(c.health) !== "none" ? <span className="page-sub"> · {txt(c.health)}</span> : null}</td>
            <td>{UP(c) ? pct(c.cpu_pct) : "—"}</td>
            <td><Spark points={c.trend} /></td>
            <td>{UP(c) ? <>{mb(c.mem_mb)} / {mb(c.mem_limit_mb)}<Meter value={c.mem_mb} max={c.mem_limit_mb} /></> : "—"}</td>
            <td>{mb(c.disk_mb)}</td>
            <td style={{ color: num(c.restarts) > 2 ? "#dc2626" : undefined }}>{n(c.restarts)}</td>
            <td>{UP(c) ? since(c.started) : "—"}</td>
          </tr>))}</tbody>
      </table>
    </div>);
}

function Fleet({ f }) {
  if (!f) return null;
  const h = f.host || {};
  const slots = Array.isArray(f.slots) ? f.slots : [];
  const wl = Array.isArray(f.waitlist) ? f.waitlist : [];
  const busy = slots.filter((s) => txt(s.state) !== "free").length;
  return (
    <div className="card" style={{ marginBottom: 16 }}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <h3 style={{ margin: 0 }}>Electronic fleet (the staging twin)</h3>
        <span className="page-sub" style={{ margin: 0 }}>
          {f.measured ? `measured ${n(f.age_s)} s ago` : "not measured"} · refreshes every 15 s</span>
      </div>
      {f.stale && (
        <p style={{ color: "#b45309" }}>NOT CURRENT: {txt(f.why) || `the twin's host agent last reported ${n(f.age_s)} s ago - the numbers below are old, not zero`}</p>)}
      <p style={{ margin: "8px 0" }}>
        Host: RAM {mb(num(h.mem_total_mb) !== null && num(h.mem_avail_mb) !== null ? h.mem_total_mb - h.mem_avail_mb : null)} used of {mb(h.mem_total_mb)}
        {" "}· disk {n(h.disk_free_gb)} GB free of {n(h.disk_total_gb)} GB · load {n(h.load1)} on {n(h.cpus)} CPU
        {num(h.swap_used_mb) ? ` · swap ${mb(h.swap_used_mb)}` : ""}
      </p>
      <p style={{ margin: "8px 0" }}>
        <b>User browser slots: {busy} of {slots.length} in use</b>{wl.length ? <b style={{ color: "#b45309" }}> · {wl.length} waiting</b> : " · nobody waiting"}
      </p>
      <div className="row" style={{ gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
        {slots.map((s) => (
          <span key={txt(s.slot)} className="tag" title={txt(s.reason)}>
            {txt(s.slot)}: <b>{txt(s.state)}</b>{txt(s.owner) ? ` · ${txt(s.owner)} since ${when(s.since)}` : ""}</span>))}
        {wl.map((w, i) => (<span key={txt(w.owner)} className="tag">waiting #{i + 1}: {txt(w.owner)} since {when(w.since)}</span>))}
      </div>
      <Containers list={f.containers} showOwner />
    </div>);
}

// WHO MAY SEND FROM THE OWN ADDRESS (28 Dec 2026): Google is asked for each mailbox, no mail is sent.
function Mailboxes() {
  const [b, setB] = useState(null);
  const [err, setErr] = useState("");
  const ask = () => { setErr(""); setB(null); getJSON("/api/admin/mailboxes").then((r) => { if (r && Array.isArray(r.boxes)) setB(r.boxes); else setErr(txt(r && r.detail) || "no answer"); }).catch((e) => setErr(txt(e && e.message) || "could not ask")); };
  useEffect(ask, []);
  return (
    <div className="card" style={{ marginTop: 16 }}>
      <h3 style={{ marginTop: 0 }}>Mailboxes: who can send applications from the own address</h3>
      {err ? <p style={{ color: "#dc2626" }}>{err}</p> : !b ? <p className="page-sub">asking Google…</p> : (
        <table className="tbl"><thead><tr><th>mailbox</th><th>send</th><th>read the answers</th><th>their yes</th><th>what to do</th></tr></thead>
          <tbody>{b.map((x) => (<tr key={txt(x.owner)}>
            <td>{txt(x.box)}</td>
            <td><b style={{ color: x.send ? "#16a34a" : "#dc2626" }}>{x.send ? "works" : "refused"}</b></td>
            <td>{x.read ? "works" : "refused"}</td><td>{txt(x.consent)}</td><td>{txt(x.why)}</td></tr>))}</tbody></table>)}
      <button className="btn sm ghost" onClick={ask}>Ask Google again</button>
    </div>);
}

// ONE USER'S ELECTRONIC: the same log buttons as his own Job Scout, live, and the same restart mechanism.
function Electronic({ email }) {
  const [e, setE] = useState(null);
  const [err, setErr] = useState("");
  const [view, setView] = useState("");
  const [text, setText] = useState("");
  const [msg, setMsg] = useState("");
  const pre = useRef(null);
  const load = useCallback(() => {
    getJSON("/api/admin/users/" + enc(email) + "/electronic")
      .then((r) => { if (r && r.detail) setErr(txt(r.detail)); else { setE(r); setErr(""); } })
      .catch((x) => setErr(txt(x && x.message) || "could not load"));
  }, [email]);
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);
  useEffect(() => {
    if (!view) return undefined;
    let gone = false;
    const pull = () => fetch("/api/admin/users/" + enc(email) + "/logs/" + enc(view) + "?tail=200000", { credentials: "include" })
      .then((r) => r.text()).then((t) => {
        if (gone) return;
        const el = pre.current, atEnd = !el || el.scrollHeight - el.scrollTop - el.clientHeight < 40;
        setText(t);
        if (atEnd) setTimeout(() => { if (pre.current) pre.current.scrollTop = pre.current.scrollHeight; }, 0);
      }).catch(() => {});
    pull();
    const t = setInterval(pull, 5000);
    return () => { gone = true; clearInterval(t); };
  }, [email, view]);
  const restart = async (what) => {
    if (!window.confirm(`Restart ${what} of ${email}'s Electronic? Their current form is interrupted and resumes from the queue.`)) return;
    try {
      const r = await postJSON("/api/admin/users/" + enc(email) + "/restart", { what });
      setMsg(r && r.ok ? `Restart of ${what} requested${r.already ? " (one was already pending)" : ""} - the twin runs it within 30 s.` : txt((r && (r.detail || r.why)) || "refused"));
      load();
    } catch (x) { setMsg(txt(x && x.message)); }
  };
  // START OVER (2026-12-15, for his test account / an education video): the onboarding asks from question 1 again
  const resetProfile = async () => {
    if (!window.confirm(`Reset ${email}'s Electronic profile? Every onboarding answer, learned answer, standing rule and the chat history are deleted - candidate.md starts empty and Electronic asks the onboarding questions again. Searches, jobs and documents stay.`)) return;
    try {
      const r = await postJSON("/api/admin/users/" + enc(email) + "/reset-profile", {});
      setMsg(r && r.ok ? `Reset: ${n(r.profile && r.profile.answers)} answer(s), ${n(r.profile && r.profile.rules)} rule(s), ${n(r.chat && r.chat.chat_msgs)} chat message(s) deleted - profile now ${n(r.state && r.state.answered)} of ${n(r.state && r.state.total)}. Their next visit starts the onboarding.`
        : txt((r && (r.detail || r.why)) || "refused"));
      load();
    } catch (x) { setMsg(txt(x && x.message)); }
  };
  if (err) return <p style={{ color: "#dc2626" }}>Electronic: {err}</p>;
  if (!e) return <p className="page-sub">loading Electronic…</p>;
  const pool = e.pool || {};
  const where = e.main ? "his own stack (jhw-ap-*)" : e.slot ? `browser slot ${txt(e.slot)}`
    : txt(pool.mode) === "waiting" ? `WAITING for a slot - position ${n(pool.position)} of the queue` : "no browser right now (no active search)";
  const cp = e.campaign || {};
  const cnt = cp.counts || {};
  const rs = e.restart || {};
  const logs = Array.isArray(e.logs) ? e.logs : [];
  const canRestart = e.main || !!e.slot;
  return (
    <div>
      <h4>Electronic</h4>
      <p style={{ margin: "4px 0" }}>Runs on: <b>{where}</b>
        {e.stale ? <span style={{ color: "#b45309" }}> · metrics not current ({n(e.age_s)} s old)</span> : null}</p>
      {cp.error ? <p style={{ color: "#b45309" }}>search status could not be read: {txt(cp.error)}</p>
        : cp.query !== undefined && cp.state ? (
          <p className="page-sub" style={{ margin: "4px 0" }}>
            Search "{txt(cp.query)}" ({txt(cp.state)}, started {when(cp.created)}): {n(cp.total)} jobs · applied {n(cnt.applied)} ·
            {" "}qualified {n(cnt.qualified)} · working {n(cnt.working)} · needs them {n(cnt.needs_human)} · failed {n(cnt.failed)} · rejected {n(cnt.rejected)}
            {(cp.working || []).length ? <> · now: {(cp.working || []).map((w) => `${txt(w.title)} - ${txt(w.company)} (${txt(w.stage)})`).join("; ")}</> : null}
          </p>) : <p className="page-sub">no search yet</p>}
      <Containers list={e.containers} />
      <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center", margin: "10px 0" }}>
        <span className="page-sub" style={{ margin: 0 }}>Restart:</span>
        {[["worker", "Worker"], ["browser", "Browser (Chrome)"], ["all", "Everything"]].map(([k, label]) => (
          <button key={k} className="btn sm ghost" disabled={!canRestart || txt(rs.state) === "pending"}
            title={canRestart ? `restart ${label} of this user's stack` : "this user holds no browser right now"}
            onClick={() => restart(k)}>{label}</button>))}
        {rs.id ? <span className="page-sub" style={{ margin: 0, color: txt(rs.state) === "failed" ? "#dc2626" : undefined }}>
          last: {txt(rs.what)} {txt(rs.state)} {when(rs.done_ts || rs.ts)}{txt(rs.out) && txt(rs.state) === "failed" ? ` - ${txt(rs.out).slice(-160)}` : ""}</span> : null}
        {!e.main && <button className="btn sm ghost" style={{ color: "#c0392b" }} onClick={resetProfile}
          title="delete this user's onboarding answers, learned answers, rules and chat - Electronic asks the onboarding again">Reset Electronic profile</button>}
        {msg && <span className="page-sub" style={{ margin: 0 }}>{msg}</span>}
      </div>
      <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center", margin: "6px 0" }}>
        <span className="page-sub" style={{ margin: 0 }}>Logs:</span>
        {logs.map((l) => (
          <span key={txt(l.kind)} style={{ display: "inline-flex", gap: 2 }}>
            <button className={`btn sm ${view === txt(l.kind) ? "" : "ghost"}`} title={`${txt(l.label)}${l.ts ? " · updated " + when(l.ts) : ""}`}
              onClick={() => setView(view === txt(l.kind) ? "" : txt(l.kind))}>
              {txt(l.kind)}{num(l.bytes) === 0 ? " ·empty" : ""}</button>
            <a className="btn sm ghost" href={"/api/admin/users/" + enc(email) + "/logs/" + enc(txt(l.kind))} download title="download the whole log">⬇</a>
          </span>))}
      </div>
      {view && (
        <pre ref={pre} style={{ background: "#0b1020", color: "#d7e3ff", padding: 12, borderRadius: 8, maxHeight: 520, minHeight: 200,
          resize: "vertical", overflow: "auto", fontSize: 12, lineHeight: 1.45, whiteSpace: "pre-wrap", wordBreak: "break-word", margin: 0 }}>
          {txt(text) || "loading…"}</pre>)}
    </div>);
}

function Detail({ email, onClose }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let gone = false;
    getJSON("/api/admin/users/" + enc(email))
      .then((r) => { if (!gone) setD(r); })
      .catch((e) => { if (!gone) setErr(txt(e && e.message) || "could not load"); });
    return () => { gone = true; };
  }, [email]);
  if (err) return <div className="card" style={{ color: "#dc2626" }}>{err}</div>;
  if (!d) return <div className="card">loading {email}…</div>;
  const ips = Array.isArray(d.ips) ? d.ips : null;
  const apps = Array.isArray(d.applications) ? d.applications : [];
  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h3 style={{ margin: 0 }}>{txt(d.email)}{d.synthetic ? "  (synthetic: our release gate)" : ""}</h3>
        <button className="btn" onClick={onClose}>Close</button>
      </div>
      <p style={{ color: "var(--muted)" }}>
        created {when(d.created)} · {d.verified ? "verified by e-mail code" : "NOT verified"} ·
        last sign-in {when(d.last_login)} · last seen {when(d.last_seen)}
      </p>
      <Electronic email={txt(d.email) || email} />
      <h4>Addresses (last 30 days)</h4>
      {ips === null ? (
        <p style={{ color: "#b45309" }}>— the event record could not be read: {txt(d.activity_source && d.activity_source.why)}</p>
      ) : ips.length === 0 ? <p>none recorded in the window</p> : (
        <table className="tbl"><thead><tr><th>IP</th><th>country</th><th>requests</th><th>first</th><th>last</th></tr></thead>
          <tbody>{ips.map((i) => (
            <tr key={txt(i.ip)}><td><code>{txt(i.ip)}</code></td><td>{txt(i.country)}</td><td>{n(i.n)}</td>
              <td>{when(i.first)}</td><td>{when(i.last)}</td></tr>))}</tbody></table>
      )}
      <h4>What this account made ({apps.length})</h4>
      {apps.length === 0 ? <p>nothing yet</p> : (
        <table className="tbl"><thead><tr><th>created</th><th>employer</th><th>role</th><th>stage</th><th>files</th></tr></thead>
          <tbody>{apps.map((a) => (
            <tr key={txt(a.job_id)}>
              <td>{when(a.created_ts)}</td><td>{txt(a.employer) || "—"}</td><td>{txt(a.title) || "—"}</td><td>{txt(a.stage)}</td>
              <td>{(Array.isArray(a.files) ? a.files : []).map((f) => (
                <div key={txt(f)}><a href={"/api/admin/users/" + enc(d.email) + "/artifacts/" + enc(txt(a.job_id)) + "/" + enc(txt(f))}>{txt(f)}</a></div>
              ))}</td>
            </tr>))}</tbody></table>
      )}
    </div>
  );
}

function electronicOf(email, f) {
  if (!f) return "";
  const e = txt(email).toLowerCase();
  if (e && e === txt(f.main).toLowerCase()) return "own stack";
  const s = (Array.isArray(f.slots) ? f.slots : []).find((x) => txt(x.owner).toLowerCase() === e);
  if (s) return `${txt(s.slot)} · ${txt(s.state)}`;
  const w = (Array.isArray(f.waitlist) ? f.waitlist : []).findIndex((x) => txt(x.owner).toLowerCase() === e);
  return w >= 0 ? `waiting #${w + 1}` : "";
}

export default function Users() {
  const [o, setO] = useState(null);
  const [f, setF] = useState(null);
  const [err, setErr] = useState("");
  const [ferr, setFerr] = useState("");
  const [open, setOpen] = useState("");
  const load = useCallback(() => {
    getJSON("/api/admin/users").then(setO).catch((e) => setErr(txt(e && e.message) || "could not load"));
  }, []);
  const loadFleet = useCallback(() => {
    getJSON("/api/admin/fleet").then((r) => { if (r && r.detail) setFerr(txt(r.detail)); else { setF(r); setFerr(""); } })
      .catch((e) => setFerr(txt(e && e.message) || "could not load the fleet"));
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 30000); return () => clearInterval(t); }, [load]);
  useEffect(() => { loadFleet(); const t = setInterval(loadFleet, 15000); return () => clearInterval(t); }, [loadFleet]);
  const rows = o && Array.isArray(o.users) ? o.users : [];
  const src = (o && o.activity_source) || {};
  return (
    <div>
      <h1>Users</h1>
      <p style={{ color: "var(--muted)" }}>
        Every account on jobhw.org and every user's Electronic. "Live" = seen in the last {n(o && Math.round((o.live_window_s || 600) / 60))} minutes.
        Administrators only.
      </p>
      {ferr && <div className="card" style={{ color: "#dc2626" }}>Fleet: {ferr}</div>}
      <Fleet f={f} />
      <Mailboxes />
      {err && <div className="card" style={{ color: "#dc2626" }}>{err}</div>}
      {o && !src.readable && (
        <div className="card" style={{ color: "#b45309" }}>Activity is unknown, not zero: {txt(src.why)}</div>
      )}
      {o && (
        <p>{n(o.counts && o.counts.accounts)} accounts · <b>{n(o.counts && o.counts.live)} live now</b> ·
          {" "}{n(o.counts && o.counts.synthetic)} synthetic (our release gate)</p>
      )}
      {open && <Detail email={open} onClose={() => setOpen("")} />}
      <div style={{ overflowX: "auto" }}>
        <table className="tbl" style={{ width: "100%" }}>
          <thead><tr><th></th><th>email</th><th>Electronic</th><th>created</th><th>verified</th><th>last seen</th><th>requests</th><th>addresses</th><th>made</th></tr></thead>
          <tbody>{rows.map((u) => (
            <tr key={txt(u.email)} onClick={() => setOpen(txt(u.email))} style={{ cursor: "pointer" }}>
              <td>{u.live ? "🟢" : "⚪"}</td>
              <td>{txt(u.email)}{u.synthetic ? " · synthetic" : ""}</td>
              <td>{electronicOf(u.email, f) || "—"}</td>
              <td>{when(u.created)}</td><td>{u.verified ? "yes" : "no"}</td><td>{when(u.last_seen)}</td>
              <td>{n(u.requests)}</td><td>{n(u.addresses)}</td><td>{n(u.applications)}</td>
            </tr>))}</tbody>
        </table>
      </div>
    </div>
  );
}
