import { useEffect, useState } from "react";
import { profileGet, openElectronic } from "../api.js";

/* "Set up your profile with Electronic" - shown on Job Scout and the Dashboard while the signed-in
   user's profile (their candidate.md) is incomplete. Asks the server ONCE per page view; never polls.
   An unreadable profile shows nothing (it is a nudge, not a gate - the server's 409 is the gate). */
export default function ProfileBanner() {
  const [p, setP] = useState(null);
  useEffect(() => {
    let alive = true;
    profileGet().then(d => { if (alive) setP(d || null); }).catch(() => { if (alive) setP(null); });
    const onDone = () => profileGet().then(d => { if (alive) setP(d || null); }).catch(() => {});
    window.addEventListener("electronic:profile-changed", onDone);
    return () => { alive = false; window.removeEventListener("electronic:profile-changed", onDone); };
  }, []);
  if (!p || p.complete !== false) return null;
  const answered = Number(p.answered) || 0, total = Number(p.total) || 0;
  return (
    <div className="banner profile-banner">
      🤖 <b>Set up your profile with Electronic</b> - 5 minutes, asked once. It is the file every application
      is filled from, and it keeps learning from your answers{total ? ` (${answered} of ${total} answered)` : ""}.{" "}
      <button className="btn sm" type="button" onClick={() => openElectronic("profile")}>Set up my profile</button>
    </div>
  );
}
