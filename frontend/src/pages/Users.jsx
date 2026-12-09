import { useCallback, useEffect, useState } from "react";
import { getJSON } from "../api.js";

/* Users - the administrator's view of every account: who is on the site now, from which addresses,
   and everything each one made. ADMIN-ONLY ON THE SERVER (require_admin on every route); this page
   is presentation. Read-only: nothing here changes an account.

   null is NOT zero: an event record the server could not read paints a dash and the reason. Every
   value is coerced before it renders, so a backend shape change cannot white-screen the cabinet. */

const txt = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));
const n = (v) => (v === null || v === undefined ? "—" : String(v));
const when = (ts) => {
  if (!ts) return "—";
  try { return new Date(Number(ts) * 1000).toISOString().replace("T", " ").slice(0, 16) + " UTC"; }
  catch { return "—"; }
};
const enc = encodeURIComponent;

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

export default function Users() {
  const [o, setO] = useState(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState("");
  const load = useCallback(() => {
    getJSON("/api/admin/users").then(setO).catch((e) => setErr(txt(e && e.message) || "could not load"));
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 30000); return () => clearInterval(t); }, [load]);
  const rows = o && Array.isArray(o.users) ? o.users : [];
  const src = (o && o.activity_source) || {};
  return (
    <div>
      <h1>Users</h1>
      <p style={{ color: "var(--muted)" }}>
        Every account on jobhw.org. "Live" = seen in the last {n(o && Math.round((o.live_window_s || 600) / 60))} minutes.
        Refreshes every 30 s. Administrators only.
      </p>
      {err && <div className="card" style={{ color: "#dc2626" }}>{err}</div>}
      {o && !src.readable && (
        <div className="card" style={{ color: "#b45309" }}>Activity is unknown, not zero: {txt(src.why)}</div>
      )}
      {o && (
        <p>{n(o.counts && o.counts.accounts)} accounts · <b>{n(o.counts && o.counts.live)} live now</b> ·
          {" "}{n(o.counts && o.counts.synthetic)} synthetic (our release gate)</p>
      )}
      <table className="tbl" style={{ width: "100%" }}>
        <thead><tr><th></th><th>email</th><th>created</th><th>verified</th><th>last seen</th><th>requests</th><th>addresses</th><th>made</th></tr></thead>
        <tbody>{rows.map((u) => (
          <tr key={txt(u.email)} onClick={() => setOpen(txt(u.email))} style={{ cursor: "pointer" }}>
            <td>{u.live ? "🟢" : "⚪"}</td>
            <td>{txt(u.email)}{u.synthetic ? " · synthetic" : ""}</td>
            <td>{when(u.created)}</td><td>{u.verified ? "yes" : "no"}</td><td>{when(u.last_seen)}</td>
            <td>{n(u.requests)}</td><td>{n(u.addresses)}</td><td>{n(u.applications)}</td>
          </tr>))}</tbody>
      </table>
      {open && <Detail email={open} onClose={() => setOpen("")} />}
    </div>
  );
}
