import { useEffect, useRef, useState } from "react";
import { deleteJSON, getJSON, patchJSON, postJSON } from "../api.js";
import LinkedInPeople, { LinkedInTodo } from "../components/LinkedInPeople.jsx";

/* Pipeline — the CRM view of the SAME rows the Tailor page writes and the apply engine updates.

   DRAG A CARD TO MOVE IT. He asked for exactly that: "I need to be able to move myself the jobs in
   pipeline but just moving them with my mouse". Native HTML5 drag-and-drop — no library, so there is
   nothing to keep up to date and nothing extra in the bundle.

   THE MOVE IS OPTIMISTIC AND REVERSIBLE: the card lands in the new column immediately (a board that
   waits for a round trip feels broken), the PATCH follows, and if the server refuses the card goes
   BACK where it was and the reason is printed. A UI that shows a state the database does not hold is
   the same defect as a log that claims a submit the site never confirmed.

   AND THE ONE-CLICK `rejected` LINK IS GONE. It sat next to `→ applied` on every card, and one
   mis-click is how a live application ended up in Rejected. Dragging is deliberate; a link is not.
   The `<select>` stays as the keyboard and touch path — dragging is not reachable without a mouse.

   Every value is coerced to text before it renders: a backend shape change must never white-screen
   the cabinet. */
/* THE LIFECYCLE, as he actually lives it (2026-09-18).
   `Applied` and `Submitted` were one event in two colours — the engine's "submitted" means the SITE
   confirmed the send, which is EVIDENCE about that event (a tick on the card), not a second step.
   And "Interview" is a season, not a stage: a board that cannot say which round you are in cannot
   tell you what to prepare tonight. */
const COLS = [
  ["tailored", "Tailored", "documents ready, not sent"],
  ["applied", "Applied", "sent to the employer"],
  ["hr_screen", "HR screen", "recruiter call"],
  ["tech", "Technical", "technical interview"],
  ["task", "Task / presentation", "take-home or panel presentation"],
  ["manager", "Hiring manager", "the manager you would report to"],
  ["final", "Final panel", "final round"],
  ["offer", "Offer", "offer on the table"],
  ["negotiation", "Contract negotiation", "money, start date, notice period, the paperwork"],
  ["signed", "Signed", "contract signed — the job is yours"],
  ["rejected", "Rejected", "closed"],
];
const STAGES = COLS.map(([k]) => k);
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));
const day = (ts) => (ts ? new Date(Number(ts) * 1000).toLocaleDateString() : "");
/* EXACTLY when, to the minute, with the timezone — he asked for "when exactly It was created time
   and full date". A relative "2 days ago" is not an answer to that. */
const stamp = (ts) =>
  ts
    ? new Date(Number(ts) * 1000).toLocaleString(undefined, {
        weekday: "short", year: "numeric", month: "short", day: "numeric",
        hour: "2-digit", minute: "2-digit", timeZoneName: "short",
      })
    : "—";
const dl = (jobId, f) =>
  `/api/electronic/artifacts/${encodeURIComponent(jobId)}/${encodeURIComponent(f)}`;

/* The posting's host, when the JD never carried an employer name. `(employer not recorded)` tells
   you nothing; `app.civi.co.il` at least tells you where it came from. */
function whoFrom(row) {
  const e = txt(row.employer).trim();
  if (e) return e;
  try {
    const h = new URL(txt(row.jd_url)).hostname.replace(/^www\./, "");
    return h || "(employer not recorded)";
  } catch {
    return "(employer not recorded)";
  }
}

