import { useEffect, useState } from "react";

// PUBLIC: the attribution our data and code sources' licences require. One home for the facts:
// backend/app/credits.py (GET /api/credits). Every value is coerced to text before it renders.
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));
const safe = (u) => (/^https:\/\//.test(txt(u)) ? txt(u) : "#");

export default function Credits() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    fetch("/api/credits").then((r) => r.json()).then(setD).catch((e) => setErr(txt(e?.message || e)));
  }, []);
  return (
    <div style={{ maxWidth: 900, margin: "24px auto", padding: "0 16px" }}>
      <h1 className="page-h">Data sources and licences</h1>
      <p className="page-sub">jobhw.org is free, open-source and non-commercial. It is built on these open projects; this page is the attribution their licences ask for.</p>
      {err && <div className="card" style={{ color: "#c0392b" }}>{err}</div>}
      {!d && !err && <div className="card">loading…</div>}
      {(d?.sources || []).map((s) => (
        <div key={txt(s.id)} className="card" style={{ marginBottom: 12 }}>
          <h3 style={{ marginTop: 0 }}>{txt(s.name)}</h3>
          <p style={{ margin: "4px 0" }}><a href={safe(s.repo)} target="_blank" rel="noopener noreferrer">{txt(s.repo)}</a></p>
          <p style={{ margin: "4px 0" }}><b>By:</b> {txt(s.holder)} · <b>Licence:</b>{" "}
            <a href={safe(s.licence_url)} target="_blank" rel="noopener noreferrer">{txt(s.licence_name)}</a>
            {(s.also || []).map((a) => (<span key={txt(a.id)}> · <a href={safe(a.url)} target="_blank" rel="noopener noreferrer">{txt(a.name)}</a></span>))}
            {" "}· <b>Used as:</b> {txt(s.kind)}</p>
          <p style={{ margin: "4px 0" }}>{txt(s.use)}</p>
          <p style={{ margin: "4px 0", fontSize: 13, color: "#475569" }}><i>{txt(s.notice)}</i></p>
        </div>
      ))}
      {d?.general && <p className="page-sub">{txt(d.general)}</p>}
    </div>
  );
}
