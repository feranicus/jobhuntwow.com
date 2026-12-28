import { useEffect, useState } from "react";
import { getJSON, postJSON } from "../api.js";

// WHO CAN OPEN THE DOOR (2026-12-28, linkedin.py), his order: one button per person. It copies the message tailored for that person and opens the profile; he presses Message or Connect, pastes, sends.
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));
const safe = (u) => (/^https:\/\/www\.(linkedin|xing)\.com\//.test(txt(u)) ? txt(u) : "");
const SAID = { replied: ["#0d9488", "replied"], call: ["#16a34a", "call booked"], no: ["#64748b", "said no"] };
const MAIL = { sent: "email sent", bounced: "email came back", unknown: "email not known if sent", sending: "email not known if sent" };

export function Person({ jobId, p, onChange }) {
  const [msg, setMsg] = useState("");
  const [asked, setAsked] = useState("");
  const [sent, setSent] = useState(Number(p.sent) || 0);
  const [out, setOut] = useState(txt(p.outcome));
  const [busy, setBusy] = useState(false);
  const friend = txt(p.kind) === "friend";
  const who = friend ? txt(p.name) : txt(p.label);
  const mail = p.mail || {};
  const go = async (text, kind) => {
    let ok = true;
    try { await navigator.clipboard.writeText(txt(text)); } catch (e) { ok = false; }
    if (safe(p.url)) window.open(safe(p.url), "_blank", "noopener,noreferrer");
    setAsked(kind);
    setMsg(!ok ? "Could not copy. Open \"read the message\" and copy it there."
      : kind === "note" ? "Copied. On the profile: Connect, Add a note, paste, send."
      : "Copied. On the profile: Message, paste, attach the resume, send. No Message button? Use the invitation instead.");
  };
  const mark = async (what) => {
    try {
      const r = await postJSON("/api/electronic/linkedin/sent", { job_id: txt(jobId), who: txt(p.who), what });
      if (!r.ok) return;
      setAsked(""); setMsg("");
      if (what === "undo") { setSent(0); setOut(""); } else { setSent(sent || 1); if (SAID[what]) setOut(what); }
      if (onChange) onChange();
    } catch (e) { setMsg(txt(e && e.message)); }
  };
  const email = async () => {
    if (!confirm(`Send an email with resume and cover letter to ${txt(p.name)} (${who}) from your mailbox now?`)) return;
    setBusy(true);
    try { const r = await postJSON("/api/electronic/linkedin/email", { job_id: txt(jobId), slot: txt(p.slot) }); setMsg(txt(r.why) || (r.ok ? "Sent." : "Not sent.")); }
    catch (e) { setMsg(txt(e && e.message)); }
    setBusy(false);
  };
  return (
    <div style={{ borderTop: "1px solid #e2e8f0", padding: "8px 0" }}>
      <div><b>{friend ? "You know" : who}:</b> <a href={safe(p.url) || "#"} target="_blank" rel="noopener noreferrer">{txt(p.name)}</a> <span className="page-sub" style={{ margin: 0 }}>{txt(p.role)}</span>
        {txt(mail.state) && MAIL[txt(mail.state)] ? <span className="tag" style={{ marginLeft: 6 }} title={txt(mail.to)}>{MAIL[txt(mail.state)]}</span> : null}
        {sent ? <span className="tag" style={{ marginLeft: 6, color: (SAID[out] || ["#16a34a"])[0] }}>{(SAID[out] || ["", "LinkedIn message sent"])[1]}</span> : null}</div>
      {txt(p.wait) && !sent && <div style={{ color: "#b45309", fontSize: 12 }}>{txt(p.wait)}</div>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center", marginTop: 6 }}>
        {!sent && <>
          <button className="btn sm" onClick={() => go(p.text, "text")}>{friend ? `Ask ${txt(p.name).split(" ")[0]} for a referral` : `Send LinkedIn message to ${who}`}</button>
          {!friend && <button className="btn sm ghost" title="for a person you are not connected with: Connect, Add a note" onClick={() => go(p.note, "note")}>Send invitation to {who}</button>}
        </>}
        {!friend && !["sent", "unknown", "sending"].includes(txt(mail.state)) && <button className="btn sm ghost" disabled={busy} onClick={email}>Send email to {who}</button>}
        {txt(p.resume) && !sent && <a className="btn sm ghost" href={`/api/electronic/artifacts/${encodeURIComponent(txt(jobId))}/${encodeURIComponent(txt(p.resume))}`}>Resume to attach</a>}
        {sent && p.due && !out ? <button className="btn sm" onClick={() => go(p.follow, "follow")}>Send a reminder</button> : null}
        {sent && !out ? <><button className="btn sm ghost" onClick={() => mark("replied")}>Replied</button><button className="btn sm ghost" onClick={() => mark("call")}>Call booked</button><button className="btn sm ghost" onClick={() => mark("no")}>Said no</button></> : null}
        {sent ? <button className="btn sm ghost" onClick={() => mark("undo")}>Undo</button> : null}
      </div>
      {msg && <div className="page-sub" style={{ margin: "6px 0" }}>{msg}</div>}
      {asked && <div className="row" style={{ gap: 8, alignItems: "center" }}><b>Did you send it?</b>
        <button className="btn sm" onClick={() => mark(asked === "follow" ? "follow" : "sent")}>Yes, sent</button>
        <button className="btn sm ghost" onClick={() => { setAsked(""); setMsg(""); }}>Not yet</button></div>}
      <details><summary className="page-sub" style={{ margin: 0 }}>read the message</summary>
        <pre style={{ whiteSpace: "pre-wrap", fontSize: 12, border: "1px solid #e2e8f0", borderRadius: 8, padding: 10, margin: "6px 0" }}>{txt(p.text)}</pre>
        {!friend && <pre style={{ whiteSpace: "pre-wrap", fontSize: 12, border: "1px solid #e2e8f0", borderRadius: 8, padding: 10, margin: "6px 0" }}>{"Invitation: " + txt(p.note)}</pre>}</details>
    </div>);
}

// one job: VP or Head, HR director, hiring manager, and the people he knows there
export default function LinkedInPeople({ jobId }) {
  const [d, setD] = useState(null);
  const [msg, setMsg] = useState("");
  const [n, setN] = useState(0);
  useEffect(() => {
    let gone = false;
    if (jobId) getJSON("/api/electronic/linkedin/job/" + encodeURIComponent(txt(jobId))).then((x) => { if (!gone) setD(x); }).catch((e) => { if (!gone) setD({ error: txt(e && e.message) }); });
    return () => { gone = true; };
  }, [jobId, n]);
  const st = txt(((d || {}).search || {}).state);
  const looking = st === "waiting" || st === "running";
  useEffect(() => {
    if (!looking) return undefined;
    const t = setInterval(() => setN((x) => x + 1), 10000);
    return () => clearInterval(t);
  }, [looking]);
  if (!jobId || !d) return null;
  const list = Array.isArray(d.people) ? d.people : [], miss = Array.isArray(d.missing) ? d.missing : [];
  const find = async () => {
    try { const r = await postJSON("/api/electronic/linkedin/find", { job_id: txt(jobId) }); setMsg(txt(r.why)); setN((x) => x + 1); }
    catch (e) { setMsg(txt(e && e.message)); }
  };
  return (<div>
    <h4 style={{ margin: "14px 0 4px" }}>LinkedIn: write to the right person</h4>
    {txt(d.error) && <div className="page-sub">{txt(d.error)}</div>}
    {list.map((p) => <Person key={txt(p.who)} jobId={jobId} p={p} />)}
    {miss.length > 0 && <div style={{ borderTop: "1px solid #e2e8f0", padding: "8px 0" }}>
      <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <span className="page-sub" style={{ margin: 0 }}>Not found yet: {miss.map((m) => txt(m.label)).join(", ")}</span>
        {looking ? <b style={{ color: "#b45309" }}>{st === "running" ? "Exa.ai is looking for them now…" : "waiting for the search, it is next…"}</b>
          : d.can_search ? <button className="btn sm" onClick={find}>Find them on LinkedIn (AI search)</button> : null}
        {miss.map((m) => <a key={txt(m.slot)} className="btn sm ghost" href={safe(m.url) || "#"} target="_blank" rel="noopener noreferrer">Look for the {txt(m.label)} myself</a>)}
      </div>
      {!looking && txt((d.search || {}).result) && <div className="page-sub" style={{ margin: "4px 0" }}>Last search: {txt(d.search.result)}</div>}
      {msg && <div className="page-sub" style={{ margin: "4px 0" }}>{msg}</div>}
    </div>}
  </div>);
}

// every open card with somebody to write to
export function LinkedInTodo() {
  const [on, setOn] = useState(false);
  const [d, setD] = useState(null);
  const load = () => getJSON("/api/electronic/linkedin/todo").then(setD).catch((e) => setD({ error: txt(e && e.message) }));
  useEffect(() => { if (on) load(); }, [on]);
  const jobs = d && Array.isArray(d.jobs) ? d.jobs : [];
  return (<div style={{ marginTop: 6 }}>
    <button className="btn sm" onClick={() => setOn(!on)}>{on ? "Hide" : "LinkedIn messages to send"}</button>
    {on && !d && <span className="page-sub"> reading your contacts…</span>}
    {on && d && txt(d.error) && <span className="page-sub"> {txt(d.error)}</span>}
    {on && d && !txt(d.error) && <div style={{ maxHeight: 520, overflow: "auto" }}>
      <p className="page-sub">{Number(d.left) || 0} message(s) ready for {jobs.length} job(s) · sent {Number(d.sent) || 0} · replied {Number(d.replied) || 0} · calls {Number(d.calls) || 0}. Reminders first, then people you know. Nobody is asked twice in 3 weeks.</p>
      {jobs.map((j) => <div key={txt(j.job_id)} style={{ marginBottom: 12 }}><b>{txt(j.company)}</b> · {txt(j.title)}
        {(j.people || []).map((p) => <Person key={txt(p.who)} jobId={j.job_id} p={p} />)}</div>)}
    </div>}
  </div>);
}