export default function Pipeline() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("loading…");
  const [amt, setAmt] = useState(false);         // his account only: the server says so, and refuses everybody else
  const [amtDays, setAmtDays] = useState("0");
  const [over, setOver] = useState("");          // the column the pointer is currently above
  const [busy, setBusy] = useState("");          // the job_id being saved
  const [open, setOpen] = useState(null);        // the row shown in the details panel
  const [draft, setDraft] = useState({ employer: "", title: "" });
  const [panelNote, setPanelNote] = useState("");
  const [noteDraft, setNoteDraft] = useState({ body: "", kind: "note", when: "" });
  const [noteMsg, setNoteMsg] = useState("");
  const [attMsg, setAttMsg] = useState("");
  const [attLabel, setAttLabel] = useState("");
  const fileRef = useRef(null);
  const dragged = useRef(null);                  // {job_id, from}
  const didDrag = useRef(false);                 // a drag must never also count as a click

  async function load() {
    try {
      const r = await getJSON("/api/applications?days=365");
      const list = Array.isArray(r && r.applications) ? r.applications : [];
      setRows(list);
      setAmt(!!(r && r.report));
      setNote(
        list.length
          ? `${list.length} application${list.length === 1 ? "" : "s"} · drag a card to move it` +
            (r.incomplete ? ` · ${r.incomplete} record(s) cannot prove which resume went where` : "") +
            (r.older_rejected ? ` · ${r.older_rejected} older rejected card(s) not shown` : "")
          : "Nothing tracked yet — tailor a resume on the Tailor page and it lands here."
      );
    } catch (e) {
      setErr(txt((e && e.message) || e));
      setNote("");
    }
  }
  useEffect(() => {
    load();
    const job = new URLSearchParams(window.location.search).get("job");      // from a job's screen on Job Scout
    if (job) openCard(job);
  }, []);

  /* ONE move, whatever started it (drop or select). Optimistic, then verified, then reverted on
     failure — never left showing something the server did not accept. */
  async function move(jobId, to, from) {
    if (!jobId || !to || to === from || !STAGES.includes(to)) return;
    // REJECTED ASKS WHY (2026-12-17, his words): the reason goes on the card AND to Job Scout, which moves the job to
    // rejected too. Cancel = the card does not move.
    let note = "";
    if (to === "rejected") {
      const why = window.prompt("Why is this one rejected? (e.g. 'The employer rejected me', 'French jobs', 'Not my field') - Cancel keeps the card where it is", "");
      if (why === null) return;
      note = why.trim();
    }
    setErr("");
    setBusy(jobId);
    setRows((prev) => prev.map((r) => (txt(r.job_id) === jobId ? { ...r, stage: to } : r)));
    try {
      const r = await patchJSON(`/api/applications/${encodeURIComponent(jobId)}`, note ? { stage: to, note } : { stage: to });
      if (!r || txt(r.stage) !== to) throw new Error(txt(r && r.detail) || "the server did not accept the move");
      setRows((prev) => prev.map((x) => (txt(x.job_id) === jobId ? { ...x, ...r } : x)));
    } catch (e) {
      setRows((prev) => prev.map((r) => (txt(r.job_id) === jobId ? { ...r, stage: from } : r)));
      setErr("could not move that card — " + txt((e && e.message) || e) + " (it went back)");
    } finally {
      setBusy("");
    }
  }

  /* CLICK A CARD, SEE THE JOB. The list deliberately does not carry the job description (a board
     with fifty postings in it would ship megabytes); the single-row read does, so the panel asks
     for it. */
  async function openCard(id) {
    setPanelNote("loading…");
    setOpen({ job_id: id });
    try {
      const r = await getJSON(`/api/applications/${encodeURIComponent(id)}`);
      setOpen(r);
      setDraft({ employer: txt(r.employer), title: txt(r.title) });
      setNoteDraft({ body: "", kind: "note", when: "" });
      setNoteMsg("");
      setAttMsg("");
      setAttLabel("");
      setPanelNote("");
    } catch (e) {
      setPanelNote("could not load it — " + txt((e && e.message) || e));
    }
  }

  /* HIS WORD BEATS OUR GUESS. The employer and the role are the only two fields a person can know
     better than the record does; everything else on a row is evidence and stays read-only. */
  async function saveDraft() {
    if (!open || !open.job_id) return;
    setPanelNote("saving…");
    try {
      const r = await patchJSON(`/api/applications/${encodeURIComponent(open.job_id)}`, {
        employer: draft.employer, title: draft.title,
      });
      setOpen({ ...open, ...r });
      setRows((prev) => prev.map((x) => (txt(x.job_id) === txt(open.job_id) ? { ...x, ...r } : x)));
      setPanelNote("saved");
    } catch (e) {
      setPanelNote("not saved — " + txt((e && e.message) || e));
    }
  }

  /* READ THE POSTING AGAIN. For the cards written before the sniff understood how postings are
     worded: same ladder, same guard — a name the posting does not contain is refused. */
  async function reread() {
    if (!open || !open.job_id) return;
    setPanelNote("reading the job description…");
    try {
      const r = await postJSON(`/api/applications/${encodeURIComponent(open.job_id)}/reread`, {});
      setOpen({ ...open, ...r });
      setDraft({ employer: txt(r.employer), title: txt(r.title) });
      setRows((prev) => prev.map((x) => (txt(x.job_id) === txt(open.job_id) ? { ...x, ...r } : x)));
      const info = r.reread || {};
      setPanelNote(info.found
        ? `read from the ${info.source === "text" ? "job description" : info.source === "llm"
            ? "job description (model, checked against the text)" : "posting address"}`
        : "the posting does not name an employer anywhere — type it yourself above");
    } catch (e) {
      setPanelNote("could not re-read it — " + txt((e && e.message) || e));
    }
  }

  /* HIS UPDATES ON THIS APPLICATION. A note is TESTIMONY — what he was told, when the next
     interview is — and it is kept apart from the correlated email below, which is EVIDENCE the
     mailbox found. The panel never merges the two, and neither one moves the card. */
  async function addNote() {
    if (!open || !open.job_id) return;
    const body = txt(noteDraft.body).trim();
    if (!body) { setNoteMsg("type the update first"); return; }
    setNoteMsg("saving…");
    try {
      const r = await postJSON(`/api/applications/${encodeURIComponent(open.job_id)}/notes`, {
        body, kind: noteDraft.kind, when: noteDraft.when,
      });
      setOpen({ ...open, ...r });
      setRows((prev) => prev.map((x) => (txt(x.job_id) === txt(open.job_id) ? { ...x, ...r } : x)));
      setNoteDraft({ body: "", kind: "note", when: "" });
      // A DATE WE COULD NOT READ IS SAID OUT LOUD. The note is kept either way; it is not silently
      // given today's date, because an invented date on a record is worse than no date.
      setNoteMsg(r.when_read === false
        ? "saved — but the date could not be read, so it was left off"
        : "saved");
    } catch (e) {
      setNoteMsg("not saved — " + txt((e && e.message) || e));
    }
  }

  async function removeNote(noteId) {
    if (!open || !open.job_id) return;
    setNoteMsg("removing…");
    try {
      const r = await deleteJSON(
        `/api/applications/${encodeURIComponent(open.job_id)}/notes/${encodeURIComponent(noteId)}`);
      setOpen({ ...open, ...r });
      setNoteMsg("removed");
    } catch (e) {
      setNoteMsg("not removed — " + txt((e && e.message) || e));
    }
  }

  /* FILES THAT BELONG TO THIS JOB — the interview transcript, the deck they sent, the take-home.
     Uploaded with plain FormData (no library), and the server reads the text out of it ONCE so a
     .pptx or a .vtt is searchable rather than a pile of bytes. A file it cannot read is still
     kept, and the reason is printed beside it. */
  async function uploadAttachment(f) {
    if (!open || !open.job_id || !f) return;
    setAttMsg(`uploading ${txt(f.name)}…`);
    try {
      const fd = new FormData();
      fd.append("file", f);
      fd.append("label", attLabel);
      const res = await fetch(
        `/api/applications/${encodeURIComponent(open.job_id)}/attachments`,
        { method: "POST", credentials: "include", body: fd });
      const j = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(txt(j.detail) || `HTTP ${res.status}`);
      setOpen({ ...open, ...j });
      setRows((prev) => prev.map((x) => (txt(x.job_id) === txt(open.job_id) ? { ...x, ...j } : x)));
      setAttLabel("");
      if (fileRef.current) fileRef.current.value = "";
      const added = j.added || {};
      // WHAT WE COULD AND COULD NOT READ IS SAID OUT LOUD, not left for him to infer from a zero.
      setAttMsg(added.has_text
        ? `${txt(added.name)} — ${added.words} words of text read from it`
        : `${txt(added.name)} — kept, but ${txt(added.text_note) || "no text could be read"}`);
    } catch (e) {
      setAttMsg("not uploaded — " + txt((e && e.message) || e));
    }
  }

  async function removeAttachment(name) {
    if (!open || !open.job_id) return;
    setAttMsg("removing…");
    try {
      const r = await deleteJSON(
        `/api/applications/${encodeURIComponent(open.job_id)}/attachments/${encodeURIComponent(name)}`);
      setOpen({ ...open, ...r });
      setAttMsg("removed");
    } catch (e) {
      setAttMsg("not removed — " + txt((e && e.message) || e));
    }
  }

  function onDrop(ev, to) {
    ev.preventDefault();
    setOver("");
    const d = dragged.current || {};
    const id = d.job_id || txt(ev.dataTransfer && ev.dataTransfer.getData("text/plain"));
    dragged.current = null;
    move(id, to, d.from);
  }

  return (
    <>
      <h1 className="page-h">Pipeline</h1>
      <p className="page-sub">
        Every application, from the job description to the documents we sent. This is the same
        record the end-of-day digest reports. <b>Drag a card into another column to move it.</b>
      </p>
      <Rebuild />
      {amt && (
        <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center", margin: "10px 0" }}>
          <a className="btn sm" href={`/api/applications/report/arbeitsagentur?days=${amtDays}`} target="_blank" rel="noopener noreferrer"
            title="a PDF in German: company, position, when it was sent, how many emails, status. Print or save it, nothing is sent to anybody.">Print report to Arbeitsagentur</a>
          <select value={amtDays} onChange={(e) => setAmtDays(e.target.value)} aria-label="period of the report">
            <option value="0">all applications</option><option value="30">last 30 days</option><option value="90">last 90 days</option>
          </select>
        </div>)}
      {err && <div className="err">{err}</div>}
      {note && <p className="muted">{note}</p>}
      {/* THE BOARD IS ITS OWN SCROLL AREA (2026-12-14): it used to grow with its tallest column, so
          the horizontal scrollbar sat at the very bottom of the PAGE and the stages past "Hiring
          manager" were out of reach without scrolling all the way down. Fixed height = the
          viewport; the scrollbar is the board's, always on screen. */}
      <div className="kan" role="region" aria-label="pipeline board - scroll sideways for more stages">
        {COLS.map(([key, label, hint]) => {
          const cards = rows.filter((r) => txt(r.stage) === key);
          return (
            <div
              className={"kcol" + (over === key ? " kdrop" : "")}
              key={key}
              onDragOver={(ev) => { ev.preventDefault(); if (over !== key) setOver(key); }}
              onDragEnter={(ev) => ev.preventDefault()}
              onDragLeave={() => setOver((o) => (o === key ? "" : o))}
              onDrop={(ev) => onDrop(ev, key)}
            >
              <h4 title={hint}>{label} {cards.length ? `(${cards.length})` : ""}</h4>
              {/* the column scrolls INSIDE itself, so the board's own horizontal scrollbar stays on screen */}
              <div className="kbody">
              {cards.map((r) => {
                const id = txt(r.job_id);
                return (
                  <div
                    className={"kcard" + (busy === id ? " ksaving" : "")}
                    key={id}
                    draggable
                    title="drag me to another column"
                    onClick={() => { if (!didDrag.current) openCard(id); }}
                    onDragStart={(ev) => {
                      didDrag.current = true;
                      dragged.current = { job_id: id, from: key };
                      try {
                        ev.dataTransfer.setData("text/plain", id);
                        ev.dataTransfer.effectAllowed = "move";
                      } catch { /* older browsers: the ref above still carries it */ }
                    }}
                    onDragEnd={() => {
                      dragged.current = null; setOver("");
                      // let the click that ends a drag pass by before re-arming
                      setTimeout(() => { didDrag.current = false; }, 0);
                    }}
                  >
                    <b>{whoFrom(r)}{r.confirmed ? <span title="the site confirmed this submission"
                        style={{ color: "var(--green)", marginLeft: 6 }}>✓</span> : null}</b>
                    <small>{txt(r.title) || "(role not recorded)"}</small>
                    <br />
                    <small>
                      {r.jd_url ? (
                        <a href={txt(r.jd_url)} target="_blank" rel="noreferrer"
                           draggable={false} onClick={(e) => e.stopPropagation()}>the posting</a>
                      ) : r.jd_chars ? (
                        `pasted JD · ${txt(r.jd_chars)} chars`
                      ) : (
                        <span style={{ color: "#b91c1c" }}>no job description on record</span>
                      )}
                      {r.ats ? ` · ${txt(r.ats)}` : ""}
                      {r.sent_ts ? ` · sent ${day(r.sent_ts)}` : ""}
                    </small>
                    <br />
                    <small className="kfile" style={{ color: "var(--green)" }}>
                      {txt(r.resume_file) || (Array.isArray(r.files) && r.files.length
                        ? r.files.map(txt).join(", ")
                        : "no document on record")}
                    </small>
                    <br />
                    {/* keyboard + touch path. Dragging is a mouse gesture; this is the same move. */}
                    <select
                      className="kmove"
                      value={key}
                      disabled={busy === id}
                      onChange={(ev) => move(id, ev.target.value, key)}
                      aria-label={"move " + whoFrom(r) + " to another stage"}
                    >
                      {COLS.map(([k, lab]) => (
                        <option key={k} value={k}>{k === key ? `— ${lab} —` : `move to ${lab}`}</option>
                      ))}
                    </select>
                    {!r.correlated && (
                      <small style={{ color: "#b91c1c", display: "block", marginTop: 4 }}>
                        incomplete: cannot prove which resume went to this posting
                      </small>
                    )}
                  </div>
                );
              })}
              {!cards.length && <small className="muted">drop here</small>}
              </div>
            </div>
          );
        })}
      </div>

      {open && (
        <div className="jdrawer" onClick={(e) => { if (e.target === e.currentTarget) setOpen(null); }}>
          <div className="jpanel">
            <button className="jclose" onClick={() => setOpen(null)} aria-label="close">×</button>
            <h3>{txt(open.employer) || whoFrom(open) || "this application"}</h3>
            <p className="muted">{txt(open.title) || "(role not recorded)"}</p>

            <div className="jgrid">
              <span>created</span><b>{stamp(open.created_ts)}</b>
              <span>sent</span><b>{open.sent_ts ? stamp(open.sent_ts) : "not sent yet"}</b>
              <span>last change</span><b>{stamp(open.updated_ts)}</b>
              <span>stage</span><b>{txt(open.stage)}</b>
              <span>ATS</span><b>{txt(open.ats) || "—"}</b>
              <span>employer from</span><b>{txt(open.employer_source) || "—"}</b>
              <span>record</span><b><code>{txt(open.job_id)}</code></b>
            </div>

            <LinkedInPeople key={"li" + txt(open.job_id)} jobId={txt(open.job_id)} />
            <Prepare key={txt(open.job_id)} id={txt(open.job_id)} />

            <h4>Correct the details</h4>
            <div className="jedit">
              <input value={draft.employer} placeholder="employer"
                     onChange={(e) => setDraft({ ...draft, employer: e.target.value })} />
              <input value={draft.title} placeholder="role"
                     onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
              <button className="btn" onClick={saveDraft}>Save</button>
              <button className="btn ghost" onClick={reread}>Re-read the posting</button>
            </div>
            {panelNote && <p className="muted">{panelNote}</p>}

            <h4>Documents</h4>
            <OldPapers key={"old-" + txt(open.job_id)} card={open} again={openCard} />
            <div>
              {(Array.isArray(open.files) ? open.files : []).map((f) => (
                <a key={txt(f)} className="btn ghost" style={{ marginRight: 8, marginBottom: 6 }}
                   href={dl(txt(open.job_id), txt(f))}>⬇ {txt(f)}</a>
              ))}
              {!(open.files || []).length && <small className="muted">no document on record</small>}
            </div>

            {/* FILES ABOUT THIS JOB. Separate from Documents above, which are the ones WE
                generated: these are what he received or recorded — a transcript, their deck, the
                take-home task. The server reads the text out of each one so it is searchable. */}
            <h4>Files for this application</h4>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <input type="file" ref={fileRef}
                     onChange={(e) => uploadAttachment(e.target.files && e.target.files[0])} />
              <input value={attLabel} placeholder="what is it? (optional)"
                     onChange={(e) => setAttLabel(e.target.value)} />
            </div>
            <p className="muted" style={{ fontSize: 12, marginTop: 4 }}>
              transcript (.txt .vtt .srt) · deck (.pptx) · document (.pdf .docx) · sheet (.xlsx) ·
              image — up to 25 MB
            </p>
            {attMsg && <p className="muted">{attMsg}</p>}
            <div>
              {(open.attachments || []).map((a) => (
                <div key={txt(a.att_id)} style={{
                  borderLeft: "3px solid var(--line, #26314a)", paddingLeft: 10, marginBottom: 10,
                }}>
                  <div>
                    <a href={`/api/applications/${encodeURIComponent(txt(open.job_id))}/attachments/${encodeURIComponent(txt(a.name))}`}>
                      ⬇ {txt(a.name)}
                    </a>
                    {a.label ? <span className="muted"> — {txt(a.label)}</span> : null}
                  </div>
                  <div style={{ fontSize: 11, color: "var(--muted)" }}>
                    {stamp(a.ts)} · {Math.max(1, Math.round(Number(a.bytes || 0) / 1024))} KB
                    {a.chars > 0
                      ? ` · ${a.words} words read`
                      : ` · ${txt(a.text_note) || "no text read"}`}
                    {" · "}
                    <a role="button" tabIndex={0} style={{ cursor: "pointer" }}
                       onClick={() => removeAttachment(txt(a.name))}>remove</a>
                  </div>
                </div>
              ))}
              {!(open.attachments || []).length && (
                <small className="muted">nothing attached yet</small>
              )}
            </div>

            {/* HIS OWN UPDATES. Testimony, not evidence: what the recruiter said, when the next
                interview is. Kept in its own table and shown under its own heading so that what he
                SAID can never be mistaken for what we FOUND. Nothing here moves the card. */}
            <h4>Updates</h4>
            <div className="jedit" style={{ gridTemplateColumns: "1fr" }}>
              <textarea rows={3} value={noteDraft.body}
                        placeholder="what happened — e.g. second interview with the hiring manager, they asked for references"
                        onChange={(e) => setNoteDraft({ ...noteDraft, body: e.target.value })} />
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center",
                          marginTop: 6 }}>
              <select value={noteDraft.kind}
                      onChange={(e) => setNoteDraft({ ...noteDraft, kind: e.target.value })}>
                <option value="note">note</option>
                <option value="interview">interview</option>
                <option value="call">call</option>
                <option value="task">task</option>
                <option value="followup">follow-up</option>
                <option value="offer">offer</option>
              </select>
              <input type="date" value={noteDraft.when} title="the date this is about (optional)"
                     onChange={(e) => setNoteDraft({ ...noteDraft, when: e.target.value })} />
              <button className="btn" onClick={addNote}>Add update</button>
              {noteMsg && <small className="muted">{noteMsg}</small>}
            </div>
            <div style={{ marginTop: 10 }}>
              {(open.notes || []).map((n) => (
                <div key={txt(n.note_id)} style={{
                  borderLeft: "3px solid var(--accent, #4c8dff)", paddingLeft: 10, marginBottom: 10,
                }}>
                  <div style={{ fontSize: 12, color: "var(--muted)" }}>
                    {stamp(n.ts)}{n.kind && n.kind !== "note" ? ` · ${txt(n.kind)}` : ""}
                    {n.when_ts ? ` · for ${day(n.when_ts)}` : ""}
                    {" · "}
                    <a role="button" tabIndex={0} style={{ cursor: "pointer" }}
                       onClick={() => removeNote(txt(n.note_id))}>remove</a>
                  </div>
                  <div style={{ whiteSpace: "pre-wrap" }}>{txt(n.body)}</div>
                </div>
              ))}
              {!(open.notes || []).length && (
                <small className="muted">no updates yet — add the first one above</small>
              )}
            </div>

            {/* WHAT THIS EMPLOYER HAS SAID. Correlated from the mailbox, with the evidence that
                linked each message, and a link straight into Gmail. The label (rejection /
                interview / offer) is a reading of the subject line and is shown, never acted on —
                nothing here moves the card.

                THE HEADING IS ALWAYS HERE, and an empty list is never left to speak for itself:
                "nothing has arrived" and "the mailbox is not connected" look identical on screen
                and mean opposite things, so the panel says which one it is. */}
            <h4>Emails about this application</h4>
            {!(open.mails || []).length && (
              <p className="muted" style={{ fontSize: 13 }}>
                {open.mail_status && open.mail_status.configured
                  ? "no email has matched this application yet — a message is filed here when the employer, the ATS domain or the posting id matches."
                  : txt((open.mail_status || {}).why)
                    || "the mailbox is not connected yet, so nothing has been read."}
              </p>
            )}
            {(open.mails || []).length > 0 && (
              <>
                <div>
                  {(open.mails || []).map((m) => (
                    <div key={txt(m.msg_id)} style={{
                      borderLeft: "3px solid var(--line, #26314a)", paddingLeft: 10,
                      marginBottom: 10,
                    }}>
                      <div style={{ fontSize: 12, color: "var(--muted)" }}>
                        {m.ts ? new Date(Number(m.ts) * 1000).toLocaleString() : ""}
                        {m.kind && m.kind !== "mail" ? ` · ${txt(m.kind)}` : ""}
                      </div>
                      <div><b>{txt(m.subject) || "(no subject)"}</b></div>
                      <div style={{ fontSize: 12 }}>{txt(m.from)}</div>
                      <div style={{ fontSize: 12, color: "var(--muted)" }}>{txt(m.snippet)}</div>
                      <div style={{ fontSize: 11, color: "var(--muted)" }}>
                        matched because: {(m.evidence || []).map(txt).join("; ") || "—"}
                      </div>
                      {m.url && (
                        <a href={txt(m.url)} target="_blank" rel="noreferrer"
                           style={{ fontSize: 12 }}>open in Gmail →</a>
                      )}
                    </div>
                  ))}
                </div>
              </>
            )}

            <h4>Job description</h4>
            {open.jd_url && (
              <p><a href={txt(open.jd_url)} target="_blank" rel="noreferrer">{txt(open.jd_url)}</a></p>
            )}
            <pre className="jdtext">
              {txt(open.jd_text) || (open.jd_url ? "(a link only — nothing was pasted)"
                                                 : "(no job description on record)")}
            </pre>
          </div>
        </div>
      )}
    </>
  );
}

