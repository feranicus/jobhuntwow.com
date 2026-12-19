import { useEffect, useRef, useState } from "react";
import { getJSON, postJSON, profileGet, profileAnswer, profileSkip, profileDelete, PROFILE_MD_URL } from "../api.js";
import "./ElectronicChat.css";

/* ELECTRONIC IN THE SITE (2026-12-14). A floating robot that opens a chat with Electronic, the job-search
   agent: the conversation, the OPEN QUESTIONS his running applications need answered (the same ones
   Telegram gets - for users who have no Telegram), and feedback on every job. Polls ONLY while open.
   Every backend value is coerced to text before it reaches JSX (rule 5). */

const POLL_MS = 8000;

function txt(v) {
  if (v === null || v === undefined) return "";
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  try { return JSON.stringify(v); } catch { return String(v); }
}

function RobotFace({ size = 44 }) {
  // An original face: a rounded visor head, one antenna with a beacon, two lens eyes, a speaker grille.
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <line x1="32" y1="5" x2="32" y2="14" stroke="#0f172a" strokeWidth="3" strokeLinecap="round" />
      <circle className="ec-beacon" cx="32" cy="5" r="4" fill="#f97316" />
      <rect x="9" y="14" width="46" height="40" rx="14" fill="#e2e8f0" stroke="#0f172a" strokeWidth="3" />
      <rect x="4" y="28" width="6" height="12" rx="3" fill="#0284c7" />
      <rect x="54" y="28" width="6" height="12" rx="3" fill="#0284c7" />
      <rect x="15" y="21" width="34" height="18" rx="9" fill="#0f172a" />
      <circle className="ec-eye" cx="25" cy="30" r="4.5" fill="#22d3ee" />
      <circle className="ec-eye" cx="39" cy="30" r="4.5" fill="#22d3ee" />
      <rect x="23" y="44" width="18" height="4" rx="2" fill="#0f172a" />
      <line x1="28" y1="44" x2="28" y2="48" stroke="#e2e8f0" strokeWidth="1.5" />
      <line x1="32" y1="44" x2="32" y2="48" stroke="#e2e8f0" strokeWidth="1.5" />
      <line x1="36" y1="44" x2="36" y2="48" stroke="#e2e8f0" strokeWidth="1.5" />
    </svg>
  );
}

const SENSITIVE_NOTE = "Only you answer this - Electronic never guesses it. 'Prefer not to say' is fine.";

function groupAnswers(answers) {
  const out = {};
  (Array.isArray(answers) ? answers : []).forEach(a => {
    const sec = txt(a && a.section) || "Your answers";
    (out[sec] = out[sec] || []).push(a);
  });
  return out;
}


