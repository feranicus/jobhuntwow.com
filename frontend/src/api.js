export async function getJSON(path) {
  const r = await fetch(path, { credentials: "include" });
  return r.json();
}
export async function postJSON(path, body) {
  const r = await fetch(path, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return r.json();
}
export async function putJSON(path, body) {
  const r = await fetch(path, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return r.json();
}
export async function patchJSON(path, body) {
  const r = await fetch(path, {
    method: "PATCH",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return r.json();
}
// stream Electronic chat: onChunk(text) called as tokens arrive
export async function deleteJSON(path) {
  const r = await fetch(path, { method: "DELETE", credentials: "include" });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || `HTTP ${r.status}`);
  return j;
}

export async function chatStream(messages, model, onChunk) {
  const r = await fetch("/api/chat", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ messages, model }),
  });
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    onChunk(dec.decode(value, { stream: true }));
  }
}

/* ---------------- auth ----------------
   POST /api/auth/signup {email,password} -> {ok:true} + OTP emailed
   POST /api/auth/login  {email,password} -> {ok:true} + OTP emailed
   POST /api/auth/verify {email,code}     -> httponly session cookie
   POST /api/auth/logout                  -> clears it
   GET  /api/me                           -> {email} or 401
   Every call carries the session cookie (credentials:'include').
   Auth helpers return {ok,status,data} so the UI can show real messages.  */
async function postAuth(path, body) {
  const r = await fetch(path, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  let data = {};
  try { data = await r.json(); } catch { data = {}; }
  return { ok: r.ok, status: r.status, data: data || {} };
}

export function signup(email, password) {
  return postAuth("/api/auth/signup", { email, password });
}
export function login(email, password) {
  return postAuth("/api/auth/login", { email, password });
}
export function verifyOtp(email, code) {
  return postAuth("/api/auth/verify", { email, code });
}
export function logout() {
  return postAuth("/api/auth/logout", {});
}
// resolves to {email} when signed in, or null on 401 / network error
export async function me() {
  try {
    const r = await fetch("/api/me", { credentials: "include" });
    if (!r.ok) return null;
    return await r.json();
  } catch {
    return null;
  }
}

/* ---------------- the candidate profile Electronic builds with the user (2026-12-14) ----------------
   GET    /api/profile                -> {complete, answered, total, next, answers, rules}
   POST   /api/profile/answer {key|question, answer}
   POST   /api/profile/skip {key}
   DELETE /api/profile/answer/{key}
   GET    /api/profile/candidate.md   (download) */
export const PROFILE_MD_URL = "/api/profile/candidate.md";
export async function profileGet() {
  const r = await fetch("/api/profile", { credentials: "include" });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}
async function profileSend(method, path, body) {
  const r = await fetch(path, {
    method, credentials: "include",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : `HTTP ${r.status}`);
  return j;
}
export function profileAnswer(key, answer, question) {
  return profileSend("POST", "/api/profile/answer", key ? { key, answer } : { question, answer });
}
export function profileSkip(key) { return profileSend("POST", "/api/profile/skip", { key }); }
export function profileDelete(key) { return profileSend("DELETE", "/api/profile/answer/" + encodeURIComponent(key)); }

/* Any page can open the Electronic chat (e.g. in Profile mode) - ElectronicChat listens for this. */
export function openElectronic(mode) {
  window.dispatchEvent(new CustomEvent("electronic:open", { detail: { mode: mode || "chat" } }));
}