// THE CARD SAYS IT ITSELF (2026-12-27, his words on a rejected card of 12 Dec: "this is super old resume and cover letter version").
function OldPapers({ card, again }) {
  const o = card.old_papers || {};
  const why = Array.isArray(o.why) ? o.why : [];
  const id = txt(card.job_id);
  const [note, setNote] = useState("");
  useEffect(() => {
    if (!o.redoing) return undefined;
    const t = setTimeout(() => again(id), 8000);
    return () => clearTimeout(t);
  }, [card]);
  const go = async () => {
    setNote("");
    try {
      const r = await postJSON(`/api/electronic/rebuild/card/${encodeURIComponent(id)}`, {});
      if (r.ok) again(id); else setNote("It could not be started. Is it being written already?");
    } catch (e) { setNote(txt(e?.message || e)); }
  };
  if (o.redoing) return <p className="muted">New resume and cover letter are being written from your current CV. It takes a few minutes.</p>;
  if (!why.length) return null;
  if (o.sent) return <p className="muted">These are the documents the employer got. They are older than your current CV.</p>;
  return (
    <div style={{ borderLeft: "3px solid #d97706", padding: "8px 12px", marginBottom: 10 }}>
      <b>OLD VERSION.</b> Made {day(card.created_ts)}, before your current CV. It is not used for any application.{" "}
      <button className="btn sm" onClick={go}>Write new ones</button>
      {card.redo_failed ? <div className="muted">The last try failed: {txt(card.redo_failed)}</div> : null}
      {note ? <div className="muted">{note}</div> : null}
    </div>
  );
}