export default function ElectronicChat() {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState("chat");
  // THE CONVERSATION LIVES ON THE SERVER (2026-12-14: his PC and his phone showed different histories).
  // Every device reads /api/electronic-chat/history; the greeting is shown only while it is empty.
  const [msgs, setMsgs] = useState([]);
  const lastId = useRef(0);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [questions, setQuestions] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [drafts, setDrafts] = useState({});
  const [detail, setDetail] = useState(null);
  const [note, setNote] = useState("");
  const bodyRef = useRef(null);
  // THE PROFILE (their candidate.md, built by Q&A with Electronic, 2026-12-14)
  const [profile, setProfile] = useState(null);
  const [pdraft, setPdraft] = useState("");
  const [pbusy, setPbusy] = useState(false);
  const [editKey, setEditKey] = useState("");
  const [review, setReview] = useState(false);
  const greeted = useRef(false);

  // ONE read at mount, for the launcher badge only (not a poll): is their profile incomplete?
  useEffect(() => {
    let alive = true;
    profileGet().then(d => { if (alive) setProfile(d || null); }).catch(() => {});
    return () => { alive = false; };
  }, []);

  // Any page opens the chat (Job Scout's 409 'profile_incomplete', the banners): openElectronic(mode)
  useEffect(() => {
    function onOpen(e) {
      const mode = txt(e && e.detail && e.detail.mode);
      setOpen(true);
      setDetail(null);
      setTab(mode === "profile" ? "profile" : mode === "questions" ? "questions" : mode === "jobs" ? "jobs" : "chat");
    }
    window.addEventListener("electronic:open", onOpen);
    return () => window.removeEventListener("electronic:open", onOpen);
  }, []);

  // first open with an incomplete profile: Electronic starts the Q&A instead of small talk
  useEffect(() => {
    if (open && !greeted.current && profile && profile.complete === false) {
      greeted.current = true;
      setTab("profile");
    }
  }, [open, profile]);

  // POLL ONLY WHILE OPEN: a closed launcher costs the server nothing.
  useEffect(() => {
    if (!open) return undefined;
    let alive = true;
    async function load() {
      try {
        const p = await profileGet();
        if (alive) setProfile(p || null);
      } catch { /* the profile tab says it could not be read */ }
      try {
        const q = await getJSON("/api/electronic-chat/questions");
        if (alive) setQuestions(Array.isArray(q && q.questions) ? q.questions : []);
      } catch { if (alive) setNote("questions could not be loaded"); }
      try {
        const j = await getJSON("/api/electronic-chat/jobs");
        if (alive) setJobs(Array.isArray(j && j.jobs) ? j.jobs : []);
      } catch { if (alive) setNote("jobs could not be loaded"); }
      await loadChat();       // the conversation rides the SAME poll - one timer, only while open
    }
    async function loadChat() {
      try {
        const h = await getJSON("/api/electronic-chat/history?after=" + encodeURIComponent(lastId.current));
        const add = Array.isArray(h && h.messages) ? h.messages : [];
        if (alive && add.length) mergeMsgs(add);
      } catch { if (alive) setNote("the conversation could not be loaded"); }
    }
    load();
    const t = setInterval(load, POLL_MS);
    return () => { alive = false; clearInterval(t); };
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (bodyRef.current) bodyRef.current.scrollTop = bodyRef.current.scrollHeight; }, [msgs, tab]);

  // merge server messages by id - a poll and a send can return the same row, and the order is the server's
  function mergeMsgs(add) {
    setMsgs((cur) => {
      const seen = new Set(cur.map((m) => m.id));
      const next = cur.concat(add.filter((m) => m && !seen.has(m.id)));
      next.sort((a, b) => Number(a.id) - Number(b.id));
      if (next.length) lastId.current = Math.max(lastId.current, Number(next[next.length - 1].id) || 0);
      return next;
    });
  }

  // ONE path for a sentence: the SERVER decides whether it is an action (skip / pause / resume / stop) and
  // performs it before any model speaks - the reply only says it happened when it did.
  async function send(override) {
    const text = txt(typeof override === "string" ? override : input).trim();
    if (!text || busy) return;
    setInput(""); setBusy(true);
    try {
      const r = await postJSON("/api/electronic-chat/say", { text });
      mergeMsgs(Array.isArray(r && r.messages) ? r.messages : []);
    } catch (e) {
      setNote("not sent: " + txt(e && e.message) + " - nothing was changed");
      setInput(text);
    } finally { setBusy(false); }
  }

  async function answer(q, value) {
    const a = txt(value).trim();
    if (!a) return;
    try {
      const r = await fetch("/api/electronic-chat/questions/" + encodeURIComponent(txt(q.id)) + "/answer", {
        method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ answer: a }),
      });
      if (!r.ok) { setNote("that question is no longer open"); return; }
      setQuestions(cur => cur.filter(x => x.id !== q.id));
      setDrafts(d => ({ ...d, [q.id]: "" }));
      setNote("Passed to the application.");
    } catch { setNote("the answer could not be sent - try again"); }
  }

  function profileChanged(r) {
    setProfile(r || null);
    window.dispatchEvent(new CustomEvent("electronic:profile-changed"));
  }

  async function answerProfile(key, value) {
    const a = txt(value).trim();
    if (!a || pbusy) return;
    setPbusy(true);
    try {
      profileChanged(await profileAnswer(key, a));
      setPdraft(""); setEditKey("");
    } catch (e) { setNote("that answer was not saved: " + txt(e && e.message)); }
    finally { setPbusy(false); }
  }

  async function skipProfile(key) {
    if (pbusy) return;
    setPbusy(true);
    try { profileChanged(await profileSkip(key)); setPdraft(""); }
    catch (e) { setNote("could not skip: " + txt(e && e.message)); }
    finally { setPbusy(false); }
  }

  async function deleteProfile(key) {
    if (!confirm("Delete this answer? Electronic will ask it again.")) return;
    try { profileChanged(await profileDelete(key)); }
    catch (e) { setNote("could not delete: " + txt(e && e.message)); }
  }

  async function openJob(j) {
    setDetail({ loading: true, title: txt(j.title) });
    try {
      const d = await getJSON("/api/autopilot/item/" + encodeURIComponent(txt(j.id)));
      setDetail(d && d.known ? d : { title: txt(j.title), missing: true });
    } catch { setDetail({ title: txt(j.title), missing: true }); }
  }

  return (
    <>
      {!open && (
        <button className="ec-launch" onClick={() => setOpen(true)} aria-label="Chat with Electronic" title="Chat with Electronic">
          <RobotFace size={46} />
          {profile && profile.complete === false && <span className="ec-badge" aria-label="profile not set up">!</span>}
        </button>
      )}
      {open && (
        <div className="ec-panel" role="dialog" aria-label="Electronic">
          <div className="ec-head">
            <RobotFace size={30} />
            <div className="ec-title"><b>Electronic</b><span>your job-application agent</span></div>
            <button className="ec-x" onClick={() => { setOpen(false); setDetail(null); }} aria-label="Close">×</button>
          </div>
          <div className="ec-tabs">
            <button className={tab === "chat" ? "on" : ""} onClick={() => setTab("chat")}>Chat</button>
            <button className={tab === "questions" ? "on" : ""} onClick={() => setTab("questions")}>
              Questions{questions.length ? " (" + questions.length + ")" : ""}
            </button>
            <button className={tab === "jobs" ? "on" : ""} onClick={() => { setTab("jobs"); setDetail(null); }}>Jobs</button>
            <button className={tab === "profile" ? "on" : ""} onClick={() => setTab("profile")}>
              Profile{profile && profile.complete === false ? " !" : ""}
            </button>
          </div>
          {note && <div className="ec-note" onClick={() => setNote("")}>{note}</div>}

          {tab === "chat" && (
            <>
              <div className="ec-body" ref={bodyRef}>
                {msgs.length === 0 && (
                  <div className="ec-msg bot">Hi, I'm Electronic. I apply to jobs for you. Ask me how any application went,
                    or tell me "skip &lt;company&gt;", "pause" or "resume" - I do it and say exactly what I did.</div>)}
                {msgs.map((m) => (
                  <div key={txt(m.id)} className={"ec-msg " + (m.role === "user" ? "me" : "bot")}>
                    {txt(m.content)}
                    {Array.isArray(m.choices) && m.choices.length > 0 && (
                      <div className="ec-choices">{m.choices.map((c, j) => (
                        <button key={j} className="ec-chip" disabled={busy}
                          onClick={() => send(txt(c && c.send))}>{j + 1}. {txt(c && c.label)}</button>))}</div>)}
                  </div>
                ))}
                {busy && <div className="ec-msg bot">…</div>}
              </div>
              <div className="ec-input">
                <input placeholder="Ask Electronic…" value={input} onChange={e => setInput(e.target.value)}
                  onKeyDown={e => e.key === "Enter" && send()} />
                <button onClick={send} disabled={busy}>{busy ? "…" : "Send"}</button>
              </div>
            </>
          )}

          {tab === "questions" && (
            <div className="ec-body">
              {questions.length === 0 && <div className="ec-empty">No application is waiting for you right now.</div>}
              {questions.map(q => (
                <div className="ec-card" key={txt(q.id)}>
                  {q.job && <div className="ec-job">{txt(q.job)}</div>}
                  <div className="ec-q">{txt(q.question)}</div>
                  {Array.isArray(q.options) && q.options.length > 0 && (
                    <div className="ec-opts">
                      {q.options.map((o, i) => <button key={i} onClick={() => answer(q, o)}>{txt(o)}</button>)}
                    </div>
                  )}
                  <div className="ec-input inline">
                    <input placeholder="Your answer" value={txt(drafts[q.id])}
                      onChange={e => setDrafts(d => ({ ...d, [q.id]: e.target.value }))}
                      onKeyDown={e => e.key === "Enter" && answer(q, drafts[q.id])} />
                    <button onClick={() => answer(q, drafts[q.id])}>Send</button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {tab === "profile" && (() => {
            const answered = Number(profile && profile.answered) || 0;
            const total = Number(profile && profile.total) || 0;
            const pct = total ? Math.min(100, Math.round(answered * 100 / total)) : 0;
            const nx = profile && profile.next;
            const ans = Array.isArray(profile && profile.answers) ? profile.answers : [];
            const groups = groupAnswers(ans);
            const opts = nx && Array.isArray(nx.options) ? nx.options : [];
            const showList = (profile && profile.complete) || review;
            return (
              <>
                <div className="ec-body" ref={bodyRef}>
                  {!profile && <div className="ec-empty">Your profile could not be read just now - try again in a minute.</div>}
                  {profile && (
                    <div className="ec-prog" title={answered + " of " + total + " answered"}>
                      <div className="ec-prog-bar"><span style={{ width: pct + "%" }} /></div>
                      <small>{answered} of {total} answered</small>
                    </div>
                  )}
                  {profile && !profile.complete && (
                    <div className="ec-msg bot">
                      Hi, I'm Electronic. Before I apply anywhere for you I need the answers job forms ask most -
                      one question at a time, asked once. Everything goes into your own profile (candidate.md), and every
                      answer you give me later is added to it, so you are never asked the same thing twice.
                    </div>
                  )}
                  {profile && !profile.complete && ans.slice(-3).map((a, i) => (
                    <div key={"a" + i}>
                      <div className="ec-msg bot dim">{txt(a.question)}</div>
                      <div className="ec-msg me">{txt(a.answer)}</div>
                    </div>
                  ))}
                  {profile && !profile.complete && nx && (
                    <div className="ec-msg bot ec-ask">
                      {nx.section && <div className="ec-sec">{txt(nx.section)}</div>}
                      <div>{txt(nx.question)}</div>
                      {nx.help && <small className="ec-help">{txt(nx.help)}</small>}
                      {nx.sensitive && <small className="ec-sensitive">🔒 {SENSITIVE_NOTE}</small>}
                      {txt(nx.type) === "portfolio" && <PortfolioAsk disabled={pbusy}
                        onDone={(msg) => answerProfile(txt(nx.key), msg)} />}
                      {opts.length > 0 && (
                        <div className="ec-opts">
                          {opts.map((o, i) => (
                            <button key={i} disabled={pbusy} onClick={() => answerProfile(txt(nx.key), o)}>{txt(o)}</button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                  {profile && profile.complete && (
                    <div className="ec-msg bot">
                      Your profile is ready - Electronic will use it on every application and keep learning from your answers.{" "}
                      <a href={PROFILE_MD_URL} download="candidate.md">Download candidate.md</a>
                    </div>
                  )}
                  {profile && Array.isArray(profile.rules) && profile.rules.length > 0 && (
                    <div className="ec-card">
                      <div className="ec-q">Your standing rules</div>
                      <ul>{profile.rules.map((r, i) => <li key={i}>{txt(r)}</li>)}</ul>
                    </div>
                  )}
                  {profile && !profile.complete && ans.length > 0 && (
                    <button className="ec-back" onClick={() => setReview(!review)}>{review ? "Hide my answers" : "Review my answers (" + ans.length + ")"}</button>
                  )}
                  {profile && showList && Object.keys(groups).map(sec => (
                    <div className="ec-card" key={sec}>
                      <div className="ec-q">{sec}</div>
                      {groups[sec].map(a => (
                        <div className="ec-ans" key={txt(a.key) || txt(a.question)}>
                          <div className="ec-ans-q">{txt(a.question)}</div>
                          {editKey === txt(a.key) ? (
                            <div className="ec-input inline">
                              <input autoFocus value={pdraft} onChange={e => setPdraft(e.target.value)}
                                onKeyDown={e => e.key === "Enter" && answerProfile(txt(a.key), pdraft)} />
                              <button onClick={() => answerProfile(txt(a.key), pdraft)} disabled={pbusy}>Save</button>
                              <button onClick={() => { setEditKey(""); setPdraft(""); }}>Cancel</button>
                            </div>
                          ) : (
                            <div className="ec-ans-a">
                              <span>{txt(a.answer)}</span>
                              <small>{txt(a.source)}</small>
                              <button onClick={() => { setEditKey(txt(a.key)); setPdraft(txt(a.answer)); }}>Edit</button>
                              <button onClick={() => deleteProfile(txt(a.key))}>Delete</button>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
                {profile && !profile.complete && nx && (
                  <div className="ec-input">
                    <input type={txt(nx.type) === "number" ? "number" : "text"} placeholder={opts.length ? "…or type your answer" : "Your answer"}
                      value={pdraft} onChange={e => setPdraft(e.target.value)}
                      onKeyDown={e => e.key === "Enter" && answerProfile(txt(nx.key), pdraft)} />
                    <button onClick={() => answerProfile(txt(nx.key), pdraft)} disabled={pbusy}>{pbusy ? "…" : "Send"}</button>
                    {!nx.required && <button className="ec-skip" onClick={() => skipProfile(txt(nx.key))} disabled={pbusy}>Skip</button>}
                  </div>
                )}
              </>
            );
          })()}

          {tab === "jobs" && !detail && (
            <div className="ec-body">
              {jobs.length === 0 && <div className="ec-empty">No jobs yet. Start a search in Job Scout.</div>}
              {jobs.map(j => (
                <button className="ec-row" key={txt(j.id)} onClick={() => openJob(j)}>
                  <span className="ec-row-t">{txt(j.title)}<small>{txt(j.company)}</small></span>
                  <span className={"ec-tag " + txt(j.result && j.result.tone)}>{txt((j.result && j.result.short) || (j.fit && j.fit.short) || j.state)}</span>
                </button>
              ))}
            </div>
          )}

          {tab === "jobs" && detail && (
            <div className="ec-body">
              <button className="ec-back" onClick={() => setDetail(null)}>← all jobs</button>
              <div className="ec-card">
                <div className="ec-q">{txt(detail.title)}{detail.company ? " - " + txt(detail.company) : ""}</div>
                {detail.loading && <div className="ec-empty">Loading…</div>}
                {detail.missing && <div className="ec-empty">This job could not be read.</div>}
                {detail.fit && <p><b>Fit:</b> {txt(detail.fit.why || detail.fit.short)}</p>}
                {detail.result && <p><b>Result:</b> {txt(detail.result.why || detail.result.short)}</p>}
                {detail.url && <p><a href={txt(detail.url)} target="_blank" rel="noreferrer">Open the posting</a></p>}
                {Array.isArray(detail.votes) && detail.votes.length > 0 && (
                  <ul>{detail.votes.map((v, i) => <li key={i}>{txt(v.model)}: {txt(v.score)} - {txt(v.why)}</li>)}</ul>
                )}
                {Array.isArray(detail.events) && detail.events.length > 0 && (
                  <div className="ec-log">{detail.events.slice(0, 15).map((e, i) => <div key={i}>{txt(e.line)}</div>)}</div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </>
  );
}


// THE PROJECT PORTFOLIO, ASKED IN ONBOARDING (2026-12-19). Upload -> the server PROPOSES the projects it
// found (portfolio.parse_text, every field his own words) -> he presses Save -> they are ADDED to his
// portfolio and the answer records how many. Pasting projects into the answer box works too.
function PortfolioAsk({ onDone, disabled }) {
  const [prop, setProp] = useState(null);
  const [msg, setMsg] = useState("");
  const upload = async (f) => {
    if (!f) return;
    setProp(null); setMsg("reading " + f.name + "…");
    const fd = new FormData(); fd.append("file", f);
    try {
      const r = await fetch("/api/electronic/portfolio/upload", { method: "POST", credentials: "include", body: fd });
      const d = await r.json();
      if (!r.ok || d.detail) { setMsg(txt(d.detail || ("upload failed (" + r.status + ")"))); return; }
      setProp({ name: txt(d.name || f.name), items: Array.isArray(d.proposed) ? d.proposed : [] });
      setMsg(Array.isArray(d.proposed) && d.proposed.length ? "" : (txt(d.note) || "no project found in that file"));
    } catch (e) { setMsg(txt(e && e.message ? e.message : e)); }
  };
  const save = async () => {
    try {
      const have = await getJSON("/api/electronic/portfolio");
      const items = [...(Array.isArray(have && have.items) ? have.items : []), ...prop.items];
      const r = await fetch("/api/electronic/portfolio", { method: "PUT", credentials: "include",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ items }) });
      const d = await r.json();
      if (!r.ok) { setMsg(txt(d.detail || ("save failed (" + r.status + ")"))); return; }
      onDone(prop.items.length + " project(s) saved from " + prop.name + " - " + (Number(d.count) || 0) + " in your portfolio");
      setProp(null);
    } catch (e) { setMsg(txt(e && e.message ? e.message : e)); }
  };
  return (
    <div className="ec-opts" style={{ flexDirection: "column", alignItems: "flex-start", gap: 6 }}>
      <input type="file" accept=".pdf,.docx,.doc,.txt,.md" disabled={disabled} onChange={(e) => upload(e.target.files && e.target.files[0])} />
      {prop && prop.items.length > 0 && (
        <>
          <small>Found {prop.items.length} project(s) in {prop.name}: {prop.items.slice(0, 6).map((i) => txt(i && i.title)).join("; ")}{prop.items.length > 6 ? "…" : ""}</small>
          <button disabled={disabled} onClick={save}>Save these {prop.items.length} project(s)</button>
        </>)}
      {msg && <small>{msg}</small>}
    </div>);
}