// OLD DOCUMENTS ARE REBUILT ON THE SERVER (2026-12-20, rebuild.py): every unsent card made before the header /
// top-5 / US fixes gets new documents in place - automatically every 30 min, or now with this button. Nothing is sent.
function Rebuild() {
  const [s, setS] = useState(null);
  const load = async () => { try { setS(await getJSON("/api/electronic/rebuild")); } catch (e) { setS({ note: txt(e?.message || e) }); } };
  const running = !!(s && s.running);
  useEffect(() => { load(); const t = setInterval(load, running ? 4000 : 15000); return () => clearInterval(t); }, [running]);
  const [showLog, setShowLog] = useState(false);
  if (!s) return null;
  const stale = Number(s.stale_now) || 0;
  const start = async () => {
    if (!confirm(`Rebuild the documents of ${stale} unsent card(s) made before the fixes (name and 'Application for' header, top-5 letter, your US paragraph and address on US jobs)? Each card keeps its place; nothing is sent.`)) return;
    try { setS(await postJSON("/api/electronic/rebuild", {})); } catch (e) { setS({ ...s, note: txt(e?.message || e) }); }
  };
  const last = (s.items || []).slice(-1)[0];
  return (
    <div className="card" style={{ margin: "6px 0 12px", padding: "10px 14px" }}>
      {s.running
        ? <span>Rebuilding old documents: <b>{Number(s.done) || 0}</b> done, {Number(s.failed) || 0} failed, {Number(s.left) || 0} left{s.current ? ` - now: ${txt(s.current)}` : ""}</span>
        : stale > 0
          ? <span><b>{stale}</b> unsent card(s) still have OLD documents. <button className="btn sm" onClick={start}>Rebuild them now</button> (it also runs by itself every 30 min)</span>
          : <span className="muted">Every unsent card has current documents.</span>}
      {!s.running && s.finished > 0 && <div className="muted">Last run, {new Date(Number(s.finished) * 1000).toLocaleTimeString()}: <b>{Number(s.done) || 0} rebuilt</b>, {Number(s.failed) || 0} failed (the log below says why for each).</div>}
      {s.note && <div className="muted">{txt(s.note)}</div>}
      {last && <div className="muted">last: {txt(last.title) || "(no title)"} - {txt(last.company) || "(no employer)"}: {last.ok ? "rebuilt" : "NOT rebuilt - " + txt(last.why)}</div>}
      {Number(s.skipped) > 0 && !s.running && <div className="muted">{Number(s.skipped)} card(s) failed before and are skipped by the automatic rounds - "Rebuild them now" tries them again.</div>}
      <Baseline />
      <Contacts />
      <Works />
      <div className="row" style={{ gap: 10, marginTop: 6 }}>
        <button className="btn sm ghost" onClick={() => setShowLog(!showLog)}>{showLog ? "Hide" : "Show"} the rebuild log</button>
        <a className="btn sm ghost" href="/api/electronic/rebuild/log">Download the log</a>
      </div>
      {showLog && <pre style={{ maxHeight: 260, overflow: "auto", fontSize: 12, background: "#0f172a", color: "#e2e8f0",
        padding: 10, borderRadius: 8, marginTop: 6, whiteSpace: "pre-wrap" }}>{txt(s.log) || "(nothing logged yet)"}</pre>}
    </div>
  );
}

// HIS BASELINE RESUME FOR EVERY JOB (2026-12-20, baseline.py): which file every tailor leads with, and a way to
// replace it. A new baseline makes every unsent card old, so the rebuild redoes them all.
function Baseline() {
  const [b, setB] = useState(null);
  const [msg, setMsg] = useState("");
  const load = async () => { try { setB(await getJSON("/api/electronic/baseline")); } catch (e) { setB({}); } };
  useEffect(() => { load(); }, []);
  const up = async (ev) => {
    const f = ev.target.files && ev.target.files[0];
    if (!f) return;
    setMsg("reading " + f.name + "…");
    const fd = new FormData(); fd.append("file", f);
    try {
      const r = await fetch("/api/electronic/baseline", { method: "POST", credentials: "include", body: fd });
      const j = await r.json();
      if (!r.ok) { setMsg(txt(j.detail || "upload failed")); return; }
      setMsg(`stored - ${Number(j.roles) || 0} role(s) read. Every unsent card will be rebuilt from it.`); load();
    } catch (e) { setMsg(txt(e?.message || e)); }
  };
  return (
    <div className="muted" style={{ marginTop: 6 }}>
      Baseline resume for every job: {b && b.name ? <b>{txt(b.name)}</b> : <i>none yet</i>}
      {b && b.roles ? ` (${Number(b.roles)} roles - kept exactly, only the wording is tailored)` : ""} ·{" "}
      <label style={{ cursor: "pointer", textDecoration: "underline" }}>{b && b.name ? "replace" : "upload"}
        <input type="file" accept=".pdf,.docx,.txt,.md" onChange={up} style={{ display: "none" }} /></label>
      {msg && <span> · {msg}</span>}
      {b && Array.isArray(b.gaps) && b.gaps.length > 0 && <div style={{ color: "#b45309" }}>Your resume does not say what you did from {b.gaps.map(txt).join(", ")}. A recruiter will ask: add one line about it.</div>}
    </div>
  );
}

// ONE PAGE BEFORE THE CALL AND THE INTERVIEW (2026-12-26, approach.py): what they need, what to ask, his case, and whom he knows there.
function Prepare({ id }) {
  const [d, setD] = useState(null);
  const [msg, setMsg] = useState("");
  const load = async () => {
    setMsg("reading…");
    try { setD(await getJSON("/api/electronic/prepare/" + encodeURIComponent(id))); setMsg(""); } catch (e) { setMsg(txt(e?.message || e)); }
  };
  const copy = async (t) => { try { await navigator.clipboard.writeText(t); setMsg("copied"); } catch (e) { setMsg("could not copy: select the text and copy it yourself"); } };
  if (!d) return <p><button className="btn" onClick={load}>Prepare for the call or interview</button> <span className="muted">{msg}</span></p>;
  return (
    <div>
      <h4>Prepare for the call or interview</h4>
      {(d.sections || []).map((s) => (
        <div key={txt(s.head)} style={{ marginBottom: 10 }}>
          <b>{txt(s.head)}</b>
          {s.note && <div className="muted" style={{ fontSize: 12 }}>{txt(s.note)}</div>}
          <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>{(s.lines || []).map((l, i) => <li key={i}>{txt(l)}</li>)}</ul>
        </div>))}
      {(d.known || []).map((k) => (
        <details key={txt(k.name) + txt(k.position)} style={{ marginBottom: 8 }}>
          <summary><b>Write to {txt(k.name)}</b>{k.position ? `, ${txt(k.position)}` : ""}{k.url && <> · <a href={txt(k.url)} target="_blank" rel="noreferrer">profile</a></>}</summary>
          <div className="muted" style={{ fontSize: 12 }}>1. Ask first:</div>
          <pre className="jdtext" style={{ whiteSpace: "pre-wrap" }}>{txt(k.ask)}</pre><button className="btn sm ghost" onClick={() => copy(txt(k.ask))}>Copy</button>
          <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>2. After a yes, send this at once. It only has to be forwarded:</div>
          <pre className="jdtext" style={{ whiteSpace: "pre-wrap" }}>{txt(k.forward)}</pre><button className="btn sm ghost" onClick={() => copy(txt(k.forward))}>Copy</button>
        </details>))}
      {msg && <p className="muted">{msg}</p>}
    </div>
  );
}

// WHO HE KNOWS (2026-12-26, network.py): LinkedIn's own export of his contacts. The site writes to nobody in it.
function Contacts() {
  const [c, setC] = useState(null);
  const [msg, setMsg] = useState("");
  const load = async () => { try { setC(await getJSON("/api/electronic/contacts")); } catch (e) { setC({}); } };
  useEffect(() => { load(); }, []);
  const up = async (ev) => {
    const f = ev.target.files && ev.target.files[0];
    if (!f) return;
    setMsg("reading " + f.name + "…");
    const fd = new FormData(); fd.append("file", f);
    try {
      const r = await fetch("/api/electronic/contacts", { method: "POST", credentials: "include", body: fd });
      const j = await r.json();
      if (!r.ok) { setMsg(txt(j.detail || "upload failed")); return; }
      setMsg(`${Number(j.count) || 0} contacts stored`); load();
    } catch (e) { setMsg(txt(e?.message || e)); }
  };
  const forget = async () => {
    if (!confirm("Delete the stored contact list?")) return;
    try { await postJSON("/api/electronic/contacts/forget", {}); setMsg("deleted"); load(); } catch (e) { setMsg(txt(e?.message || e)); }
  };
  const cards = (c && Array.isArray(c.cards)) ? c.cards : [];
  return (
    <div className="muted" style={{ marginTop: 6 }}>
      People you know: {c && c.count ? <b>{Number(c.count)} contacts</b> : <i>none yet</i>} ·{" "}
      <label style={{ cursor: "pointer", textDecoration: "underline" }} title="LinkedIn: Settings, Data privacy, Get a copy of your data, Connections. LinkedIn mails you a ZIP or a Connections.csv.">upload your LinkedIn contacts (Connections.csv or the ZIP)
        <input type="file" accept=".csv,.zip" onChange={up} style={{ display: "none" }} /></label>
      {c && c.count ? <> · <a role="button" tabIndex={0} style={{ cursor: "pointer" }} onClick={forget}>delete</a></> : null}
      {msg && <span> · {msg}</span>}
      {c && c.error && <div style={{ color: "#b91c1c" }}>{txt(c.error)}</div>}
      {cards.length > 0 && <details><summary><b>{cards.length}</b> of your cards are at a company where you know somebody</summary>
        {cards.map((k) => <div key={txt(k.job_id)}>{txt(k.company)} · {txt(k.title)}: {(k.people || []).map((p) => `${txt(p.name)}${p.position ? ` (${txt(p.position)})` : ""}`).join(", ")}{Number(k.n) > 3 ? ` and ${Number(k.n) - 3} more` : ""}</div>)}
        </details>}
      <LinkedInTodo />
    </div>
  );
}

// WHAT WORKS (2026-12-26, works.py): which applications brought an interview. Unread numbers are said to be unread, never shown as zero.
function Works() {
  const [w, setW] = useState(null);
  const [on, setOn] = useState(false);
  useEffect(() => { if (on && !w) getJSON("/api/electronic/works").then(setW).catch((e) => setW({ ok: false, why: txt(e?.message || e) })); }, [on]);
  return (
    <div className="muted" style={{ marginTop: 6 }}>
      <a role="button" tabIndex={0} style={{ cursor: "pointer", textDecoration: "underline" }} onClick={() => setOn(!on)}>What works: which applications bring you interviews</a>
      {on && !w && <span> · counting…</span>}
      {on && w && !w.ok && <div style={{ color: "#b91c1c" }}>{txt(w.why)}</div>}
      {on && w && w.ok && <div>
        <div>{Number(w.sent)} sent, {Number(w.answers)} answered, <b>{Number(w.interviews)} interviews</b>.{" "}
          {(w.winners || []).length ? <>Sent first from now on: <b>{w.winners.map((g) => `${txt(g.by)}: ${txt(g.name)}`).join("; ")}</b>.</> : <>No group is proven yet: {txt(w.rule)}.</>}</div>
        <table style={{ fontSize: 12, marginTop: 4 }}><thead><tr><th align="left">Group</th><th>sent</th><th>answers</th><th>interviews</th><th>%</th></tr></thead>
          <tbody>{(w.groups || []).map((g) => <tr key={txt(g.by) + txt(g.name)}><td>{txt(g.by)}: {txt(g.name)}</td><td align="right">{Number(g.sent)}</td><td align="right">{Number(g.answers)}</td><td align="right">{Number(g.interviews)}</td><td align="right">{Number(g.rate)}</td></tr>)}</tbody></table>
      </div>}
    </div>
  );
}

